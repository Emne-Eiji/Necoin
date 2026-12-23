"""B1/B2 — data ingestion, integrity, and point-in-time behavior.

All tests are offline: _get_json is monkeypatched with deterministic
fixtures. No live Yahoo, no credentials, no system-date reliance.
"""
import datetime as dt
import math

import pytest

import data
import provenance

from conftest import yahoo_payload, trading_days, geometric_series


def _patch(monkeypatch, payload):
    monkeypatch.setattr(data, "_get_json", lambda url: payload)


# ---------- B1: valid ingestion ----------

def test_valid_payload_parses_rows(monkeypatch, geometric_rows):
    _patch(monkeypatch, yahoo_payload(geometric_rows))
    d = data.fetch_daily("TEST", as_of=dt.date(2021, 12, 31))
    assert d["symbol"] == "TEST"
    assert len(d["rows"]) == len(geometric_rows)
    assert d["rows"] == sorted(d["rows"])          # ascending
    assert all(c > 0 for _, c in d["rows"])


def test_deterministic_same_input_same_output(monkeypatch, geometric_rows):
    _patch(monkeypatch, yahoo_payload(geometric_rows))
    d1 = data.fetch_daily("TEST", as_of=dt.date(2021, 12, 31))
    d2 = data.fetch_daily("TEST", as_of=dt.date(2021, 12, 31))
    assert d1["rows"] == d2["rows"]
    assert d1["data_sha256"] == d2["data_sha256"]


# ---------- B1: malformed / empty / structural failures ----------

def test_empty_payload_refused(monkeypatch):
    _patch(monkeypatch, {"chart": {"result": [{"timestamp": [], "indicators": {"quote": [{"close": []}]}}]}})
    with pytest.raises(data.DataRefused):
        data.fetch_daily("TEST", as_of=dt.date(2021, 12, 31))


def test_missing_fields_refused(monkeypatch):
    _patch(monkeypatch, {"chart": {"result": [{}]}})
    with pytest.raises(data.DataRefused):
        data.fetch_daily("TEST", as_of=dt.date(2021, 12, 31))


def test_wrong_structure_refused(monkeypatch):
    _patch(monkeypatch, {"chart": {"result": "not-a-list"}})
    with pytest.raises(data.DataRefused):
        data.fetch_daily("TEST", as_of=dt.date(2021, 12, 31))


def test_non_list_fields_refused(monkeypatch):
    _patch(monkeypatch, {"chart": {"result": [{"timestamp": "x", "indicators": {"quote": [{"close": "y"}]}}]}})
    with pytest.raises(data.DataRefused):
        data.fetch_daily("TEST", as_of=dt.date(2021, 12, 31))


def test_insufficient_history_refused(monkeypatch, geometric_rows):
    short = geometric_rows[:100]  # < MIN_ROWS=260
    _patch(monkeypatch, yahoo_payload(short))
    with pytest.raises(data.DataRefused):
        data.fetch_daily("TEST", as_of=dt.date(2021, 12, 31))


def test_provider_failure_propagates(monkeypatch):
    def boom(url):
        raise OSError("network down")
    monkeypatch.setattr(data, "_get_json", boom)
    with pytest.raises(OSError):
        data.fetch_daily("TEST", as_of=dt.date(2021, 12, 31))


# ---------- B1: invalid numerical values ----------

def test_nan_inf_nonpositive_dropped(monkeypatch, geometric_rows):
    rows = list(geometric_rows)
    # inject bad values at three positions
    payload_rows = [list(r) for r in rows]
    ts, closes = [], []
    for i, (d, c) in enumerate(payload_rows):
        t = dt.datetime(d.year, d.month, d.day, 16, tzinfo=dt.timezone.utc)
        ts.append(int(t.timestamp()))
        if i == 10:
            closes.append(float("nan"))
        elif i == 20:
            closes.append(float("inf"))
        elif i == 30:
            closes.append(-5.0)
        elif i == 40:
            closes.append("not-a-number")
        else:
            closes.append(c)
    _patch(monkeypatch, {"chart": {"result": [{"timestamp": ts, "indicators": {"quote": [{"close": closes}]}}]}})
    d = data.fetch_daily("TEST", as_of=dt.date(2021, 12, 31))
    bad_dates = {payload_rows[i][0] for i in (10, 20, 30, 40)}
    got_dates = {dd for dd, _ in d["rows"]}
    assert not (bad_dates & got_dates)
    assert all(math.isfinite(c) and c > 0 for _, c in d["rows"])


def test_duplicate_dates_deduplicated(monkeypatch, geometric_rows):
    rows = list(geometric_rows)
    # duplicate the 50th date with a different close
    dup_date = rows[50][0]
    rows.insert(51, (dup_date, rows[50][1] * 1.5))
    _patch(monkeypatch, yahoo_payload(rows))
    d = data.fetch_daily("TEST", as_of=dt.date(2021, 12, 31))
    dates = [dd for dd, _ in d["rows"]]
    assert len(dates) == len(set(dates))
    # first occurrence kept
    kept = dict(d["rows"])[dup_date]
    assert kept == pytest.approx(geometric_rows[50][1])


def test_unsorted_input_sorted(monkeypatch, geometric_rows):
    rows = list(reversed(geometric_rows))
    _patch(monkeypatch, yahoo_payload(rows))
    d = data.fetch_daily("TEST", as_of=dt.date(2021, 12, 31))
    assert d["rows"] == sorted(d["rows"])


# ---------- B2: point-in-time / as_of ----------

def test_as_of_excludes_future(monkeypatch, geometric_rows):
    _patch(monkeypatch, yahoo_payload(geometric_rows))
    cutoff = geometric_rows[300][0]
    d = data.fetch_daily("TEST", as_of=cutoff)
    assert all(dd <= cutoff for dd, _ in d["rows"])
    assert len(d["rows"]) == 301  # boundary date INCLUDED (<=)


def test_boundary_date_included(monkeypatch, geometric_rows):
    _patch(monkeypatch, yahoo_payload(geometric_rows))
    cutoff = geometric_rows[300][0]
    d = data.fetch_daily("TEST", as_of=cutoff)
    assert d["rows"][-1][0] == cutoff


def test_no_future_observations_possible(monkeypatch, geometric_rows):
    """No matter the as_of, rows never exceed it."""
    _patch(monkeypatch, yahoo_payload(geometric_rows))
    for i in (299, 350, 399):
        d = data.fetch_daily("TEST", as_of=geometric_rows[i][0])
        assert max(dd for dd, _ in d["rows"]) <= geometric_rows[i][0]


def test_ticker_normalized(monkeypatch, geometric_rows):
    _patch(monkeypatch, yahoo_payload(geometric_rows))
    d = data.fetch_daily("  test  ", as_of=dt.date(2021, 12, 31))
    assert d["symbol"] == "TEST"


def test_empty_ticker_refused(monkeypatch):
    with pytest.raises(data.DataRefused):
        data.fetch_daily("   ", as_of=dt.date(2021, 12, 31))


# ---------- Stage C: provenance on every fetch ----------

def test_provenance_present_and_typed(monkeypatch, geometric_rows):
    _patch(monkeypatch, yahoo_payload(geometric_rows))
    d = data.fetch_daily("TEST", as_of=dt.date(2021, 12, 31))
    p = d["provenance"]
    assert p["vintage_classification"] == provenance.VINTAGE_RETROSPECTIVE
    assert p["adjustment_policy"] == provenance.ADJUSTMENT_RETROSPECTIVE
    assert p["provider"] == "yahoo_finance_chart_v8"
    assert p["price_field"] == "close"
    assert p["frequency"] == "1_day"
    assert p["n_rows"] == len(d["rows"])
    assert p["symbol"] == "TEST"
    assert len(p["known_limitations"]) >= 3
    assert d["vintage_classification"] == provenance.VINTAGE_RETROSPECTIVE


def test_provenance_never_claims_vintage_verified(monkeypatch, geometric_rows):
    _patch(monkeypatch, yahoo_payload(geometric_rows))
    d = data.fetch_daily("TEST", as_of=dt.date(2021, 12, 31))
    assert d["vintage_classification"] != provenance.VINTAGE_VERIFIED


# ---------- Stage D: calendar report on fetch ----------

def test_clean_series_no_calendar_warnings(monkeypatch):
    """A perfect NYSE session series over a holiday-containing span."""
    from conftest import session_series
    rows = session_series(300, start=dt.date(2023, 1, 2))
    _patch(monkeypatch, yahoo_payload(rows))
    d = data.fetch_daily("TEST", as_of=rows[-1][0])
    rep = d["calendar_report"]
    assert rep["clean"] is True
    assert d["calendar_warnings"] == []


def test_sandy_dates_not_flagged_as_missing(monkeypatch):
    """Series spanning 2012 with Sandy closures absent must not flag them."""
    from conftest import session_series
    # real NYSE sessions from 2011-06-01 through 2012-11-02 (Sandy closures
    # 10-29/30 are not sessions, so they are simply absent)
    rows = session_series(380, start=dt.date(2011, 6, 1))
    rows = [(d, c) for d, c in rows if d <= dt.date(2012, 11, 2)]
    assert len(rows) >= 260
    assert any(d == dt.date(2012, 10, 26) for d, _ in rows)
    assert not any(d in (dt.date(2012, 10, 29), dt.date(2012, 10, 30))
                   for d, _ in rows)
    _patch(monkeypatch, yahoo_payload(rows))
    d = data.fetch_daily("TEST", as_of=dt.date(2012, 11, 2))
    missing = {m["date"] for m in d["calendar_report"]["missing_sessions"]}
    assert "2012-10-29" not in missing  # closure, NOT missing data
    assert "2012-10-30" not in missing
    assert d["calendar_report"]["clean"] is True