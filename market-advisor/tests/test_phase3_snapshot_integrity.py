"""Phase 3 corrective-revision tests: replayable snapshots, real Yahoo
corporate-action parsing, provider-derived exchange identity, and
transaction-safe capture.

Offline and deterministic: synthetic fixtures mirror the REAL Yahoo v8 chart
shape (events as dicts keyed by epoch-string timestamp), verified against a
live probe on 2026-12-24. No network, no credentials, no system date.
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
    """Nasdaq-listed identity, matching the live AAPL/MSFT metadata."""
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


def _fetched(**prov_over):
    rows = [(dt.date(2026, 12, 17), 100.0),
            (dt.date(2026, 12, 18), 101.5),
            (dt.date(2026, 12, 19), 102.25)]
    return {"symbol": "TEST", "rows": rows,
            "provenance": _prov(**prov_over),
            "exchange_identity": _identity(),
            "as_of": "2026-12-20",
            "calendar_report": None, "calendar_warnings": [],
            "stale": False, "stale_days": 1,
            "corporate_actions": {
                "events_report": CA.extract_events(
                    _yahoo_payload(), exchange_tz="America/New_York"),
                "return_basis": CA.RETURN_BASIS,
                "return_basis_note": CA.RETURN_BASIS_NOTE,
                "fields_consumed": ["close"],
                "admissibility": {"admissible": True}}}


def _market_open_epoch(y, m, d):
    """Epoch seconds at 09:30 America/New_York on a calendar date.

    R3: Yahoo event timestamps are exchange-LOCAL market instants (verified
    2026-12-24 against 60/60 live AAPL events: 13:30 UTC in winter /
    14:30 UTC in summer = 09:30 Eastern). Fixtures must use the same form.
    """
    from zoneinfo import ZoneInfo
    import datetime as _dt
    local = _dt.datetime(y, m, d, 9, 30, tzinfo=ZoneInfo("America/New_York"))
    return int(local.timestamp())


def _yahoo_payload(**over):
    """Realistic Yahoo v8 chart payload: events are dicts keyed by epoch
    strings, not lists of records with startDate. Timestamps are
    exchange-local market-open instants (R3 convention)."""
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
                         "date": _market_open_epoch(2024, 1, 2)},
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


# =============================================================== 2. replayability

def test_capture_reload_produces_identical_rows(tmp_path):
    f = _fetched()
    rec = SS.capture_and_store(f, str(tmp_path))
    reloaded = SS.load_rows(rec["snapshot_dir"])
    assert reloaded == list(f["rows"])
    for (d1, v1), (d2, v2) in zip(reloaded, f["rows"]):
        assert d1 == d2 and v1 == v2
        assert isinstance(d1, dt.date) and isinstance(v1, float)


def test_recomputed_content_hash_matches_original(tmp_path):
    f = _fetched()
    rec = SS.capture_and_store(f, str(tmp_path))
    env = SS.load_envelope(rec["snapshot_dir"])
    assert SS.content_hash(env) == env["content_sha256"] == rec["content_sha256"]
    assert SS.rows_payload_sha256(SS.load_rows(rec["snapshot_dir"])) == \
        env["rows_payload_sha256"]


def test_altering_a_stored_row_is_detected(tmp_path):
    rec = SS.capture_and_store(_fetched(), str(tmp_path))
    p = os.path.join(rec["snapshot_dir"], "payload.json")
    env = json.load(open(p, encoding="utf-8"))
    env["rows"][1][1] = 999.99          # tamper one value
    json.dump(env, open(p, "w", encoding="utf-8"), indent=2, sort_keys=True)
    rep = SS.verify_snapshot(rec["snapshot_dir"])
    assert not rep["content_intact"]
    assert any("content hash" in r for r in rep["reasons"])


def test_altering_provenance_is_detected(tmp_path):
    rec = SS.capture_and_store(_fetched(), str(tmp_path))
    p = os.path.join(rec["snapshot_dir"], "payload.json")
    env = json.load(open(p, encoding="utf-8"))
    env["provenance"]["symbol"] = "EVIL"
    json.dump(env, open(p, "w", encoding="utf-8"), indent=2, sort_keys=True)
    rep = SS.verify_snapshot(rec["snapshot_dir"])
    assert not rep["content_intact"]
    assert any("content hash" in r for r in rep["reasons"])


def test_snapshot_used_without_network(tmp_path, monkeypatch):
    """Reload must work with no network access at all."""
    rec = SS.capture_and_store(_fetched(), str(tmp_path))

    def _boom(*a, **k):
        raise AssertionError("network access attempted during reload")

    monkeypatch.setattr("urllib.request.urlopen", _boom)
    rows = SS.load_rows(rec["snapshot_dir"])
    assert len(rows) == 3
    rep = SS.verify_snapshot(rec["snapshot_dir"])
    assert rep["ok"] and rep["replayable"]


def test_legacy_snapshot_not_reported_replayable(tmp_path):
    """A summary-only neco-snapshot-1 (no rows) must never claim replay."""
    d = tmp_path / "legacy"
    d.mkdir()
    env = {"snapshot_schema": SS.SNAPSHOT_SCHEMA_LEGACY,
           "replayable": False, "provider": "yahoo_finance_chart_v8",
           "symbol": "OLD", "vintage_classification":
           provenance.VINTAGE_RETROSPECTIVE,
           "content_sha256": "x" * 64, "n_rows": 0}
    json.dump(env, open(d / "payload.json", "w", encoding="utf-8"))
    json.dump({"manifest_schema": "neco-snapshot-store-2",
               "snapshot_schema": SS.SNAPSHOT_SCHEMA_LEGACY,
               "replayable": False,
               "vintage_classification": provenance.VINTAGE_RETROSPECTIVE},
              open(d / "manifest.json", "w", encoding="utf-8"), indent=2)
    assert SS.is_replayable(str(d)) is False
    rep = SS.verify_snapshot(str(d))
    assert rep["replayable"] is False
    assert rep["research_context_complete"] is False
    assert any("cannot be claimed" in n or "cannot be replayed" in n
               for n in rep["admissibility_notes"])
    with pytest.raises(SS.SnapshotError):
        SS.load_rows(str(d))


def test_verification_separates_integrity_from_admissibility(tmp_path):
    """A retro snapshot with warnings can be structurally valid and content
    intact while NOT admissible."""
    rec = SS.capture_and_store(_fetched(), str(tmp_path))
    rep = SS.verify_snapshot(rec["snapshot_dir"])
    assert rep["structural_valid"] and rep["content_intact"]
    assert rep["admissible"] is False
    assert any("retrospective" in n for n in rep["admissibility_notes"])


def test_provider_payload_hash_is_not_a_substitute(tmp_path):
    rec = SS.capture_and_store(_fetched(), str(tmp_path))
    env = SS.load_envelope(rec["snapshot_dir"])
    assert env["provider_payload_sha256"] == "a" * 64
    assert "does NOT substitute" in env["provider_payload_note"]
    assert isinstance(env["rows"], list) and len(env["rows"]) == 3


def test_secrets_scan_before_write(tmp_path):
    bad = _fetched()
    bad["provenance"] = _prov()
    bad["provenance"]["api_key"] = "sk-live-DO-NOT-STORE"
    with pytest.raises(SS.SnapshotError):
        SS.capture_and_store(bad, str(tmp_path))
    assert os.listdir(str(tmp_path)) == []


def test_secret_value_pattern_refused(tmp_path):
    """A token-shaped value anywhere in the serialized payload refuses the
    capture, even when the suspicious key name is absent."""
    f = _fetched()
    f["rows"] = [(dt.date(2026, 12, 17), 100.0),
                 (dt.date(2026, 12, 18), 101.5),
                 (dt.date(2026, 12, 19), 102.25)]
    # planted where the envelope actually serializes it: the provenance URL
    f["provenance"] = _prov(url="https://example.invalid/?t=ghp_"
                            "abcDEF0123456789abcDEF0123456789abcd")
    with pytest.raises(SS.SnapshotError):
        SS.capture_and_store(f, str(tmp_path))
    assert os.listdir(str(tmp_path)) == []


def test_scan_is_key_aware_not_prose_blind():
    """Legitimate prose containing the word 'credentials' must not trigger a
    refusal; only a suspicious KEY NAME or a token-shaped value does."""
    clean = '{"note": "no credentials are part of the request"}'
    assert SS.secrets_scan(clean) == []
    # a suspicious key name IS flagged, even with a harmless value
    assert SS.secrets_scan('{"secret_sauce": false}')
    assert SS.secrets_scan('{"api_key": "abc"}')
    assert SS.secrets_scan('token=sk_live_abcdefghijklmnop')


def test_vintage_never_upgraded_by_storage(tmp_path):
    rec = SS.capture_and_store(_fetched(), str(tmp_path))
    env = SS.load_envelope(rec["snapshot_dir"])
    assert env["vintage_classification"] == provenance.VINTAGE_RETROSPECTIVE
    assert "cannot make a current provider pull point-in-time" in \
        env["vintage_note"]


def test_schema_version_is_v3(tmp_path):
    rec = SS.capture_and_store(_fetched(), str(tmp_path))
    env = SS.load_envelope(rec["snapshot_dir"])
    assert env["snapshot_schema"] == "neco-snapshot-3"
    man = SS.manifest_of(rec["snapshot_dir"])
    assert man["manifest_schema"] == "neco-snapshot-store-3"
    assert man["snapshot_schema"] == "neco-snapshot-3"


# =============================================================== 6. transactions

def test_no_partial_directory_on_failure(tmp_path, monkeypatch):
    """A failure between the payload and manifest writes must leave NO final
    snapshot directory behind."""
    real_write = SS._atomic_write
    calls = {"n": 0}

    def flaky(path, text):
        calls["n"] += 1
        if calls["n"] == 2:          # second write (manifest) fails
            raise OSError("injected failure between payload and manifest")
        return real_write(path, text)

    monkeypatch.setattr(SS, "_atomic_write", flaky)
    with pytest.raises(OSError):
        SS.capture_and_store(_fetched(), str(tmp_path))
    leftovers = [p for p in os.listdir(str(tmp_path))
                 if not p.startswith(".")]
    assert leftovers == []            # no published identity
    assert [p for p in os.listdir(str(tmp_path)) if p.startswith(".")] == []


def test_retry_cannot_accept_incomplete_snapshot(tmp_path, monkeypatch):
    """After an interrupted write, a retry must not treat the directory as a
    valid duplicate."""
    rec = SS.capture_and_store(_fetched(), str(tmp_path))
    d = rec["snapshot_dir"]
    os.remove(os.path.join(d, "manifest.json"))   # simulate incomplete
    with pytest.raises(SS.SnapshotIncomplete):
        SS.capture_and_store(_fetched(), str(tmp_path))


def test_existing_complete_snapshot_is_duplicate(tmp_path):
    f = _fetched()
    r1 = SS.capture_and_store(f, str(tmp_path))
    r2 = SS.capture_and_store(_fetched(), str(tmp_path))
    assert r2["status"] == "duplicate"
    assert r2["snapshot_dir"] == r1["snapshot_dir"]


def test_conflict_refuses_overwrite(tmp_path):
    f = _fetched()
    rec = SS.capture_and_store(f, str(tmp_path))
    p = os.path.join(rec["snapshot_dir"], "payload.json")
    env = json.load(open(p, encoding="utf-8"))
    env["n_rows"] = 999
    json.dump(env, open(p, "w", encoding="utf-8"), indent=2, sort_keys=True)
    with pytest.raises((SS.SnapshotConflict, SS.SnapshotIncomplete)):
        SS.capture_and_store(_fetched(), str(tmp_path))


def test_atomic_write_leaves_no_temp_files(tmp_path):
    rec = SS.capture_and_store(_fetched(), str(tmp_path))
    files = sorted(os.listdir(rec["snapshot_dir"]))
    assert files == ["manifest.json", "payload.json"]


# =============================================================== 3/4. yahoo semantics

def test_return_basis_is_dividend_exclusive():
    assert "dividend_exclusive" in CA.RETURN_BASIS
    assert "adjclose" in CA.RETURN_BASIS_NOTE
    assert "dividend_inclusive" not in CA.RETURN_BASIS


def test_close_vs_adjclose_distinction_across_dividend():
    """Synthetic dividend event: adjclose is the dividend-adjusted series,
    close is split-adjusted but dividend-exclusive. The two diverge, and the
    pipeline declares which one it consumes."""
    payload = _yahoo_payload()
    res = payload["chart"]["result"][0]
    close = res["indicators"]["quote"][0]["close"]
    adj = res["indicators"]["adjclose"][0]["adjclose"]
    assert close != adj
    # the declared basis names the field we actually read
    assert CA.PRICE_FIELDS_CONSUMED == {"close"}
    assert CA.DIVIDEND_ADJUSTED_FIELD == "adjclose"
    assert "adjclose" not in CA.PRICE_FIELDS_CONSUMED
    # total return would differ from the declared basis
    total_return = adj[-1] / adj[0] - 1
    price_return = close[-1] / close[0] - 1
    assert total_return != price_return


def test_extract_dividends_from_real_structure():
    rep = CA.extract_events(_yahoo_payload(),
                            exchange_tz="America/New_York")
    divs = [e for e in rep["events"] if e["category"] == "dividends"]
    assert len(divs) == 2
    assert all(e["amount"] is not None for e in divs)
    assert rep["status"] == "extracted"


def test_extract_splits_from_real_structure():
    rep = CA.extract_events(_yahoo_payload(),
                            exchange_tz="America/New_York")
    splits = [e for e in rep["events"] if e["category"] == "splits"]
    assert len(splits) == 1
    assert splits[0]["split_ratio"] == "4:1"
    assert splits[0]["numerator"] == 4.0
    assert splits[0]["denominator"] == 1.0


def test_capital_gains_absent_is_reported_not_denied():
    rep = CA.extract_events(_yahoo_payload(),
                            exchange_tz="America/New_York")
    assert "capitalGains" in rep["categories_absent"]
    # absence of a category is never proof no events occurred
    assert rep["status"] == "extracted"


def test_date_normalization_uses_exchange_timezone():
    rep = CA.extract_events(_yahoo_payload(),
                            exchange_tz="America/New_York")
    for ev in rep["events"]:
        assert ev["resolved"] is True
        assert ev["normalized_date"]
        dt.date.fromisoformat(ev["normalized_date"])   # same type as windows
    split = [e for e in rep["events"]
             if e["category"] == "splits"][0]
    # 1598880600 = 2020-08-31 04:30 UTC -> 2020-08-31 in US/Eastern
    assert split["normalized_date"] == "2020-08-31"


def test_missing_timezone_leaves_event_unresolved():
    rep = CA.extract_events(_yahoo_payload(), exchange_tz=None)
    assert all(e["resolved"] is False for e in rep["events"])
    assert any("timezone" in (e.get("resolution_reason") or "")
               for e in rep["events"])


def test_events_inside_and_outside_window():
    rep = CA.extract_events(_yahoo_payload(),
                            exchange_tz="America/New_York")
    inside = CA.events_in_window(rep, "2020-08-01", "2020-09-30")
    assert inside["classifiable"]
    assert len(inside["inside"]) == 1     # the 2020-08-31 split
    outside = CA.events_in_window(rep, "2026-01-01", "2026-06-30")
    assert outside["classifiable"]
    assert len(outside["inside"]) == 0


def test_no_string_vs_int_comparison():
    """Window bounds are ISO strings and normalized dates are ISO strings;
    an epoch int must never be compared against them."""
    rep = CA.extract_events(_yahoo_payload(),
                            exchange_tz="America/New_York")
    for ev in rep["events"]:
        assert isinstance(ev["normalized_date"], str)
    # a numeric window bound would raise, so we assert types instead
    res = CA.events_in_window(rep, "2020-01-01", "2026-12-31")
    assert res["classifiable"]
    assert len(res["inside"]) == len(rep["events"])


def test_malformed_event_object_is_flagged():
    payload = _yahoo_payload(events={
        "dividends": {"1767225600": "not-a-record"}})
    rep = CA.extract_events(payload, exchange_tz="America/New_York")
    assert rep["status"] == "malformed"
    assert rep["malformed"]
    assert "expected an object" in rep["malformed"][0]["reason"]


def test_absent_vs_empty_events_field():
    absent = CA.extract_events(_yahoo_payload(events=None),
                               exchange_tz="America/New_York")
    assert absent["status"] == "absent"
    assert absent["events_field_present"] is False

    empty = CA.extract_events(_yahoo_payload(events={}),
                              exchange_tz="America/New_York")
    assert empty["status"] == "empty"
    assert empty["events_field_present"] is True
    assert empty["events_field_empty"] is True


def test_events_not_a_dict_is_malformed():
    rep = CA.extract_events(_yahoo_payload(events=["dividends"]),
                            exchange_tz="America/New_York")
    assert rep["status"] == "malformed"


def test_undated_event_makes_window_unclassifiable():
    payload = _yahoo_payload(events={"dividends": {"nope": {"amount": 0.2}}})
    rep = CA.extract_events(payload, exchange_tz="America/New_York")
    res = CA.events_in_window(rep, "2020-01-01", "2026-12-31")
    assert res["classifiable"] is False
    assert res["unresolved_inside"]


def test_outcome_admissibility_fail_closed():
    payload = _yahoo_payload(events={"dividends": {"nope": {"amount": 0.2}}})
    rep = CA.extract_events(payload, exchange_tz="America/New_York")
    res = CA.outcome_admissibility("2020-01-01", "2026-12-31", rep)
    assert res["admissible"] is False
    assert res["status"] == "ambiguous_corporate_action"


def test_outcome_admissibility_events_inside_are_disclosed():
    rep = CA.extract_events(_yahoo_payload(),
                            exchange_tz="America/New_York")
    res = CA.outcome_admissibility("2020-01-01", "2026-12-31", rep)
    assert res["admissible"] is True
    assert len(res["events_inside_window"]) == 3
    assert "DIVIDEND-EXCLUSIVE" in res["note"]


def test_fetch_daily_extracts_events_from_real_shape(monkeypatch):
    """The ingestion path must request event categories and parse the real
    structure end-to-end."""
    captured = {}

    def fake_get(url):
        captured["url"] = url
        payload = _yahoo_payload()
        rows = payload["chart"]["result"][0]
        for i in range(300):
            rows["timestamp"].append(rows["timestamp"][-1] + 86400)
            rows["indicators"]["quote"][0]["close"].append(100.0 + i * 0.1)
        return payload

    monkeypatch.setattr(mkt_data, "_get_json", fake_get)
    out = mkt_data.fetch_daily("TEST", as_of=dt.date(2027, 1, 1))
    assert "events=" in captured["url"]
    rep = out["corporate_actions"]["events_report"]
    assert rep["status"] == "extracted"
    assert out["corporate_actions"]["return_basis"] == CA.RETURN_BASIS
    assert out["exchange_identity"]["provider_exchange_code"] == "NMS"


# =============================================================== 5. identity

def test_exchange_identity_from_provider_metadata():
    ident = mkt_data.extract_exchange_identity(
        {"symbol": "AAPL", "exchangeName": "NMS",
         "fullExchangeName": "NasdaqGS",
         "exchangeTimezoneName": "America/New_York",
         "currency": "USD", "instrumentType": "EQUITY"})
    assert ident["provider_exchange_code"] == "NMS"
    assert ident["provider_exchange_name"] == "NasdaqGS"
    assert ident["exchange_timezone"] == "America/New_York"
    assert ident["identity_complete"] is True
    assert "NYSE" not in json.dumps(ident)   # never hard-coded


def test_nasdaq_metadata_not_labelled_nyse():
    ident = SS.instrument_identity(None, observed_at="2026-12-24T00:00:00+00:00",
                                   fetched_identity=_identity())
    assert ident["provider_exchange_code"] == "NMS"
    assert ident["provider_exchange_name"] == "NasdaqGS"
    blob = json.dumps(ident)
    assert '"NYSE"' not in blob
    # calendar implementation is a SEPARATE field from listing exchange
    assert ident["trading_calendar_implementation"] == \
        "calendar_us.NYSECalendar"
    assert ident["calendar_version"] == SS.CALENDAR_VERSION
    assert "not an assertion about the instrument's listing exchange" in \
        ident["calendar_note"]


def test_missing_exchange_metadata_is_unknown_not_inferred():
    ident = SS.instrument_identity(None,
                                   observed_at="2026-12-24T00:00:00+00:00")
    assert ident["provider_exchange_code"] is None
    assert ident["provider_exchange_name"] is None
    assert ident["identity_complete"] is False
    assert any("UNKNOWN" in n for n in ident["identity_notes"])
    assert ident["stable_identifier"] is None


def test_exchange_identity_absent_fields_explained():
    ident = mkt_data.extract_exchange_identity({"symbol": "X",
                                                "currency": None})
    notes = " ".join(ident["identity_notes"])
    assert "exchangeName" in notes
    assert "exchangeTimezoneName" in notes
    assert "currency" in notes


def test_universe_provenance_and_survivorship():
    ident = SS.instrument_identity(None, observed_at="t",
                                   fetched_identity=_identity())
    assert ident["membership_source"] == "necoin_fixed_symbol_list"
    assert "survivorship is UNRESOLVED" in ident["membership_note"]
    assert ident["status_scope"] == "observed_at_capture_only"


def test_store_dir_under_ignored_out():
    d = SS.default_store_dir()
    assert os.path.basename(d) == "snapshots"
    assert os.path.basename(os.path.dirname(d)) == "out"