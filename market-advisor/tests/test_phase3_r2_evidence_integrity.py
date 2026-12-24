"""Phase 3 corrective revision R2 tests: complete corporate-action evidence
preservation, unknown-category fail-closed policy, and hardened structural
validation of snapshots.

Offline and deterministic; synthetic Yahoo-shaped fixtures mirror the real
response structure. No network, credentials, or system-date dependence.
"""
import datetime as dt
import json
import os

import pytest

import corporate_actions as CA
import data as mkt_data
import provenance
import snapshot_store as SS


# ---------------------------------------------------------------- fixtures

def _prov(**over):
    kwargs = dict(
        provider="yahoo_finance_chart_v8",
        url="https://example.invalid/chart",
        symbol="TEST",
        fetched_at="2026-12-20T00:00:00+00:00",
        requested_start=None,
        requested_end="2026-12-20",
        actual_first="2020-01-02",
        actual_last="2026-12-19",
        n_rows=3,
        frequency="1_day",
        price_field="close",
        adjustment_policy=provenance.ADJUSTMENT_RETROSPECTIVE,
        currency="USD",
        payload_sha256="a" * 64,
        vintage=provenance.VINTAGE_RETROSPECTIVE,
        limitations=list(provenance.YAHOO_RETROSPECTIVE_LIMITATIONS),
    )
    kwargs.update(over)
    return provenance.make_provenance(**kwargs)


def _identity(**over):
    base = {
        "symbol": "TEST",
        "provider_exchange_code": "NMS",
        "provider_exchange_name": "NasdaqGS",
        "exchange_timezone": "America/New_York",
        "currency": "USD",
        "instrument_type": "EQUITY",
        "stable_identifier": None,
        "identity_source": "yahoo_chart_meta",
        "identity_complete": True,
        "identity_notes": [],
    }
    base.update(over)
    return base


def _market_open_epoch(y, m, d):
    """Epoch seconds at 09:30 America/New_York (R3 verified convention:
    Yahoo event timestamps are exchange-local market instants)."""
    from zoneinfo import ZoneInfo
    local = dt.datetime(y, m, d, 9, 30, tzinfo=ZoneInfo("America/New_York"))
    return int(local.timestamp())


def _yahoo_payload(**over):
    """Realistic Yahoo v8 chart payload shape. Event timestamps are
    exchange-local market-open instants (R3 convention, verified against
    60/60 live AAPL events)."""
    payload = {
        "chart": {"result": [{
            "meta": {"symbol": "TEST", "instrumentType": "EQUITY",
                     "currency": "USD", "exchangeName": "NMS",
                     "fullExchangeName": "NasdaqGS",
                     "exchangeTimezoneName": "America/New_York"},
            "timestamp": [1765929600, 1766016000, 1766102400],
            "indicators": {
                "quote": [{"close": [100.0, 101.5, 102.25]}],
                "adjclose": [{"adjclose": [98.1, 99.5, 100.2]}],
            },
            "events": {
                "dividends": {
                    str(_market_open_epoch(2025, 12, 31)):
                        {"amount": 0.25,
                         "date": _market_open_epoch(2025, 12, 31)},
                    str(_market_open_epoch(2024, 1, 2)):
                        {"amount": 0.24,
                         "date": _market_open_epoch(2024, 1, 2),
                         "currency": "USD"},
                },
                # real anchor: the 2020-08-31 4:1 AAPL split
                "splits": {
                    "1598880600": {"date": 1598880600, "numerator": 4.0,
                                   "denominator": 1.0, "splitRatio": "4:1"},
                },
            },
        }]}
    }
    for k, v in over.items():
        if v is None:
            payload["chart"]["result"][0].pop(k, None)
        else:
            payload["chart"]["result"][0][k] = v
    return payload


def _fetched(events=None):
    rows = [(dt.date(2026, 12, 17), 100.0),
            (dt.date(2026, 12, 18), 101.5),
            (dt.date(2026, 12, 19), 102.25)]
    rep = CA.extract_events(events if events is not None
                            else _yahoo_payload(),
                            exchange_tz="America/New_York")
    adm = CA.outcome_admissibility("2020-01-02", "2026-12-19", rep)
    return {"symbol": "TEST", "rows": rows,
            "provenance": _prov(),
            "exchange_identity": _identity(),
            "as_of": "2026-12-20",
            "calendar_report": None, "calendar_warnings": [],
            "stale": False, "stale_days": 1,
            "corporate_actions": {
                "events_report": rep,
                "return_basis": CA.RETURN_BASIS,
                "return_basis_note": CA.RETURN_BASIS_NOTE,
                "fields_consumed": ["close"],
                "admissibility": adm}}


def _capture(tmp_path, fetched=None):
    return SS.capture_and_store(fetched or _fetched(), str(tmp_path))


# =========================================================== 2. evidence

def test_complete_event_report_round_trip(tmp_path):
    """Every field of the normalized report survives capture and reload."""
    f = _fetched()
    original = json.loads(json.dumps(f["corporate_actions"]["events_report"]))
    rec = _capture(tmp_path, f)
    env = SS.load_envelope(rec["snapshot_dir"])
    stored = env["corporate_action_evidence"]
    assert stored == original
    for key in ("events_field_present", "events_field_empty",
                "categories_requested", "categories_absent", "events",
                "malformed", "status", "exchange_timezone"):
        assert key in stored


def test_original_provider_records_preserved(tmp_path):
    rec = _capture(tmp_path)
    ev = SS.load_corporate_action_evidence(rec["snapshot_dir"])
    split = [e for e in ev["events"] if e["category"] == "splits"][0]
    assert split["original_record"] == {
        "date": 1598880600, "numerator": 4.0, "denominator": 1.0,
        "splitRatio": "4:1"}
    div_ts = str(_market_open_epoch(2024, 1, 2))
    div = [e for e in ev["events"]
           if e["category"] == "dividends"
           and e["timestamp_key"] == div_ts][0]
    assert div["original_record"] == {"amount": 0.24,
                                      "date": int(div_ts),
                                      "currency": "USD"}
    assert div["currency"] == "USD"
    assert div["amount"] == 0.24


def test_original_and_normalized_timestamps_preserved(tmp_path):
    rec = _capture(tmp_path)
    ev = SS.load_corporate_action_evidence(rec["snapshot_dir"])
    split = [e for e in ev["events"] if e["category"] == "splits"][0]
    assert split["original_timestamp"] == 1598880600
    assert split["timestamp_key"] == "1598880600"
    assert split["original_timestamp_int"] == 1598880600
    assert split["normalized_date"] == "2020-08-31"
    assert split["resolved"] is True


def test_malformed_entries_preserved_with_reasons(tmp_path):
    payload = _yahoo_payload(events={
        "dividends": {"1767225600": "not-a-record"}})
    rec = _capture(tmp_path, _fetched(events=payload))
    ev = SS.load_corporate_action_evidence(rec["snapshot_dir"])
    assert ev["malformed"]
    assert "expected an object" in ev["malformed"][0]["reason"]
    assert ev["status"] == "malformed"


def test_unexpected_category_records_preserved(tmp_path):
    payload = _yahoo_payload(events={
        "dividends": {"1767225600": {"amount": 0.25, "date": 1767225600}},
        "mysteryEvent": {"1700000000": {"note": "who knows"}}})
    rec = _capture(tmp_path, _fetched(events=payload))
    ev = SS.load_corporate_action_evidence(rec["snapshot_dir"])
    unk = ev["unexpected_categories"]
    assert "mysteryEvent" in unk
    assert unk["mysteryEvent"]["classification"] == "unreviewed_unknown"
    assert unk["mysteryEvent"]["original_records"] == {
        "1700000000": {"note": "who knows"}}


def test_research_context_reloads_offline(tmp_path):
    rec = _capture(tmp_path)
    assert SS.is_research_context_complete(rec["snapshot_dir"]) is True
    ev = SS.load_corporate_action_evidence(rec["snapshot_dir"])
    assert len(ev["events"]) == 3


def test_research_context_hash_detects_dividend_alteration(tmp_path):
    rec = _capture(tmp_path)
    p = os.path.join(rec["snapshot_dir"], "payload.json")
    env = json.load(open(p, encoding="utf-8"))
    div = [e for e in env["corporate_action_evidence"]["events"]
           if e["category"] == "dividends"][0]
    div["amount"] = 99.0
    json.dump(env, open(p, "w", encoding="utf-8"), indent=2, sort_keys=True)
    rep = SS.verify_snapshot(rec["snapshot_dir"])
    assert not rep["content_intact"]
    assert any("research_context_sha256" in r for r in rep["reasons"])


def test_research_context_hash_detects_split_ratio_alteration(tmp_path):
    rec = _capture(tmp_path)
    p = os.path.join(rec["snapshot_dir"], "payload.json")
    env = json.load(open(p, encoding="utf-8"))
    split = [e for e in env["corporate_action_evidence"]["events"]
             if e["category"] == "splits"][0]
    split["split_ratio"] = "2:1"
    split["original_record"]["splitRatio"] = "2:1"
    json.dump(env, open(p, "w", encoding="utf-8"), indent=2, sort_keys=True)
    rep = SS.verify_snapshot(rec["snapshot_dir"])
    assert not rep["content_intact"]
    assert any("research_context_sha256" in r for r in rep["reasons"])


def test_research_context_hash_detects_unknown_category_alteration(
        tmp_path):
    payload = _yahoo_payload(events={
        "dividends": {"1767225600": {"amount": 0.25, "date": 1767225600}},
        "mysteryEvent": {"1700000000": {"note": "x"}}})
    rec = _capture(tmp_path, _fetched(events=payload))
    p = os.path.join(rec["snapshot_dir"], "payload.json")
    env = json.load(open(p, encoding="utf-8"))
    unk = env["corporate_action_evidence"]["unexpected_categories"]
    unk["mysteryEvent"]["original_records"] = {"1700000000": {"note": "y"}}
    json.dump(env, open(p, "w", encoding="utf-8"), indent=2, sort_keys=True)
    rep = SS.verify_snapshot(rec["snapshot_dir"])
    assert not rep["content_intact"]


def test_research_context_hash_detects_timezone_alteration(tmp_path):
    rec = _capture(tmp_path)
    p = os.path.join(rec["snapshot_dir"], "payload.json")
    env = json.load(open(p, encoding="utf-8"))
    env["instrument_identity"]["exchange_timezone"] = "Europe/London"
    json.dump(env, open(p, "w", encoding="utf-8"), indent=2, sort_keys=True)
    rep = SS.verify_snapshot(rec["snapshot_dir"])
    assert not rep["content_intact"]
    assert any("research_context_sha256" in r for r in rep["reasons"])


def test_legacy_v1_and_v2_classified_honestly(tmp_path):
    """v1 (summary-only) and v2 (rows, no CA evidence) must never claim
    research-context completeness, and are never silently upgraded."""
    # v2-shaped: rows present, no corporate_action_evidence
    d = tmp_path / "v2"
    d.mkdir()
    rows = [["2026-12-17", 100.0], ["2026-12-18", 101.5]]
    env = {"snapshot_schema": "neco-snapshot-2", "replayable": True,
           "provider": "yahoo_finance_chart_v8", "symbol": "OLD",
           "vintage_classification": provenance.VINTAGE_RETROSPECTIVE,
           "provenance": _prov(), "rows": rows, "n_rows": 2,
           "first_date": "2026-12-17", "last_date": "2026-12-18",
           "rows_payload_sha256": SS.rows_payload_sha256(rows),
           "content_sha256": "y" * 64}
    json.dump(env, open(d / "payload.json", "w", encoding="utf-8"))
    json.dump({"manifest_schema": "neco-snapshot-store-2",
               "snapshot_schema": "neco-snapshot-2",
               "vintage_classification":
                   provenance.VINTAGE_RETROSPECTIVE},
              open(d / "manifest.json", "w", encoding="utf-8"), indent=2)
    assert SS.is_replayable(str(d)) is True
    assert SS.is_research_context_complete(str(d)) is False
    assert SS.load_corporate_action_evidence(str(d)) is None
    rep = SS.verify_snapshot(str(d))
    assert rep["research_context_complete"] is False
    assert any("does not persist complete corporate-action evidence" in n
               for n in rep["admissibility_notes"])


# ================================================== 3. unknown categories

def test_unknown_category_blocks_admissibility():
    payload = _yahoo_payload(events={
        "dividends": {"1767225600": {"amount": 0.25, "date": 1767225600}},
        "mysteryEvent": {"1700000000": {"note": "x"}}})
    rep = CA.extract_events(payload, exchange_tz="America/New_York")
    res = CA.outcome_admissibility("2020-01-01", "2026-12-31", rep)
    assert res["admissible"] is False
    assert res["status"] == "ambiguous_corporate_action"
    assert "mysteryEvent" in res["reason"]


def test_unknown_category_blocks_even_if_no_dates():
    """An unknown category blocks regardless of position: its effect on
    return interpretation is unknown."""
    payload = _yahoo_payload(events={
        "dividends": {},
        "futureThing": {"99999999999": {"x": 1}}})
    rep = CA.extract_events(payload, exchange_tz="America/New_York")
    res = CA.events_in_window(rep, "2020-01-01", "2020-12-31")
    assert res["classifiable"] is False
    assert "futureThing" in res["unknown_categories"]


def test_known_categories_unaffected_by_unknown_policy():
    rep = CA.extract_events(_yahoo_payload(),
                            exchange_tz="America/New_York")
    assert rep.get("unexpected_categories") is None or \
        not rep["unexpected_categories"]
    res = CA.outcome_admissibility("2020-01-01", "2026-12-31", rep)
    assert res["admissible"] is True


def test_allowlist_is_explicit():
    assert CA.UNDERSTOOD_EVENT_CATEGORIES == frozenset(
        {"dividends", "splits", "capitalGains"})


def test_missing_vs_empty_categories_still_distinct():
    payload = _yahoo_payload(events={"dividends": {}})
    rep = CA.extract_events(payload, exchange_tz="America/New_York")
    assert "dividends" not in rep["categories_absent"]  # present, empty
    payload2 = _yahoo_payload(events={"splits": {}})
    rep2 = CA.extract_events(payload2, exchange_tz="America/New_York")
    assert "dividends" in rep2["categories_absent"]     # absent
    assert "splits" not in rep2["categories_absent"]


def test_malformed_still_fails_closed():
    payload = _yahoo_payload(events=["not", "a", "dict"])
    rep = CA.extract_events(payload, exchange_tz="America/New_York")
    assert rep["status"] == "malformed"
    res = CA.outcome_admissibility("2020-01-01", "2026-12-31", rep)
    assert res["admissible"] is False


def test_unknown_category_malformed_bucket_recorded():
    payload = _yahoo_payload(events={"weirdCat": "just-a-string"})
    rep = CA.extract_events(payload, exchange_tz="America/New_York")
    assert "weirdCat" in rep["malformed"][0]["category"] or \
        any(m.get("category") == "weirdCat" for m in rep["malformed"])
    assert rep["unexpected_categories"]["weirdCat"]["raw_type"] == "str"


# ============================================== 4. structural validation

def _write_bad(tmp_path, mutate, schema=None):
    """Capture a valid snapshot then mutate the payload for validation
    tests. Returns (dir, report)."""
    rec = _capture(tmp_path)
    p = os.path.join(rec["snapshot_dir"], "payload.json")
    env = json.load(open(p, encoding="utf-8"))
    mutate(env)
    if schema:
        env["snapshot_schema"] = schema
    json.dump(env, open(p, "w", encoding="utf-8"), indent=2,
              sort_keys=True)
    return rec["snapshot_dir"], SS.verify_snapshot(rec["snapshot_dir"])


def test_missing_required_payload_field_detected(tmp_path):
    d, rep = _write_bad(tmp_path, lambda e: e.pop("rows_payload_sha256"))
    assert not rep["structural_valid"]
    assert any("rows_payload_sha256" in r for r in rep["reasons"])


def test_missing_required_manifest_field_detected(tmp_path):
    rec = _capture(tmp_path)
    p = os.path.join(rec["snapshot_dir"], "manifest.json")
    man = json.load(open(p, encoding="utf-8"))
    man.pop("research_context_sha256")
    json.dump(man, open(p, "w", encoding="utf-8"), indent=2, sort_keys=True)
    rep = SS.verify_snapshot(rec["snapshot_dir"])
    assert not rep["structural_valid"]
    assert any("research_context_sha256" in r for r in rep["reasons"])


def test_wrong_row_type_detected(tmp_path):
    d, rep = _write_bad(tmp_path, lambda e: e.__setitem__(
        "rows", [["2026-12-17", 100.0], "not-a-row"]))
    assert not rep["structural_valid"]
    assert rep["replayable"] is False


def test_invalid_date_detected(tmp_path):
    d, rep = _write_bad(tmp_path, lambda e: e["rows"].__setitem__(
        0, ["2026-13-99", 100.0]))
    assert not rep["structural_valid"]
    assert any("ISO 8601" in r for r in rep["reasons"])


def test_duplicate_dates_detected(tmp_path):
    def m(e):
        e["rows"][1][0] = e["rows"][0][0]
    d, rep = _write_bad(tmp_path, m)
    assert not rep["structural_valid"]
    assert any("strictly ascending" in r for r in rep["reasons"])


def test_unsorted_dates_detected(tmp_path):
    def m(e):
        e["rows"][0][0] = "2026-12-19"
        e["rows"][2][0] = "2026-12-17"
    d, rep = _write_bad(tmp_path, m)
    assert not rep["structural_valid"]


def test_non_finite_price_detected(tmp_path):
    d, rep = _write_bad(tmp_path, lambda e: e["rows"].__setitem__(
        0, ["2026-12-17", float("nan")]))
    # NaN is not valid JSON; the mutation round-trips as null ->
    # type failure, still a structural rejection
    assert not rep["structural_valid"]


def test_zero_and_negative_prices_detected(tmp_path):
    d, rep = _write_bad(tmp_path, lambda e: e["rows"].__setitem__(
        0, ["2026-12-17", 0.0]))
    assert not rep["structural_valid"]
    assert any("not positive" in r for r in rep["reasons"])


def test_inconsistent_row_count_detected(tmp_path):
    d, rep = _write_bad(tmp_path, lambda e: e.__setitem__("n_rows", 99))
    assert not rep["structural_valid"]
    assert any("n_rows" in r for r in rep["reasons"])


def test_incorrect_first_last_date_detected(tmp_path):
    d, rep = _write_bad(tmp_path, lambda e: e.__setitem__(
        "first_date", "1999-01-01"))
    assert not rep["structural_valid"]
    assert any("first_date" in r for r in rep["reasons"])


def test_corrupt_json_returns_structured_failure(tmp_path):
    rec = _capture(tmp_path)
    p = os.path.join(rec["snapshot_dir"], "payload.json")
    open(p, "w", encoding="utf-8").write("{not json at all")
    rep = SS.verify_snapshot(rec["snapshot_dir"])
    assert rep["ok"] is False
    assert rep["structural_valid"] is False
    assert any("unparseable" in r for r in rep["reasons"])
    assert rep["replayable"] is False


def test_missing_manifest_returns_structured_failure(tmp_path):
    rec = _capture(tmp_path)
    os.remove(os.path.join(rec["snapshot_dir"], "manifest.json"))
    rep = SS.verify_snapshot(rec["snapshot_dir"])
    assert rep["ok"] is False
    assert any("missing manifest.json" in r for r in rep["reasons"])


def test_manifest_schema_mismatch_detected(tmp_path):
    rec = _capture(tmp_path)
    p = os.path.join(rec["snapshot_dir"], "manifest.json")
    man = json.load(open(p, encoding="utf-8"))
    man["manifest_schema"] = "neco-snapshot-store-99"
    json.dump(man, open(p, "w", encoding="utf-8"), indent=2, sort_keys=True)
    rep = SS.verify_snapshot(rec["snapshot_dir"])
    assert not rep["structural_valid"]
    assert any("manifest_schema" in r for r in rep["reasons"])


def test_verifier_never_raises_on_hostile_input(tmp_path):
    """Every hostile mutation must yield a structured report, not an
    exception."""
    mutations = [
        lambda e: e.clear(),
        lambda e: e.__setitem__("rows", {"not": "a list"}),
        lambda e: e.__setitem__("rows", [None, None]),
        lambda e: e.__setitem__("n_rows", "three"),
        lambda e: e.__setitem__("instrument_identity", "nope"),
        lambda e: e.__setitem__("corporate_action_evidence", 42),
    ]
    for i, m in enumerate(mutations):
        d = tmp_path / f"case{i}"
        d.mkdir()
        rec = _capture(tmp_path)
        env = SS.load_envelope(rec["snapshot_dir"])
        m(env)
        json.dump(env, open(d / "payload.json", "w", encoding="utf-8"),
                  indent=2, sort_keys=True)
        json.dump(SS.manifest_of(rec["snapshot_dir"]),
                  open(d / "manifest.json", "w", encoding="utf-8"),
                  indent=2, sort_keys=True)
        rep = SS.verify_snapshot(str(d))   # must not raise
        assert isinstance(rep, dict)
        assert rep["ok"] is False


def test_v2_snapshot_rows_still_load(tmp_path):
    """Backward compatibility: v2 rows load and verify as price-replayable
    even though research context is absent."""
    rec = _capture(tmp_path)
    d = tmp_path / "as_v2"
    d.mkdir()
    env = SS.load_envelope(rec["snapshot_dir"])
    env["snapshot_schema"] = "neco-snapshot-2"
    env.pop("corporate_action_evidence", None)
    env.pop("research_context_sha256", None)
    env.pop("research_context_complete", None)
    json.dump(env, open(d / "payload.json", "w", encoding="utf-8"),
              indent=2, sort_keys=True)
    man = SS.manifest_of(rec["snapshot_dir"])
    man["manifest_schema"] = "neco-snapshot-store-2"
    man["snapshot_schema"] = "neco-snapshot-2"
    man.pop("research_context_sha256", None)
    man.pop("research_context_complete", None)
    json.dump(man, open(d / "manifest.json", "w", encoding="utf-8"),
              indent=2, sort_keys=True)
    assert SS.is_replayable(str(d)) is True
    rows = SS.load_rows(str(d))
    assert len(rows) == 3
    assert SS.is_research_context_complete(str(d)) is False


def test_capture_writes_v3_with_full_evidence(tmp_path):
    rec = _capture(tmp_path)
    env = SS.load_envelope(rec["snapshot_dir"])
    assert env["snapshot_schema"] == "neco-snapshot-3"
    assert env["research_context_complete"] is True
    ev = env["corporate_action_evidence"]
    assert ev["status"] == "extracted"
    assert len(ev["events"]) == 3
    assert "dividends" in ev["categories_requested"]
    assert "capitalGains" in ev["categories_absent"]