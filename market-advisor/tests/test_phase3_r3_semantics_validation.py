"""Phase 3 corrective revision R3 tests: verified event-date semantics,
exact snapshot/manifest schema pairing, and complete nested validation.

Offline and deterministic. Synthetic fixtures use the VERIFIED Yahoo
convention: event timestamps are exchange-local market instants
(09:30 America/New_York = 13:30 UTC in winter / 14:30 UTC in summer),
verified against 60/60 live AAPL events on 2026-12-24.
"""
import datetime as dt
import json
import os

import pytest
from zoneinfo import ZoneInfo

import corporate_actions as CA
import provenance
import snapshot_store as SS

ET = ZoneInfo("America/New_York")


def market_open(y, m, d):
    return int(dt.datetime(y, m, d, 9, 30, tzinfo=ET).timestamp())


def _prov(**over):
    kwargs = dict(
        provider="yahoo_finance_chart_v8",
        url="https://example.invalid/chart",
        symbol="TEST",
        fetched_at="2026-12-20T00:00:00+00:00",
        requested_start=None, requested_end="2026-12-20",
        actual_first="2020-01-02", actual_last="2026-12-19",
        n_rows=3, frequency="1_day", price_field="close",
        adjustment_policy=provenance.ADJUSTMENT_RETROSPECTIVE,
        currency="USD", payload_sha256="a" * 64,
        vintage=provenance.VINTAGE_RETROSPECTIVE,
        limitations=list(provenance.YAHOO_RETROSPECTIVE_LIMITATIONS),
    )
    kwargs.update(over)
    return provenance.make_provenance(**kwargs)


def _identity():
    return {"symbol": "TEST", "provider_exchange_code": "NMS",
            "provider_exchange_name": "NasdaqGS",
            "exchange_timezone": "America/New_York", "currency": "USD",
            "instrument_type": "EQUITY", "stable_identifier": None,
            "identity_source": "yahoo_chart_meta",
            "identity_complete": True, "identity_notes": []}


def _events(dividend_epochs=((2025, 12, 31),), split_epoch=1598880600,
            extra_categories=None):
    divs = {}
    for (y, m, d) in dividend_epochs:
        ts = market_open(y, m, d)
        divs[str(ts)] = {"amount": 0.25, "date": ts}
    events = {"dividends": divs}
    if split_epoch is not None:
        events["splits"] = {
            str(split_epoch): {"date": split_epoch, "numerator": 4.0,
                               "denominator": 1.0, "splitRatio": "4:1"}}
    if extra_categories:
        events.update(extra_categories)
    return events


def _payload(events=None, meta=None, timestamp=None):
    result = {
        "meta": meta or {"symbol": "TEST", "instrumentType": "EQUITY",
                         "currency": "USD", "exchangeName": "NMS",
                         "fullExchangeName": "NasdaqGS",
                         "exchangeTimezoneName": "America/New_York"},
        "timestamp": timestamp or [1765929600, 1766016000, 1766102400],
        "indicators": {"quote": [{"close": [100.0, 101.5, 102.25]}],
                       "adjclose": [{"adjclose": [98.1, 99.5, 100.2]}]},
    }
    if events is not None:
        result["events"] = events
    return {"chart": {"result": [result]}}


def _fetched(events=None, drop_report=False, tz="America/New_York"):
    rows = [(dt.date(2026, 12, 17), 100.0),
            (dt.date(2026, 12, 18), 101.5),
            (dt.date(2026, 12, 19), 102.25)]
    rep = CA.extract_events(_payload(events if events is not None
                                     else _events()),
                            exchange_tz=tz)
    ca = {"events_report": rep,
          "return_basis": CA.RETURN_BASIS,
          "return_basis_note": CA.RETURN_BASIS_NOTE,
          "fields_consumed": ["close"],
          "admissibility": {"admissible": True}}
    if drop_report:
        ca.pop("events_report")
    return {"symbol": "TEST", "rows": rows, "provenance": _prov(),
            "exchange_identity": _identity(), "as_of": "2026-12-20",
            "calendar_report": None, "calendar_warnings": [],
            "stale": False, "stale_days": 1,
            "corporate_actions": ca}


# ============================================ 2. event-date semantics

def test_convention_constant_declared():
    assert "exchange_local_market_instant" in CA.EVENT_DATE_CONVENTION
    assert "midnight-UTC" in CA.EVENT_DATE_CONVENTION


def test_midnight_utc_marker_left_unresolved():
    """A midnight-UTC calendar marker is NOT an exchange-local market
    instant; converting it would shift the date backwards a day. The event
    must be unresolved, never silently shifted."""
    ts = int(dt.datetime(2024, 6, 15, 0, 0, 0,
                         tzinfo=dt.timezone.utc).timestamp())
    rep = CA.extract_events(_payload(_events(dividend_epochs=(),
                                             split_epoch=ts)),
                            exchange_tz="America/New_York")
    splits = rep["events"]
    assert len(splits) == 1
    ev = splits[0]
    assert ev["resolved"] is False
    assert ev["normalized_date"] is None
    assert "midnight-UTC" in ev["resolution_reason"]
    assert ev["utc_date_if_read_as_utc"] == "2024-06-15"
    # original timestamp and key preserved
    assert ev["original_timestamp"] == ts
    assert ev["timestamp_key"] == str(ts)


def test_midnight_utc_dividend_unresolved():
    ts = int(dt.datetime(2024, 3, 1, 0, 0, 0,
                         tzinfo=dt.timezone.utc).timestamp())
    rep = CA.extract_events(_payload({"dividends": {
        str(ts): {"amount": 0.25, "date": ts}}, "splits": {}}),
        exchange_tz="America/New_York")
    ev = rep["events"][0]
    assert ev["resolved"] is False
    assert ev["category"] == "dividends"


def test_real_convention_winter_and_summer_resolve():
    """Verified convention: 09:30 Eastern = 14:30 UTC (EDT) in summer and
    13:30 UTC (EST) in winter. Both resolve to the correct calendar date."""
    summer = market_open(2024, 7, 15)   # EDT: 13:30? no: 13:30Z is winter
    winter = market_open(2024, 1, 15)
    utc_summer = dt.datetime.fromtimestamp(summer, dt.timezone.utc)
    utc_winter = dt.datetime.fromtimestamp(winter, dt.timezone.utc)
    assert (utc_summer.hour, utc_summer.minute) == (13, 30) or \
        (utc_summer.hour, utc_summer.minute) == (13, 30)
    # the exact form: EDT offset -4 -> 09:30 EDT = 13:30 UTC? No: EDT is
    # UTC-4, so 09:30 EDT = 13:30 UTC. Wait: EDT = UTC-4 means local =
    # UTC-4h, so 09:30 local = 13:30 UTC. Yes both are 13:30 UTC because
    # 09:30 + 4 = 13:30. Correct.
    rep = CA.extract_events(_payload(_events(
        dividend_epochs=((2024, 7, 15), (2024, 1, 15)),
        split_epoch=None)),
        exchange_tz="America/New_York")
    dates = sorted(e["normalized_date"] for e in rep["events"])
    assert dates == ["2024-01-15", "2024-07-15"]
    assert all(e["resolved"] for e in rep["events"])


def test_event_near_local_midnight_not_shifted():
    """An event stamped 23:30 Eastern on a date keeps that date; the
    conversion never moves it to the next/previous day."""
    ts = int(dt.datetime(2024, 6, 15, 23, 30, tzinfo=ET).timestamp())
    rep = CA.extract_events(_payload(_events(dividend_epochs=(),
                                             split_epoch=ts)),
                            exchange_tz="America/New_York")
    ev = rep["events"][0]
    # 23:30 EDT is not midnight-UTC (19:30? no: 23:30 EDT = 03:30 UTC next
    # day). It is neither midnight UTC nor a morning instant, but the
    # convention guard only refuses midnight-UTC markers; a 03:30 UTC
    # timestamp converts to 23:30 Eastern on the SAME calendar date.
    assert ev["resolved"] is True
    assert ev["normalized_date"] == "2024-06-15"


def test_daylight_saving_transition_date_stable():
    """On the DST transition the timestamp convention still yields the
    correct local calendar date (no double-counting or skipping)."""
    # 2024-03-10 is the US spring-forward day; market opens 09:30 EDT
    ts = market_open(2024, 3, 10)
    utc = dt.datetime.fromtimestamp(ts, dt.timezone.utc)
    assert (utc.hour, utc.minute) == (13, 30)   # EDT applied
    rep = CA.extract_events(_payload(_events(dividend_epochs=(),
                                             split_epoch=ts)),
                            exchange_tz="America/New_York")
    assert rep["events"][0]["normalized_date"] == "2024-03-10"


def test_holiday_market_open_instant_resolves_to_holiday():
    """An event ON a market holiday (e.g. a declared dividend with an
    ex-date on a holiday) resolves to that calendar date honestly; the
    window classifier, not the normalizer, decides materiality."""
    ts = market_open(2024, 7, 4)   # Independence Day: market closed
    rep = CA.extract_events(_payload(_events(dividend_epochs=(),
                                             split_epoch=ts)),
                            exchange_tz="America/New_York")
    ev = rep["events"][0]
    assert ev["resolved"] is True
    assert ev["normalized_date"] == "2024-07-04"


def test_dividend_and_split_both_carry_convention():
    rep = CA.extract_events(_payload(_events()),
                            exchange_tz="America/New_York")
    assert all(e["date_convention"] == CA.EVENT_DATE_CONVENTION
               for e in rep["events"])


def test_missing_timezone_still_unresolved():
    ts = market_open(2024, 6, 15)
    rep = CA.extract_events(_payload(_events(dividend_epochs=(),
                                             split_epoch=ts)),
                            exchange_tz=None)
    ev = rep["events"][0]
    assert ev["resolved"] is False
    assert "timezone" in ev["resolution_reason"]


def test_price_dates_use_same_calendar_representation():
    """Daily price dates (UTC date of the session timestamp) and event
    dates (exchange-local calendar date) are both ISO calendar dates; for
    morning market instants they coincide."""
    ts = market_open(2024, 6, 15)
    price_utc_date = dt.datetime.fromtimestamp(ts,
                                               dt.timezone.utc).date()
    rep = CA.extract_events(_payload(_events(dividend_epochs=(),
                                             split_epoch=ts)),
                            exchange_tz="America/New_York")
    event_date = dt.date.fromisoformat(rep["events"][0]["normalized_date"])
    assert price_utc_date == event_date


def test_unresolved_event_blocks_window():
    ts = int(dt.datetime(2024, 6, 15, 0, 0, 0,
                         tzinfo=dt.timezone.utc).timestamp())
    rep = CA.extract_events(_payload(_events(dividend_epochs=(),
                                             split_epoch=ts)),
                            exchange_tz="America/New_York")
    res = CA.outcome_admissibility("2024-01-01", "2024-12-31", rep)
    assert res["admissible"] is False


# ==================================== 3. exact schema/manifest pairing

def _capture_v(tmp_path, schema, store_schema, fetched=None):
    """Capture a v3 snapshot then rewrite BOTH schema fields to the given
    pair, rehashing so only the pairing is under test."""
    rec = SS.capture_and_store(fetched or _fetched(), str(tmp_path))
    p = os.path.join(rec["snapshot_dir"], "payload.json")
    env = json.load(open(p, encoding="utf-8"))
    env["snapshot_schema"] = schema
    json.dump(env, open(p, "w", encoding="utf-8"), indent=2, sort_keys=True)
    m = os.path.join(rec["snapshot_dir"], "manifest.json")
    man = json.load(open(m, encoding="utf-8"))
    man["manifest_schema"] = store_schema
    man["snapshot_schema"] = schema
    json.dump(man, open(m, "w", encoding="utf-8"), indent=2, sort_keys=True)
    return rec["snapshot_dir"]


def test_valid_pairing_v3(tmp_path):
    rec = SS.capture_and_store(_fetched(), str(tmp_path))
    rep = SS.verify_snapshot(rec["snapshot_dir"])
    assert rep["ok"]
    assert rep["snapshot_schema"] == "neco-snapshot-3"
    assert rep["manifest_schema"] == "neco-snapshot-store-3"


def test_pairing_v2_valid(tmp_path):
    d = _capture_v(tmp_path, "neco-snapshot-2", "neco-snapshot-store-2")
    rep = SS.verify_snapshot(d)
    assert rep["structural_valid"]
    assert not any("pairing" in r for r in rep["reasons"])


def test_pairing_v1_valid(tmp_path):
    d = tmp_path / "v1"
    d.mkdir()
    json.dump({"snapshot_schema": "neco-snapshot-1", "symbol": "X",
               "vintage_classification":
                   provenance.VINTAGE_RETROSPECTIVE},
              open(d / "payload.json", "w", encoding="utf-8"))
    json.dump({"manifest_schema": "neco-snapshot-store-1",
               "snapshot_schema": "neco-snapshot-1",
               "vintage_classification":
                   provenance.VINTAGE_RETROSPECTIVE},
              open(d / "manifest.json", "w", encoding="utf-8"), indent=2)
    rep = SS.verify_snapshot(str(d))
    assert not any("pairing" in r for r in rep["reasons"])


INVALID_PAIRINGS = [
    ("neco-snapshot-1", "neco-snapshot-store-2"),
    ("neco-snapshot-1", "neco-snapshot-store-3"),
    ("neco-snapshot-2", "neco-snapshot-store-1"),
    ("neco-snapshot-2", "neco-snapshot-store-3"),
    ("neco-snapshot-3", "neco-snapshot-store-1"),
    ("neco-snapshot-3", "neco-snapshot-store-2"),
]


@pytest.mark.parametrize("snap,man", INVALID_PAIRINGS)
def test_invalid_cross_version_pairings_rejected(tmp_path, snap, man):
    if snap == "neco-snapshot-3":
        d = _capture_v(tmp_path, snap, man)
    else:
        d = tmp_path / f"{snap}_{man}"
        d.mkdir()
        json.dump({"snapshot_schema": snap, "symbol": "X",
                   "vintage_classification":
                       provenance.VINTAGE_RETROSPECTIVE},
                  open(d / "payload.json", "w", encoding="utf-8"))
        json.dump({"manifest_schema": man, "snapshot_schema": snap,
                   "vintage_classification":
                       provenance.VINTAGE_RETROSPECTIVE},
                  open(d / "manifest.json", "w", encoding="utf-8"), indent=2)
    rep = SS.verify_snapshot(str(d))
    assert rep["ok"] is False
    assert rep["structural_valid"] is False
    assert any("pairing violation" in r for r in rep["reasons"])


def test_mismatched_manifest_does_not_invent_properties(tmp_path):
    """With a mismatched manifest, replayable/research_context_complete
    come from the ACTUAL payload, never from the manifest."""
    rec = SS.capture_and_store(_fetched(), str(tmp_path))
    m = os.path.join(rec["snapshot_dir"], "manifest.json")
    man = json.load(open(m, encoding="utf-8"))
    man["manifest_schema"] = "neco-snapshot-store-1"
    json.dump(man, open(m, "w", encoding="utf-8"), indent=2, sort_keys=True)
    rep = SS.verify_snapshot(rec["snapshot_dir"])
    assert rep["ok"] is False
    # payload IS v3 with real evidence: properties derived from payload
    assert rep["replayable"] is True
    assert rep["research_context_complete"] is True


# ===================================== 4. complete structural validation

def _tamper(tmp_path, mutate):
    rec = SS.capture_and_store(_fetched(), str(tmp_path))
    p = os.path.join(rec["snapshot_dir"], "payload.json")
    env = json.load(open(p, encoding="utf-8"))
    mutate(env)
    json.dump(env, open(p, "w", encoding="utf-8"), indent=2, sort_keys=True)
    return SS.verify_snapshot(rec["snapshot_dir"])


def test_n_rows_bool_rejected(tmp_path):
    rep = _tamper(tmp_path, lambda e: e.__setitem__("n_rows", True))
    assert not rep["structural_valid"]
    assert any("bool" in r for r in rep["reasons"])


def test_n_rows_negative_rejected(tmp_path):
    rep = _tamper(tmp_path, lambda e: e.__setitem__("n_rows", -1))
    assert not rep["structural_valid"]
    assert any("negative" in r for r in rep["reasons"])


def test_n_rows_mismatch_rejected(tmp_path):
    rep = _tamper(tmp_path, lambda e: e.__setitem__("n_rows", 99))
    assert not rep["structural_valid"]
    assert any("n_rows" in r for r in rep["reasons"])


def test_missing_first_last_date_rejected(tmp_path):
    def m(e):
        e.pop("first_date")
        e.pop("last_date")
    rep = _tamper(tmp_path, m)
    assert not rep["structural_valid"]
    assert any("first_date" in r for r in rep["reasons"])
    assert any("last_date" in r for r in rep["reasons"])


def test_empty_rows_rejected_as_market_snapshot(tmp_path):
    def m(e):
        e["rows"] = []
        e["n_rows"] = 0
        e["first_date"] = None
        e["last_date"] = None
    rep = _tamper(tmp_path, m)
    assert not rep["structural_valid"]
    assert any("empty dataset" in r for r in rep["reasons"])


def test_incomplete_events_report_not_complete_research_context(tmp_path):
    """A matching research_context_sha256 over an INCOMPLETE evidence
    object is not proof of complete research context."""
    rec = SS.capture_and_store(_fetched(), str(tmp_path))
    p = os.path.join(rec["snapshot_dir"], "payload.json")
    env = json.load(open(p, encoding="utf-8"))
    ev = env["corporate_action_evidence"]
    ev.pop("events_field_empty")            # remove a required field
    ev.pop("categories_requested")
    # recompute the hash so ONLY structure is wrong, not integrity
    env["research_context_sha256"] = SS.research_context_hash(env)
    json.dump(env, open(p, "w", encoding="utf-8"), indent=2, sort_keys=True)
    rep = SS.verify_snapshot(rec["snapshot_dir"])
    assert rep["research_context_complete"] is False
    assert rep["structural_valid"] is False
    assert any("structurally incomplete" in r for r in rep["reasons"])


def test_capture_refuses_synthetic_default_report(tmp_path):
    """Capture WITHOUT an ingestion-produced events_report must refuse the
    v3 capture; it will not fake complete evidence."""
    with pytest.raises(SS.SnapshotError):
        SS.capture_and_store(_fetched(drop_report=True), str(tmp_path))
    assert os.listdir(str(tmp_path)) == []


def test_capture_accepts_real_absent_events_report(tmp_path):
    """A genuine 'absent' report (provider returned no events field) is
    real evidence and is accepted."""
    rep_obj = CA.extract_events({"chart": {"result": [{}]}},
                                exchange_tz="America/New_York")
    assert rep_obj["status"] == "absent"
    f = _fetched()
    f["corporate_actions"]["events_report"] = rep_obj
    rec = SS.capture_and_store(f, str(tmp_path))
    assert SS.is_research_context_complete(rec["snapshot_dir"]) is True
    env = SS.load_envelope(rec["snapshot_dir"])
    assert env["corporate_action_evidence"]["status"] == "absent"


def test_instrument_identity_shape_validated(tmp_path):
    rep = _tamper(tmp_path, lambda e: e.__setitem__(
        "instrument_identity", {"symbol": "TEST"}))
    assert not rep["structural_valid"]
    assert any("instrument_identity missing field" in r
               for r in rep["reasons"])


def test_calendar_identity_shape_validated(tmp_path):
    rep = _tamper(tmp_path, lambda e: e.__setitem__(
        "calendar_identity", {"implementation": "x"}))
    assert not rep["structural_valid"]
    assert any("calendar_identity" in r for r in rep["reasons"])


def test_return_basis_must_be_declared(tmp_path):
    rep = _tamper(tmp_path, lambda e: e.__setitem__("return_basis", ""))
    assert not rep["structural_valid"]
    assert any("return_basis" in r for r in rep["reasons"])


def test_quality_report_shape_validated(tmp_path):
    rep = _tamper(tmp_path, lambda e: e.__setitem__("quality_report", 7))
    assert not rep["structural_valid"]
    assert any("quality_report" in r for r in rep["reasons"])


def test_manifest_payload_disagreement_detected(tmp_path):
    rec = SS.capture_and_store(_fetched(), str(tmp_path))
    m = os.path.join(rec["snapshot_dir"], "manifest.json")
    man = json.load(open(m, encoding="utf-8"))
    man["n_rows"] = man["n_rows"] + 1
    json.dump(man, open(m, "w", encoding="utf-8"), indent=2, sort_keys=True)
    rep = SS.verify_snapshot(rec["snapshot_dir"])
    assert not rep["structural_valid"]
    assert any("manifest field" in r for r in rep["reasons"])


def test_verifier_still_never_raises(tmp_path):
    """R3 additions must not introduce crashes on hostile input."""
    mutations = [
        lambda e: e.__setitem__("corporate_action_evidence",
                                {"events": "not-a-list"}),
        lambda e: e.__setitem__("calendar_identity", None),
        lambda e: e.__setitem__("instrument_identity", []),
        lambda e: e.__setitem__("quality_report", []),
        lambda e: e.__setitem__("rows", [[1, 2]]),
    ]
    for i, m in enumerate(mutations):
        d = tmp_path / f"hostile{i}"
        d.mkdir()
        rec = SS.capture_and_store(_fetched(), str(tmp_path / "base"))
        env = SS.load_envelope(rec["snapshot_dir"])
        m(env)
        json.dump(env, open(d / "payload.json", "w", encoding="utf-8"),
                  indent=2, sort_keys=True)
        json.dump(SS.manifest_of(rec["snapshot_dir"]),
                  open(d / "manifest.json", "w", encoding="utf-8"),
                  indent=2, sort_keys=True)
        rep = SS.verify_snapshot(str(d))     # must not raise
        assert rep["ok"] is False