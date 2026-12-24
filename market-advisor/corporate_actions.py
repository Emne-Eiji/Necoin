"""Phase 3 (objective C, corrective revision): corporate-action and return
integrity.

VERIFIED against the live Yahoo v8 chart response (2026-12-24), not assumed:

  indicators.quote[0].close   split-adjusted, DIVIDEND-EXCLUSIVE. Observed:
      quote.close differs from indicators.adjclose[0].adjclose on 3,741 of
      3,770 AAPL rows (ratio ~0.837 on the oldest rows), which is exactly
      what dividend adjustment looks like; the 7:1 (2014) and 4:1 (2020)
      splits are already folded into `close`, so close IS split-adjusted.
  indicators.adjclose[0].adjclose   the DIVIDEND-ADJUSTED (total-return)
      series. NOT consumed by this project.
  events   a DICT OF DICTS keyed by event category, each category keyed by
      an EPOCH-STRING timestamp:
        events["dividends"]["1344519000"] =
            {"amount": 0.094643, "date": 1344519000}
        events["splits"]["1598880600"] =
            {"date": 1598880600, "numerator": 4.0, "denominator": 1.0,
             "splitRatio": "4:1"}
      The earlier implementation expected a list of records with a
      `startDate` field. That shape does not occur in the response, so the
      old parser silently returned [] for every real payload. Corrected here.
      `capitalGains` is requested but the provider does not always return
      it; absence of a category is reported, never treated as 'no events'.

Return basis (corrected): the pipeline consumes `quote.close`, so realized
simple returns are SPLIT-ADJUSTED PRICE RETURNS, DIVIDEND-EXCLUSIVE. They
omit reinvested dividends. A total-return basis would require
`indicators.adjclose`, which is a separate future methodology decision
(versioned, preregistered) and is NOT made silently here.

Standing integrity caveat (unchanged): `close` is retroactively adjusted by
the provider, so the adjustment embeds corporate-action knowledge from
AFTER the observation date. Splits are back-factored and therefore cannot
appear as market losses on this basis; the back-factoring itself is the
data-vintage limitation.
"""
import datetime as dt

RETURN_BASIS = ("simple_return_on_split_adjusted_dividend_exclusive_close_"
                "(yahoo_indicators_quote_close)")
RETURN_BASIS_NOTE = (
    "realized simple returns use Yahoo indicators.quote[0].close, which is "
    "split-adjusted but DIVIDEND-EXCLUSIVE; reinvested dividends are NOT "
    "included. A total-return basis would require "
    "indicators.adjclose[0].adjclose and is an unmade future methodology "
    "decision, not a silent switch.")
SPLIT_LOSS_GUARD_NOTE = (
    "returns are computed on Yahoo's split-adjusted `close` series; splits "
    "inside the history are back-factored by the provider and do NOT appear "
    "as market losses, but the adjustment embeds corporate-action knowledge "
    "from AFTER the observation date (data-vintage limitation)")

PRICE_FIELDS_CONSUMED = {"close"}      # single-field discipline: never mix
DIVIDEND_ADJUSTED_FIELD = "adjclose"   # known, deliberately NOT consumed
KNOWN_EVENT_CATEGORIES = ("dividends", "splits", "capitalGains")

# Documented event-date convention (R3, verified by live probe 2026-12-24).
# Yahoo chart event timestamps are exchange-LOCAL market instants
# (US equities: 09:30 local open = 13:30 UTC winter / 14:30 UTC summer);
# 60/60 probed AAPL events behave this way and every converted date lands
# on a real market session. A midnight-UTC calendar marker would be shifted
# by conversion, so it is detected and left unresolved instead.
EVENT_DATE_CONVENTION = (
    "yahoo_event_timestamp_is_exchange_local_market_instant; canonical "
    "event date is the exchange-local calendar date; verified 2026-12-24 "
    "against 60/60 live AAPL dividend/split events (13:30/14:30 UTC "
    "morning instants); midnight-UTC markers are refused as unresolved")

# Categories the chart endpoint accepts in its `events` parameter.
EVENT_REQUEST_PARAMS = "div,split,capitalGain"

# Documented allowlist of UNDERSTOOD event categories. A category outside
# this list is preserved with its raw records but classified UNREVIEWED and
# treated as potentially material to return interpretation until someone
# explicitly reviews and extends this allowlist. A category is never marked
# understood merely because it was absent from one live response; the
# allowlist is a deliberate, reviewed decision.
UNDERSTOOD_EVENT_CATEGORIES = frozenset({
    "dividends",
    "splits",
    "capitalGains",
})

# US equities trade in US/Eastern; zoneinfo is stdlib and the tzdata is
# present on Windows via the system. We never guess a timezone: if the
# provider supplies one we use it, otherwise the event is unresolved.
US_EASTERN = "America/New_York"


class EventParseError(Exception):
    pass


def check_field_discipline(consumed: set, present: set) -> bool:
    """True iff the fields used by computation are the allowed set. Guards
    against silently mixing split-adjusted `close` with dividend-adjusted
    `adjclose`."""
    return consumed.issubset(PRICE_FIELDS_CONSUMED)


def _normalize_ts(value, exchange_tz: str | None) -> dict:
    """Normalize one provider event timestamp to a canonical calendar date.

    VERIFIED PROVIDER SEMANTICS (probe 2026-12-24, 60/60 AAPL events):
    Yahoo event timestamps are exchange-LOCAL market instants: 13:30 UTC in
    winter (09:30 EST = market open) and 14:30 UTC in summer (09:30 EDT).
    None is midnight UTC. Converting to the exchange timezone recovers the
    provider's intended calendar date in all 60 cases, and that date always
    lands on a real market session. The project's daily price dates are
    extracted with `fromtimestamp(t, utc).date()` (data.fetch_daily); for
    exchange-local morning timestamps that UTC date equals the Eastern
    date, so events and prices share one calendar-date representation.

    A timestamp that is NOT an exchange-local morning instant (i.e. it is
    already a UTC calendar marker, e.g. midnight UTC) would be shifted
    backwards a day by the conversion. That case is detected and the event
    is classified UNRESOLVED rather than silently shifted.

    Returns a dict with the original value preserved, a normalized ISO date
    where defensible, and an explicit `resolved` flag.
    """
    out = {"original_timestamp": value, "normalized_date": None,
           "resolved": False, "reason": None,
           "date_convention": EVENT_DATE_CONVENTION}
    if value is None:
        out["reason"] = "event timestamp is null"
        return out
    try:
        ts = int(value)
    except (TypeError, ValueError):
        out["reason"] = f"event timestamp is not numeric: {value!r}"
        return out
    out["original_timestamp_int"] = ts
    if not exchange_tz:
        out["reason"] = ("exchange timezone unavailable; cannot verify the "
                         "provider's local-instant convention without "
                         "guessing")
        return out
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(exchange_tz)
    except Exception as e:  # tzdata missing / bad name
        out["reason"] = f"exchange timezone {exchange_tz!r} unusable: {e}"
        return out
    try:
        utc_dt = dt.datetime.fromtimestamp(ts, dt.timezone.utc)
        aware = utc_dt.astimezone(tz)
    except (OverflowError, OSError, ValueError) as e:
        out["reason"] = f"timestamp {ts} out of range: {e}"
        return out
    # Convention guard: the verified convention is an exchange-local market
    # instant (US equities: 09:30 local = 13:30/14:30 UTC). A UTC calendar
    # marker (midnight UTC) would be shifted a day earlier by conversion;
    # refuse instead of guessing.
    if utc_dt.hour == 0 and utc_dt.minute == 0 and utc_dt.second == 0 \
            and aware.date() != utc_dt.date():
        out["reason"] = (
            "timestamp is a midnight-UTC calendar marker, not an "
            "exchange-local market instant; converting would shift the "
            "date. Provider convention unverified for this value; leaving "
            "the event unresolved")
        out["utc_date_if_read_as_utc"] = utc_dt.date().isoformat()
        return out
    out["normalized_date"] = aware.date().isoformat()
    out["resolved"] = True
    out["exchange_timezone"] = exchange_tz
    out["utc_equivalent"] = utc_dt.isoformat()
    return out


def extract_events(payload: dict, exchange_tz: str | None = None) -> dict:
    """Parse the real Yahoo `events` structure.

    Returns a report distinguishing the four states honestly:
      {"events_field_present": bool,
       "events_field_empty": bool,
       "categories_requested": [...],
       "categories_absent": [...],       # requested but not returned
       "events": [normalized...],
       "malformed": [...],
       "status": "absent"|"empty"|"extracted"|"partial_malformed",
       "exchange_timezone": str|None}

    An ABSENT events field is not proof that no corporate actions occurred:
    it means the provider returned none for this response.
    """
    report = {
        "events_field_present": False,
        "events_field_empty": False,
        "categories_requested": list(KNOWN_EVENT_CATEGORIES),
        "categories_absent": [],
        "events": [],
        "malformed": [],
        "status": "absent",
        "exchange_timezone": exchange_tz,
    }
    try:
        events = payload["chart"]["result"][0].get("events")
    except (KeyError, IndexError, TypeError):
        return report
    if events is None:
        return report
    report["events_field_present"] = True
    if not isinstance(events, dict):
        report["status"] = "malformed"
        report["malformed"].append({
            "reason": f"events is {type(events).__name__}, expected an "
                      f"object keyed by event category",
            "raw_type": type(events).__name__})
        return report

    normalized = []
    saw_any = False
    for category in KNOWN_EVENT_CATEGORIES:
        if category not in events:
            report["categories_absent"].append(category)
            continue
        bucket = events[category]
        if not isinstance(bucket, dict):
            report["malformed"].append({
                "category": category,
                "reason": f"category value is {type(bucket).__name__}, "
                          f"expected an object keyed by epoch timestamp"})
            continue
        if not bucket:
            continue  # present but empty for this category
        saw_any = True
        for ts_key, rec in sorted(bucket.items(), key=lambda kv: str(kv[0])):
            if not isinstance(rec, dict):
                report["malformed"].append({
                    "category": category, "timestamp_key": ts_key,
                    "reason": f"event record is {type(rec).__name__}, "
                              f"expected an object"})
                continue
            norm = _normalize_ts(rec.get("date", ts_key), exchange_tz)
            ev = {"category": category, "original_record": rec,
                  "normalized_date": norm["normalized_date"],
                  "resolved": norm["resolved"],
                  "date_convention": EVENT_DATE_CONVENTION,
                  "original_timestamp": norm.get("original_timestamp", ts_key),
                  "timestamp_key": ts_key}
            if norm.get("reason"):
                ev["resolution_reason"] = norm["reason"]
            if norm.get("original_timestamp_int") is not None:
                ev["original_timestamp_int"] = \
                    norm["original_timestamp_int"]
            if norm.get("utc_equivalent"):
                ev["utc_equivalent"] = norm["utc_equivalent"]
            if norm.get("utc_date_if_read_as_utc"):
                ev["utc_date_if_read_as_utc"] = \
                    norm["utc_date_if_read_as_utc"]
            if category == "dividends":
                ev["amount"] = rec.get("amount")
                ev["currency"] = rec.get("currency")
            elif category == "splits":
                ev["split_ratio"] = rec.get("splitRatio")
                ev["numerator"] = rec.get("numerator")
                ev["denominator"] = rec.get("denominator")
            elif category == "capitalGains":
                ev["amount"] = rec.get("amount")
                ev["currency"] = rec.get("currency")
            normalized.append(ev)

    # unexpected categories: preserved with their ORIGINAL raw records,
    # classified as unreviewed, never discarded. An unknown category is
    # potentially material until explicitly reviewed against the allowlist.
    unexpected = {}
    unknown = sorted(set(events) - set(UNDERSTOOD_EVENT_CATEGORIES))
    for cat in unknown:
        raw = events[cat]
        entry = {"category": cat, "classification": "unreviewed_unknown",
                 "original_records": raw}
        if isinstance(raw, dict):
            entry["n_records"] = len(raw)
        else:
            entry["raw_type"] = type(raw).__name__
            report["malformed"].append({
                "category": cat,
                "reason": f"unexpected category value is {type(raw).__name__}"
                          f", expected an object keyed by epoch timestamp"})
        unexpected[cat] = entry
    if unexpected:
        report["unexpected_categories"] = unexpected

    report["events"] = normalized
    if report["malformed"]:
        report["status"] = "partial_malformed" if normalized else "malformed"
    elif normalized:
        report["status"] = "extracted"
    else:
        report["events_field_empty"] = True
        report["status"] = "empty"
    return report


def events_in_window(events_report: dict, start_date, end_date) -> dict:
    """Corporate actions inside [start_date, end_date] (ISO date strings).

    Fail-closed: a window containing an UNRESOLVED event, an events report
    flagged malformed, or ANY unreviewed/unknown event category cannot be
    classified safely and is returned as not classifiable rather than being
    treated as clean. An unknown category is treated as potentially material
    to return interpretation until explicitly reviewed; the date of its
    effect is unknown, so it blocks the window regardless of position. All
    comparisons operate on ISO date strings of the same type; a string is
    never compared against an integer timestamp.
    """
    result = {"classifiable": True, "inside": [], "unresolved_inside": [],
              "unknown_categories": [], "reasons": []}
    status = events_report.get("status")
    if status == "malformed" or status == "partial_malformed":
        result["classifiable"] = False
        result["reasons"].append(
            f"events report status is {status!r}; malformed event data "
            f"prevents safe window classification")
        return result
    if status == "absent":
        result["reasons"].append(
            "provider returned no events field for this response; absence "
            "is not proof that no corporate actions occurred")
        return result

    unknown = events_report.get("unexpected_categories") or {}
    if unknown:
        cats = sorted(unknown)
        result["unknown_categories"] = cats
        result["classifiable"] = False
        result["reasons"].append(
            f"unreviewed/unknown corporate-action category(ies) present: "
            f"{cats}; their effect on return interpretation cannot be "
            f"classified until the categories are explicitly reviewed "
            f"(fail-closed)")

    for ev in events_report.get("events", []):
        d = ev.get("normalized_date")
        if d is None:
            if not ev.get("resolved"):
                result["unresolved_inside"].append(
                    {k: ev.get(k) for k in ("category", "timestamp_key",
                                            "resolution_reason")
                     if k in ev})
            continue
        if str(start_date) <= str(d) <= str(end_date):
            if not ev.get("resolved"):
                result["unresolved_inside"].append(
                    {k: ev.get(k) for k in ("category", "timestamp_key")
                     if k in ev})
            else:
                result["inside"].append(ev)

    if result["unresolved_inside"]:
        result["classifiable"] = False
        result["reasons"].append(
            f"{len(result['unresolved_inside'])} corporate-action event(s) "
            f"in the window could not be assigned a market session date")
    return result


def outcome_admissibility(start_date, end_date, events_report: dict) -> dict:
    """Classify a realized-return window for corporate-action integrity.

    Policy:
      - status absent -> admissible with the standing caveat (we consume the
        provider's split-adjusted close; absence of an events field proves
        nothing).
      - events extracted, none inside the window, none unresolved ->
        admissible.
      - events inside the window -> admissible ON THIS BASIS (splits are
        already back-factored out of `close`; dividends are excluded from
        the return definition by declaration), with the events listed.
      - unresolved event dates, malformed event data, or any unreviewed/
        unknown event category -> NOT admissible: the caller must refuse
        rather than guess. An unknown category is potentially material
        regardless of where it would fall in the window.
    """
    window = events_in_window(events_report, start_date, end_date)
    base_note = SPLIT_LOSS_GUARD_NOTE + " " + RETURN_BASIS_NOTE
    if not window["classifiable"]:
        return {"admissible": False,
                "status": "ambiguous_corporate_action",
                "reason": "; ".join(window["reasons"]),
                "detail": window}
    status = ("admissible_events_extracted"
              if events_report.get("status") == "extracted"
              else f"admissible_events_{events_report.get('status')}")
    return {"admissible": True, "status": status,
            "events_inside_window": window["inside"],
            "events_field_present":
                events_report.get("events_field_present"),
            "categories_absent": events_report.get("categories_absent", []),
            "note": base_note}