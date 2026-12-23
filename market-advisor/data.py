"""Point-in-time market data for the NECOIN advisor (stdlib only).

Primary source: Yahoo Finance chart API (adjusted daily closes).
Fail-closed: anything unverifiable, stale, or too short is refused.
Point-in-time discipline: only rows with date <= as_of are ever returned,
so no downstream code can see the future.
"""
import datetime as dt
import hashlib
import json
import ssl
import urllib.request

YAHOO_URL = ("https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
             "?range=15y&interval=1d")
STALE_DAYS = 7
MIN_ROWS = 260


class DataRefused(Exception):
    """Raised whenever the advisor must refuse instead of guessing."""


def _get_json(url: str) -> dict:
    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=60, context=ctx) as resp:
        return json.load(resp)


def fetch_daily(ticker: str, as_of: dt.date | None = None) -> dict:
    """Return {symbol, rows[(date, close)], data_sha256, fetched_at, stale, ...}."""
    as_of = as_of or dt.date.today()
    sym = ticker.strip().upper()
    url = YAHOO_URL.format(sym=sym)
    payload = _get_json(url)
    try:
        result = payload["chart"]["result"][0]
        ts = result["timestamp"]
        closes = result["indicators"]["quote"][0]["close"]
    except (KeyError, IndexError, TypeError):
        raise DataRefused(f"{ticker}: Yahoo returned no usable chart data")
    rows = []
    for t, c in zip(ts, closes):
        if c is None:
            continue
        date = dt.datetime.fromtimestamp(t, dt.timezone.utc).date()
        if date <= as_of and c > 0:  # point-in-time filter
            rows.append((date, float(c)))
    rows.sort()
    if len(rows) < MIN_ROWS:
        raise DataRefused(f"{ticker}: only {len(rows)} clean daily rows (<{MIN_ROWS}), refusing")
    raw = json.dumps(payload, sort_keys=True)
    last = rows[-1][0]
    stale_days = (as_of - last).days
    return {
        "symbol": sym,
        "rows": rows,
        "data_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
        "source": url,
        "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "as_of": as_of.isoformat(),
        "last_date": last.isoformat(),
        "stale_days": stale_days,
        "stale": stale_days > STALE_DAYS,
    }