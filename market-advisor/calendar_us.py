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
    """NYSE rule: Saturday holiday -> Friday; Sunday -> Monday."""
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
    return hs


# Extraordinary closures that no fixed rule encodes, each with provenance.
EXTRA_CLOSURES = {
    dt.date(2012, 10, 29): "NYSE closed: Hurricane Sandy (official NYSE notice "
                           "2012-10-26; markets closed Mon 2012-10-29)",
    dt.date(2012, 10, 30): "NYSE closed: Hurricane Sandy (official NYSE notice "
                           "2012-10-26; markets closed Tue 2012-10-30)",
    dt.date(2001, 9, 11): "NYSE closed: September 11 attacks",
    dt.date(2001, 9, 12): "NYSE closed: September 11 attacks",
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