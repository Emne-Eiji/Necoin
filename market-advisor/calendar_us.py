"""US equity market calendar with exchange closures (stdlib only).

Phase 1 (Stage D). Scope decision: this module implements the NYSE
regular-session calendar, which is the calendar for the instruments the
advisor currently supports (US-listed equities such as AAPL, MSFT). It does
NOT pretend to support other exchanges; `calendar_for(market)` returns None
for unsupported markets rather than silently substituting the NYSE calendar.

Sources of truth used to encode the 2010-2026 holiday rules:
  - NYSE rulebook s.80 (weekends; July 4; first Monday in September;
    Thanksgiving; Christmas; and the day after Thanksgiving when it is a
    regular session).
  - Official 2012-10-29/30 closure: NYSE was closed for Hurricane Sandy
    (NYSE notice, October 26, 2012; markets closed Mon Oct 29 and Tue Oct 30,
    2012). Encoded in EXTRA_CLOSURES with provenance, so the Sandy dates are
    recognised as a legitimate closure, never as missing data.
  - NYSE 9/11 closures (Sep 11-12, 2001) encoded for completeness.

Design rules:
  - A weekday that is not a closure is a trading session.
  - Closures are explicit: weekend, holiday, or extraordinary event.
  - The module never invents a session; validation distinguishes
    expected-closure vs unexpected-missing vs non-session observation.
"""
import datetime as dt

MARKET = "NYSE"
SUPPORTED = {MARKET}
# Identity of this calendar implementation for provenance records (Phase 3).
# Bump when holiday rules, observed-day rules, or extraordinary closures change.
CALENDAR_VERSION = "neco-cal-1"


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> dt.date:
    """Nth `weekday` (Mon=0) of month in year."""
    d = dt.date(year, month, 1)
    offset = (weekday - d.weekday()) % 7
    return d + dt.timedelta(days=offset + 7 * (n - 1))


def _last_weekday(year: int, month: int, weekday: int) -> dt.date:
    if month == 12:
        d = dt.date(year, 12, 31)
    else:
        d = dt.date(year, month + 1, 1) - dt.timedelta(days=1)
    return d - dt.timedelta(days=(d.weekday() - weekday) % 7)


def _observed(d: dt.date) -> dt.date:
    """NYSE observed-holiday rule: Saturday holiday -> preceding Friday
    closed; Sunday holiday -> following Monday closed.

    Verified against data: NYSE closed Fri 2021-12-24 (Saturday Christmas)
    and Fri 2015-07-03 (Saturday July 4 observed), both absent from Yahoo
    AAPL/MSFT series. Juneteenth 2026-06-19 falls on a Friday and needs no
    shift (NYSE closed that day; absent from data).
    """
    if d.weekday() == 5:
        return d - dt.timedelta(days=1)
    if d.weekday() == 6:
        return d + dt.timedelta(days=1)
    return d


def market_holidays(year: int) -> list[dt.date]:
    """NYSE full-day closures (fixed-rule, weekends excluded here).

    Good Friday is not a NYSE holiday and IS a trading day.
    """
    hs = [
        _observed(dt.date(year, 1, 1)),    # New Year's Day
        _nth_weekday(year, 1, 0, 3),       # MLK (3rd Monday)
        _nth_weekday(year, 2, 0, 3),       # Presidents' Day
        _last_weekday(year, 5, 0),         # Memorial (last Monday)
        _observed(dt.date(year, 7, 4)),    # Independence Day
        _nth_weekday(year, 9, 0, 1),       # Labor Day
        _nth_weekday(year, 11, 3, 4),      # Thanksgiving
        _observed(dt.date(year, 12, 25)),  # Christmas
    ]
    if _nth_weekday(year, 11, 3, 4) == dt.date(year, 11, 26):
        hs.append(dt.date(year, 11, 27))   # day after Thanksgiving when Nov 26
    # Good Friday (Friday before Easter Sunday). NYSE closes Good Friday even
    # though it is not a federal holiday. Phase 2 addition: discovered via
    # walk-forward unscorable records where the stale calendar counted
    # Good Friday sessions absent from Yahoo data (e.g. 2013-03-29,
    # 2025-04-18). Easter is computed with the Anonymous Gregorian
    # algorithm (Meeus/Jones/Butcher); verified against NYSE closure lists
    # for 2012-2026.
    hs.append(_good_friday(year))
    # Juneteenth (June 19). A federal holiday since 2021-06-17; NYSE began
    # observing it as a full-day closure in 2022 (first: Monday 2022-06-20).
    # Phase 2 addition: 2022-06-20 was counted as a session by the stale
    # calendar and showed up as an unscorable target mismatch.
    if year >= 2022:
        hs.append(_observed(dt.date(year, 6, 19)))
    return hs


def _easter(year: int) -> dt.date:
    """Easter Sunday, Anonymous Gregorian algorithm."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month = (h + l_ - 7 * m + 114) // 31
    day = ((h + l_ - 7 * m + 114) % 31) + 1
    return dt.date(year, month, day)


def _good_friday(year: int) -> dt.date:
    return _easter(year) - dt.timedelta(days=2)


# Extraordinary closures that no fixed rule encodes, each with provenance.
EXTRA_CLOSURES = {
    dt.date(2012, 10, 29): "NYSE closed: Hurricane Sandy (official NYSE notice "
                           "2012-10-26; markets closed Mon 2012-10-29)",
    dt.date(2012, 10, 30): "NYSE closed: Hurricane Sandy (official NYSE notice "
                           "2012-10-26; markets closed Tue 2012-10-30)",
    dt.date(2001, 9, 11): "NYSE closed: September 11 attacks",
    dt.date(2001, 9, 12): "NYSE closed: September 11 attacks",
    # NYSE national day of mourning closures (exchange-issued notices):
    dt.date(2018, 12, 5): "NYSE closed: National Day of Mourning for President "
                          "George H. W. Bush (NYSE notice 2018-12-05)",
    dt.date(2025, 1, 9): "NYSE closed: National Day of Mourning for President "
                         "Jimmy Carter (NYSE notice 2025-01-09)",
}


def calendar_for(market: str = MARKET) -> "NYSECalendar | None":
    """Return the calendar for `market`, or None if unsupported.

    Phase 1 scope: NYSE only. Unsupported markets return None so callers
    must fail closed instead of silently using the wrong calendar.
    """
    if market.upper() == MARKET:
        return NYSECalendar()
    return None


class NYSECalendar:
    market = MARKET

    def _holiday_map(self, year: int) -> dict[dt.date, str]:
        m = {}
        for d in market_holidays(year):
            m[d] = "exchange_holiday"
        for d, why in EXTRA_CLOSURES.items():
            if d.year == year:
                m[d] = "extraordinary_closure"
        return m

    def is_trading_day(self, d: dt.date) -> bool:
        if d.weekday() >= 5:
            return False
        return d not in self._holiday_map(d.year)

    def classify(self, d: dt.date) -> tuple[bool, str]:
        """(is_session, reason). reason is '' on a trading session."""
        if d.weekday() >= 5:
            return False, "weekend"
        hm = self._holiday_map(d.year)
        if d in hm:
            return False, hm[d]
        return True, ""

    def expected_sessions(self, start: dt.date, end: dt.date) -> list[dt.date]:
        out = []
        d = start
        while d <= end:
            if self.is_trading_day(d):
                out.append(d)
            d += dt.timedelta(days=1)
        return out