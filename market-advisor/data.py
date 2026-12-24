"""Point-in-time market data for the NECOIN advisor (stdlib only).

Primary source: Yahoo Finance chart API (adjusted daily closes).
Fail-closed: anything unverifiable, stale, or too short is refused.
Point-in-time discipline: only rows with date <= as_of are ever returned,
so no downstream code can see the future.

Phase 1 (Stage C): every fetch now carries a typed provenance record
(provenance.make_provenance) and an explicit vintage classification.
A current Yahoo pull is `historical_retrospective_adjusted`: the
`date <= as_of` filter establishes OBSERVATION-TIME integrity only. It does
NOT establish data-vintage, corporate-action, or universe integrity — those
limitations travel in provenance["known_limitations"] and must be surfaced.

Phase 1 (Stage D): the fetched series is validated against the NYSE calendar
(calendar_validate.classify_sessions). Unexpected mid-series missing sessions
or non-session observations produce an explicit, machine-readable warning
carried in the result; legitimate closures (weekends, holidays, Hurricane
Sandy 2012-10-29/30) are recognized and never reported as missing data.
"""
import datetime as dt
import hashlib
import json
import ssl
import urllib.request

import calendar_validate
import corporate_actions
import provenance

YAHOO_URL = ("https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
             "?range=15y&interval=1d")
STALE_DAYS = 7
MIN_ROWS = 260
# Warn (but continue) when unexpected mid-series sessions are missing.
MAX_MID_SERIES_MISSING = 5


class DataRefused(Exception):
    """Raised whenever the advisor must refuse instead of guessing."""


def _get_json(url: str) -> dict:
    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=60, context=ctx) as resp:
        return json.load(resp)


def fetch_daily(ticker: str, as_of: dt.date | None = None) -> dict:
    """Return {symbol, rows[(date, close)], data_sha256, fetched_at, stale,
    provenance, calendar_report, ...}. Deterministic given the same payload.

    Rows are strictly (date, positive float close), sorted ascending, unique
    by date, all <= as_of. Invalid values (None/NaN/inf/non-positive/non-
    numeric) are dropped before counting; duplicate dates are deduplicated
    (first kept) so a provider glitch cannot silently double-count a session.
    """
    as_of = as_of or dt.date.today()
    sym = ticker.strip().upper()
    if not sym:
        raise DataRefused("empty ticker")
    url = YAHOO_URL.format(sym=sym)
    payload = _get_json(url)
    try:
        result = payload["chart"]["result"][0]
        ts = result["timestamp"]
        closes = result["indicators"]["quote"][0]["close"]
        meta = result.get("meta") or {}
    except (KeyError, IndexError, TypeError):
        raise DataRefused(f"{ticker}: Yahoo returned no usable chart data")
    if not isinstance(ts, list) or not isinstance(closes, list):
        raise DataRefused(f"{ticker}: Yahoo chart fields are not lists")
    rows = []
    seen = set()
    for t, c in zip(ts, closes):
        if c is None:
            continue
        try:
            c = float(c)
        except (TypeError, ValueError):
            continue  # non-numeric close: refuse that observation, not silently zero
        if c != c or c in (float("inf"), float("-inf")) or c <= 0:
            continue  # NaN/inf/non-positive: drop
        try:
            date = dt.datetime.fromtimestamp(t, dt.timezone.utc).date()
        except (ValueError, OverflowError, OSError):
            continue  # invalid timestamp: drop
        if date > as_of:
            continue  # point-in-time filter (observation-time integrity)
        if date in seen:
            continue  # dedupe: keep first occurrence, deterministic
        seen.add(date)
        rows.append((date, c))
    rows.sort()
    if len(rows) < MIN_ROWS:
        raise DataRefused(f"{ticker}: only {len(rows)} clean daily rows (<{MIN_ROWS}), refusing")
    raw = json.dumps(payload, sort_keys=True)
    last = rows[-1][0]
    stale_days = (as_of - last).days

    # Phase 3 (objective C): corporate-action discipline. We consume ONLY the
    # provider-adjusted 'close' field; events are preserved for classification,
    # and any field-mixing or undated-event ambiguity is surfaced, never guessed.
    events = corporate_actions.extract_events(payload)
    ca_check = corporate_actions.outcome_admissibility(
        rows[0][0].isoformat(), last.isoformat(), events)
    if not ca_check["admissible"]:
        # Fail closed: ambiguous corporate-action data makes the dataset
        # inadmissible for return-based research until resolved.
        raise DataRefused(f"{ticker}: {ca_check['reason']}")

    # Phase 1 (Stage C): typed provenance + explicit vintage classification.
    prov = provenance.make_provenance(
        symbol=sym,
        url=url,
        fetched_at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        requested_start=None,  # provider 'range=15y' is relative; not a fixed date
        requested_end=as_of.isoformat(),
        actual_first=rows[0][0].isoformat(),
        actual_last=last.isoformat(),
        n_rows=len(rows),
        frequency="1_day",
        price_field="close",
        adjustment_policy=provenance.ADJUSTMENT_RETROSPECTIVE,
        currency=meta.get("currency"),
        payload_sha256=hashlib.sha256(raw.encode("utf-8")).hexdigest(),
        vintage=provenance.VINTAGE_RETROSPECTIVE,
        limitations=list(provenance.YAHOO_RETROSPECTIVE_LIMITATIONS),
    )

    # Phase 1 (Stage D): calendar validation of the observed series.
    cal_report = calendar_validate.classify_sessions(
        [d for d, _ in rows], start=rows[0][0], end=last)
    cal_warnings = []
    mid_missing = cal_report.get("mid_series_missing_count", 0)
    if mid_missing > 0:
        cal_warnings.append(
            f"{mid_missing} unexpected mid-series missing session(s) detected; "
            f"see calendar_report.missing_sessions (NOT forward-filled)")
    if cal_report.get("non_session_observations"):
        cal_warnings.append(
            "observations present on non-session dates; see "
            "calendar_report.non_session_observations")
    if cal_report.get("duplicates"):
        cal_warnings.append(
            "duplicate session dates in provider payload; see "
            "calendar_report.duplicates")

    return {
        "symbol": sym,
        "rows": rows,
        "data_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
        "source": url,
        "fetched_at": prov["fetched_at_utc"],
        "as_of": as_of.isoformat(),
        "last_date": last.isoformat(),
        "stale_days": stale_days,
        "stale": stale_days > STALE_DAYS,
        "provenance": prov,
        "vintage_classification": prov["vintage_classification"],
        "calendar_report": cal_report,
        "calendar_warnings": cal_warnings,
        # Phase 3: corporate-action / return-basis metadata
        "corporate_actions": {
            "events_preserved": events,
            "return_basis": corporate_actions.RETURN_BASIS,
            "fields_consumed": sorted(corporate_actions.PRICE_FIELDS_CONSUMED),
            "admissibility": ca_check,
        },
    }