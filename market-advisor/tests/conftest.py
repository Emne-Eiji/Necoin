"""Shared fixtures for the NECOIN advisor test suite (Phase 1, Stage B).

Deterministic, offline, hand-verifiable synthetic price series. No network,
no credentials, no reliance on the system date.

conftest.py puts market-advisor/ on sys.path so tests can `import data`,
`import engine`, etc. exactly as the application does.
"""
import datetime as dt
import math
import os
import sys

import pytest

ADVISOR_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ADVISOR_DIR not in sys.path:
    sys.path.insert(0, ADVISOR_DIR)


def trading_days(start: dt.date, n: int):
    """N consecutive NYSE-ish weekdays (weekends skipped). Deterministic."""
    out = []
    d = start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += dt.timedelta(days=1)
    return out


def session_series(n: int, start: dt.date = dt.date(2020, 1, 2),
                   price0: float = 100.0, drift: float = 0.0005):
    """n real NYSE trading sessions (holidays excluded) with deterministic
    geometric-ish prices. Use this whenever a test must satisfy the advisor's
    calendar expectations or MIN_ROWS."""
    import calendar_us
    cal = calendar_us.calendar_for()
    days = cal.expected_sessions(start, start + dt.timedelta(days=int(n * 1.6) + 30))[:n]
    return [(days[i], price0 * math.exp(i * drift)) for i in range(len(days))]


def geometric_series(start_price: float, daily_log_ret: float, n: int,
                     start: dt.date = dt.date(2020, 1, 2)):
    """Deterministic geometric growth: close_i = p0 * exp(i * r).

    Hand-verifiable: log-return between consecutive closes is exactly r;
    forward h-day log return is exactly h*r everywhere.
    """
    days = trading_days(start, n)
    rows = [(days[i], start_price * math.exp(i * daily_log_ret))
            for i in range(n)]
    return rows


def mixed_regime_series(n: int = 600,
                        start: dt.date = dt.date(2020, 1, 2)):
    """Deterministic series that alternates low/high/normal vol regimes.

    Regime windows (by index): 0-299 low (flat + tiny wobble),
    300-399 high (large swings), 400-599 normal (moderate). Uses a
    deterministic pseudo-noise from a fixed sine so std ratios cross the
    0.80/1.25 regime boundaries without a RNG.
    """
    days = trading_days(start, n)
    rows = []
    price = 100.0
    for i in range(n):
        if i < 300:
            r = 0.0002 + 0.001 * math.sin(i / 3.0)      # tiny vol
        elif i < 400:
            r = 0.0002 + 0.02 * math.sin(i / 2.0)       # big vol
        else:
            r = 0.0002 + 0.006 * math.sin(i / 2.5)      # moderate
        price *= math.exp(r)
        rows.append((days[i], price))
    return rows


def yahoo_payload(rows, with_meta: bool = True):
    """Build a Yahoo v8 chart payload from (date, close) rows.

    Timestamps are 16:00 UTC of each date (US market close approximation).
    """
    ts, closes = [], []
    for d, c in rows:
        t = dt.datetime(d.year, d.month, d.day, 16, 0,
                        tzinfo=dt.timezone.utc)
        ts.append(int(t.timestamp()))
        closes.append(c)
    payload = {"chart": {"result": [{
        "timestamp": ts,
        "indicators": {"quote": [{"close": closes}]},
    }]}}
    if with_meta:
        payload["chart"]["result"][0]["meta"] = {
            "currency": "USD", "symbol": "TEST",
        }
    return payload


@pytest.fixture
def geometric_rows():
    return geometric_series(100.0, 0.0005, 400)


@pytest.fixture
def mixed_rows():
    return mixed_regime_series(600)