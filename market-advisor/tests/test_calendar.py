"""Stage D — calendar validation tests, including the Hurricane Sandy
regression (2012-10-29/30 must be recognized closures, never missing data)."""
import datetime as dt

import calendar_us
import calendar_validate


# ---------- calendar primitives ----------

def test_weekends_not_sessions():
    cal = calendar_us.calendar_for()
    # 2023-01-07 is a Saturday
    assert cal.is_trading_day(dt.date(2023, 1, 7)) is False
    assert cal.is_trading_day(dt.date(2023, 1, 8)) is False  # Sunday


def test_normal_weekday_is_session():
    cal = calendar_us.calendar_for()
    assert cal.is_trading_day(dt.date(2023, 6, 14)) is True  # Wednesday


def test_july4_observed():
    cal = calendar_us.calendar_for()
    # 2023-07-04 is a Tuesday -> observed same day, closed
    is_sess, reason = cal.classify(dt.date(2023, 7, 4))
    assert not is_sess
    assert reason == "exchange_holiday"


def test_christmas_weekend_shift():
    cal = calendar_us.calendar_for()
    # 2021-12-25 is a Saturday -> observed Friday 2021-12-24 closed
    is_sess, reason = cal.classify(dt.date(2021, 12, 24))
    assert not is_sess
    assert reason == "exchange_holiday"


def test_thanksgiving():
    cal = calendar_us.calendar_for()
    # 4th Thursday of Nov 2023 = Nov 23
    is_sess, reason = cal.classify(dt.date(2023, 11, 23))
    assert not is_sess
    assert reason == "exchange_holiday"


def test_friday_after_thanksgiving_when_nov26():
    cal = calendar_us.calendar_for()
    # 2024-11-28 is the day after Thanksgiving (Nov 26 2024 is the 4th Thu? no:
    # 4th Thu of Nov 2024 = Nov 28). Use 2020: 4th Thu = Nov 26, so Nov 27 closed.
    is_sess, reason = cal.classify(dt.date(2020, 11, 27))
    assert not is_sess
    assert reason == "exchange_holiday"


def test_unsupported_market_returns_none():
    assert calendar_us.calendar_for("XNAS") is None
    assert calendar_us.calendar_for("LSE") is None


# ---------- Sandy regression (the critical case) ----------

def test_sandy_2012_closures_recognized():
    out = calendar_validate.sandy_2012_is_closure()
    for iso, info in out.items():
        assert info["is_trading_day"] is False, iso
        assert "closure" in info["reason"] or "Sandy" in info["reason"]


def test_sandy_dates_not_missing_in_validation():
    """A series observed on every session around Sandy, with 10-29/30 absent,
    must be CLEAN: those are closures, not gaps."""
    # sessions: Oct 26 (Fri), Oct 31 (Wed), Nov 1 (Thu), Nov 2 (Fri)
    observed = [dt.date(2012, 10, 26), dt.date(2012, 10, 31),
                dt.date(2012, 11, 1), dt.date(2012, 11, 2)]
    rep = calendar_validate.classify_sessions(observed)
    missing = {m["date"] for m in rep["missing_sessions"]}
    assert "2012-10-29" not in missing
    assert "2012-10-30" not in missing
    assert rep["clean"] is True


def test_sandy_provenance_in_extra_closures():
    assert "Sandy" in calendar_us.EXTRA_CLOSURES[dt.date(2012, 10, 29)]
    assert "Sandy" in calendar_us.EXTRA_CLOSURES[dt.date(2012, 10, 30)]


# ---------- deviation classification ----------

def test_missing_mid_series_session_detected():
    # Mon-Fri of a normal week; Wednesday missing
    week = [dt.date(2023, 6, 12) + dt.timedelta(days=i) for i in range(5)]
    observed = [d for d in week if d != dt.date(2023, 6, 14)]
    rep = calendar_validate.classify_sessions(observed)
    missing = {m["date"] for m in rep["missing_sessions"] if not m["edge"]}
    assert "2023-06-14" in missing
    assert rep["clean"] is False
    assert rep["mid_series_missing_count"] == 1


def test_duplicate_session_detected():
    week = [dt.date(2023, 6, 12) + dt.timedelta(days=i) for i in range(5)]
    rep = calendar_validate.classify_sessions(week + [dt.date(2023, 6, 13)])
    assert "2023-06-13" in rep["duplicates"]
    assert rep["clean"] is False


def test_unsorted_detected():
    week = [dt.date(2023, 6, 12) + dt.timedelta(days=i) for i in range(5)]
    rep = calendar_validate.classify_sessions(list(reversed(week)))
    assert rep["unsorted"] is True


def test_non_session_observation_flagged():
    # a Saturday observation
    observed = [dt.date(2023, 6, 12), dt.date(2023, 6, 17)]  # 17 = Saturday
    rep = calendar_validate.classify_sessions(observed)
    ns = {o["date"] for o in rep["non_session_observations"]}
    assert "2023-06-17" in ns
    assert rep["clean"] is False


def test_edge_missing_marked_as_edge():
    """A missing session at the very start of the observed range is an edge
    (partial period), not a mid-series gap."""
    cal = calendar_us.calendar_for()
    full = cal.expected_sessions(dt.date(2023, 6, 12), dt.date(2023, 6, 23))
    observed = full[1:]  # first session missing
    rep = calendar_validate.classify_sessions(observed,
                                              start=full[0], end=full[-1])
    edges = [m for m in rep["missing_sessions"] if m["edge"]]
    assert len(edges) >= 1
    assert rep["mid_series_missing_count"] == 0


def test_empty_observation_report():
    rep = calendar_validate.classify_sessions([])
    assert rep["clean"] is False
    assert "error" in rep


def test_clean_normal_week():
    week = [dt.date(2023, 6, 12) + dt.timedelta(days=i) for i in range(5)]
    rep = calendar_validate.classify_sessions(week)
    assert rep["clean"] is True
    assert rep["gaps"] == []


def test_multi_day_closure_not_flagged():
    """Thanksgiving + day-after (2020) absent => clean, not missing.
    Nov 26 2020 = 4th Thursday (Thanksgiving), Nov 27 = observed closure."""
    observed = [dt.date(2020, 11, 23), dt.date(2020, 11, 24),
                dt.date(2020, 11, 25), dt.date(2020, 11, 30),
                dt.date(2020, 12, 1)]
    rep = calendar_validate.classify_sessions(observed)
    missing = {m["date"] for m in rep["missing_sessions"]}
    assert "2020-11-26" not in missing
    assert "2020-11-27" not in missing
    assert rep["clean"] is True