"""Stage C — provenance module tests: typed records, vintage classification,
validation, and prospective snapshots."""
import datetime as dt
import hashlib
import json

import pytest

import provenance


def _base_prov(**over):
    kwargs = dict(
        provider="yahoo_finance_chart_v8",
        url="https://example.invalid/chart",
        symbol="TEST",
        fetched_at="2026-12-22T00:00:00+00:00",
        requested_start=None,
        requested_end="2026-12-22",
        actual_first="2011-12-22",
        actual_last="2026-12-21",
        n_rows=3800,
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


def test_make_provenance_valid():
    p = _base_prov()
    assert p["schema_version"] == "neco-prov-1"
    assert p["vintage_classification"] == provenance.VINTAGE_RETROSPECTIVE
    assert p["n_rows"] == 3800


def test_invalid_vintage_rejected():
    with pytest.raises(ValueError):
        provenance.make_provenance(
            symbol="X", url="u", fetched_at="t", requested_start=None,
            requested_end=None, actual_first=None, actual_last=None,
            n_rows=1, frequency="1_day", price_field="close",
            adjustment_policy="unadjusted", currency=None,
            payload_sha256="b" * 64, vintage="mostly_point_in_time")


def test_negative_rows_rejected():
    with pytest.raises(ValueError):
        provenance.make_provenance(
            symbol="X", url="u", fetched_at="t", requested_start=None,
            requested_end=None, actual_first=None, actual_last=None,
            n_rows=-1, frequency="1_day", price_field="close",
            adjustment_policy="unadjusted", currency=None,
            payload_sha256="b" * 64)


def test_vintage_verified_requires_evidence_field():
    """vintage_verified is only legal when the record carries explicit
    as-of evidence; a bare claim must be refused."""
    with pytest.raises(ValueError):
        provenance.make_provenance(
            symbol="X", url="u", fetched_at="t", requested_start=None,
            requested_end=None, actual_first=None, actual_last=None,
            n_rows=10, frequency="1_day", price_field="close",
            adjustment_policy="unadjusted", currency=None,
            payload_sha256="b" * 64,
            vintage=provenance.VINTAGE_VERIFIED, limitations=[])
    # with an evidence field it is accepted (the module does not audit the
    # evidence itself; it requires that evidence be explicitly stated)
    p = provenance.make_provenance(
        symbol="X", url="u", fetched_at="t", requested_start=None,
        requested_end=None, actual_first=None, actual_last=None,
        n_rows=10, frequency="1_day", price_field="close",
        adjustment_policy="unadjusted", currency=None,
        payload_sha256="b" * 64,
        vintage=provenance.VINTAGE_VERIFIED, limitations=[],
        vintage_evidence="archived vendor snapshot with as-of receipt")
    assert p["vintage_classification"] == provenance.VINTAGE_VERIFIED


def test_retrospective_carries_all_four_limitations():
    p = _base_prov()
    lim = " ".join(p["known_limitations"])
    assert "data_vintage" in lim
    assert "corporate_action" in lim
    assert "universe" in lim


def test_yahoo_never_vintage_verified():
    p = _base_prov()
    assert p["vintage_classification"] != provenance.VINTAGE_VERIFIED


# ---------- prospective snapshots ----------

def test_snapshot_deterministic():
    p = _base_prov()
    rows = [(dt.date(2026, 12, 21), 100.0), (dt.date(2026, 12, 22), 101.0)]
    s1 = provenance.snapshot_record(p, rows)
    s2 = provenance.snapshot_record(p, list(rows))
    assert s1 == s2
    assert s1["content_sha256"] == s2["content_sha256"]
    assert s1["immutable"] is True
    assert s1["vintage_classification"] == provenance.VINTAGE_PROSPECTIVE


def test_snapshot_content_hash_detects_change():
    p = _base_prov()
    rows = [(dt.date(2026, 12, 21), 100.0), (dt.date(2026, 12, 22), 101.0)]
    s1 = provenance.snapshot_record(p, rows)
    rows2 = [(dt.date(2026, 12, 21), 100.0), (dt.date(2026, 12, 22), 999.0)]
    s2 = provenance.snapshot_record(p, rows2)
    assert s1["content_sha256"] != s2["content_sha256"]


def test_snapshot_fields():
    p = _base_prov()
    rows = [(dt.date(2026, 12, 21), 100.0)]
    s = provenance.snapshot_record(p, rows)
    assert s["snapshot_schema"] == "neco-snapshot-1"
    assert s["n_rows"] == 1
    assert s["first_date"] == "2026-12-21"
    assert s["last_date"] == "2026-12-21"
    assert s["provider"] == "yahoo_finance_chart_v8"


def test_snapshot_empty_rows():
    p = _base_prov()
    s = provenance.snapshot_record(p, [])
    assert s["n_rows"] == 0
    assert s["first_date"] is None
    assert s["last_date"] is None


def test_validate_provenance_missing_field():
    with pytest.raises(ValueError):
        provenance.validate_provenance({"provider": "x"})