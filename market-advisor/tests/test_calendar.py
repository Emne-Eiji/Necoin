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
    # (NYSE practice; confirmed by 2021-12-24 absent from Yahoo data)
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


# ---------- Phase 2: calendar gap regression (discovered by walk-forward) ----------

def test_good_friday_is_closure():
    """NYSE closes Good Friday (not a federal holiday). Regression for the
    Phase 2 discovery that the stale calendar counted Good Fridays as
    sessions, producing 1,356 unscorable walk-forward records."""
    cal = calendar_us.calendar_for()
    # verified NYSE closure dates across the evaluation window
    good_fridays = [dt.date(2012, 4, 6), dt.date(2013, 3, 29),
                    dt.date(2014, 4, 18), dt.date(2015, 4, 3),
                    dt.date(2016, 3, 25), dt.date(2017, 4, 14),
                    dt.date(2018, 3, 30), dt.date(2019, 4, 19),
                    dt.date(2020, 4, 10), dt.date(2021, 4, 2),
                    dt.date(2022, 4, 15), dt.date(2023, 4, 7),
                    dt.date(2024, 3, 29), dt.date(2025, 4, 18),
                    dt.date(2026, 4, 3)]
    for d in good_fridays:
        is_sess, reason = cal.classify(d)
        assert not is_sess, f"{d} should be a closure"
        assert reason == "exchange_holiday", f"{d}: {reason}"


def test_easter_algorithm_known_values():
    """Anonymous Gregorian algorithm against known Easter Sundays."""
    known = {2012: (4, 8), 2013: (3, 31), 2016: (3, 27),
             2021: (4, 4), 2024: (3, 31), 2025: (4, 20), 2026: (4, 5)}
    for y, (m, d) in known.items():
        e = calendar_us._easter(y)
        assert (e.month, e.day) == (m, d), f"Easter {y}: {e}"


def test_juneteenth_closure_from_2022():
    """NYSE observes Juneteenth from 2022 (first closure Mon 2022-06-20;
    2023-06-19 Monday; 2024-06-19 Wednesday)."""
    cal = calendar_us.calendar_for()
    assert not cal.is_trading_day(dt.date(2022, 6, 20))
    assert not cal.is_trading_day(dt.date(2023, 6, 19))
    assert not cal.is_trading_day(dt.date(2024, 6, 19))
    assert not cal.is_trading_day(dt.date(2025, 6, 19))  # Thu, not observed-shift
    # pre-2022 Juneteenth 19 was NOT an NYSE closure:
    # Fri 2021-06-18 and Fri 2020-06-19 were normal sessions.
    assert cal.is_trading_day(dt.date(2021, 6, 18))   # Fri, normal session
    assert cal.is_trading_day(dt.date(2020, 6, 19))   # Fri, pre-2022 session
    # 2026-06-19 falls on a FRIDAY: direct closure, no observed-shift
    # (confirmed: 2026-06-19 absent from Yahoo AAPL/MSFT data).
    assert dt.date(2026, 6, 19).weekday() == 4
    is_sess, reason = cal.classify(dt.date(2026, 6, 19))
    assert not is_sess
    assert reason == "exchange_holiday"
    # the Saturday after is a weekend non-session regardless
    assert not cal.is_trading_day(dt.date(2026, 6, 20))


def test_national_day_of_mourning_closures():
    cal = calendar_us.calendar_for()
    for d in (dt.date(2018, 12, 5), dt.date(2025, 1, 9)):
        is_sess, reason = cal.classify(d)
        assert not is_sess
        assert reason == "extraordinary_closure"
    # provenance text lives in EXTRA_CLOSURES with the event name
    assert "Bush" in calendar_us.EXTRA_CLOSURES[dt.date(2018, 12, 5)]
    assert "Carter" in calendar_us.EXTRA_CLOSURES[dt.date(2025, 1, 9)]