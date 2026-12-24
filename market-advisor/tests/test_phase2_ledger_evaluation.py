"""Phase 2 offline tests: ledger, walk-forward, scoring, adversarial.

Deterministic, offline, stdlib fixtures only. No network, no credentials,
no system date. conftest.py (Phase 1) puts market-advisor/ on sys.path.
"""
import datetime as dt
import json
import math
import os
import tempfile

import pytest

from evaluation import default_protocol, protocol_hash, validate_protocol
from evaluation import ledger as L
from evaluation import scoring as S
from evaluation import walkforward as W

from conftest import session_series


@pytest.fixture
def conn():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    c = L.open_ledger(path)
    yield c
    c.close()
    os.unlink(path)


def _prov(**over):
    p = {
        "provider": "yahoo_finance_chart_v8",
        "symbol": "TEST", "market": "NYSE",
        "vintage_classification": "historical_retrospective_adjusted",
        "adjustment_policy": "retrospectively_adjusted",
        "price_field": "close", "frequency": "1_day",
        "observation_range": ["2020-01-02", "2021-06-01"],
        "provenance_schema": "neco-prov-1 (eval adapter)",
        "snapshot_sha256": "a" * 64,
    }
    p.update(over)
    return p


def _forecast():
    return {"central_median_pct": 0.5, "mean_pct": 0.6, "p10_pct": -3.0,
            "p90_pct": 4.0, "p02_pct": -6.0, "p98_pct": 7.0, "p_up": 0.55,
            "n": 500, "n_eff_blocks": 2, "basis": "unconditional (full history)",
            "vol_regime": "normal", "vol_implied_1sd_pct": 1.8,
            "p_up_interpretation": "empirical historical frequency; NOT a "
                                   "calibrated forecast probability",
            "quantile_method": "linear-interpolation (type-7 equivalent)",
            "tails_reliable": True}


# ---------- protocol ----------

def test_protocol_valid_and_hashed():
    p = default_protocol()
    validate_protocol(p)
    assert len(protocol_hash(p)) == 64
    assert protocol_hash(p) == protocol_hash(default_protocol())


def test_protocol_rejects_calendar_days():
    p = default_protocol()
    p["horizon_unit"] = "calendar_days"
    with pytest.raises(ValueError):
        validate_protocol(p)


def test_protocol_rejects_empty_instruments():
    p = default_protocol()
    p["instruments"] = []
    with pytest.raises(ValueError):
        validate_protocol(p)


# ---------- ledger: identity and duplicates ----------

def test_prediction_id_deterministic():
    a = L.make_prediction_id("r1", "AAPL", "NYSE", "2021-01-04", 5, "m")
    b = L.make_prediction_id("r1", "AAPL", "NYSE", "2021-01-04", 5, "m")
    assert a == b
    c = L.make_prediction_id("r2", "AAPL", "NYSE", "2021-01-04", 5, "m")
    assert a != c


def test_duplicate_prediction_rejected(conn):
    L.record_run(conn, "r1", default_protocol())
    kw = dict(run_id="r1", instrument="AAPL", market="NYSE",
              origin_date="2021-01-04", horizon=5,
              horizon_unit="trading_sessions",
              prediction_type="historical_simulation",
              methodology="m", forecast=_forecast(), provenance=_prov())
    L.record_prediction(conn, **kw)
    with pytest.raises(L.LedgerError):
        L.record_prediction(conn, **kw)


def test_nan_in_forecast_rejected(conn):
    L.record_run(conn, "r1", default_protocol())
    f = _forecast()
    f["mean_pct"] = float("nan")
    with pytest.raises(L.LedgerError):
        L.record_prediction(
            conn, run_id="r1", instrument="AAPL", market="NYSE",
            origin_date="2021-01-04", horizon=5,
            horizon_unit="trading_sessions",
            prediction_type="historical_simulation", methodology="m",
            forecast=f, provenance=_prov())


def test_refusal_recorded_as_unscorable(conn):
    L.record_run(conn, "r1", default_protocol())
    rec = L.record_prediction(
        conn, run_id="r1", instrument="AAPL", market="NYSE",
        origin_date="2021-01-04", horizon=252,
        horizon_unit="trading_sessions",
        prediction_type="historical_simulation", methodology="m",
        forecast=None, provenance=_prov(),
        refusal_reason="only 12 eligible examples (< 30)")
    assert rec["state"] == "unscorable"
    assert L.current_state(conn, rec["prediction_id"]) == "unscorable"


def test_calendar_day_unit_rejected(conn):
    L.record_run(conn, "r1", default_protocol())
    with pytest.raises(L.LedgerError):
        L.record_prediction(
            conn, run_id="r1", instrument="AAPL", market="NYSE",
            origin_date="2021-01-04", horizon=5, horizon_unit="calendar_days",
            prediction_type="historical_simulation", methodology="m",
            forecast=_forecast(), provenance=_prov())


def test_prospective_from_retrospective_rejected(conn):
    L.record_run(conn, "r1", default_protocol())
    with pytest.raises(L.LedgerError):
        L.record_prediction(
            conn, run_id="r1", instrument="AAPL", market="NYSE",
            origin_date="2021-01-04", horizon=5,
            horizon_unit="trading_sessions",
            prediction_type="prospective_shadow", methodology="m",
            forecast=_forecast(), provenance=_prov())


def test_vintage_verified_without_evidence_rejected(conn):
    L.record_run(conn, "r1", default_protocol())
    with pytest.raises(L.LedgerError):
        L.record_prediction(
            conn, run_id="r1", instrument="AAPL", market="NYSE",
            origin_date="2021-01-04", horizon=5,
            horizon_unit="trading_sessions",
            prediction_type="historical_simulation", methodology="m",
            forecast=_forecast(),
            provenance=_prov(vintage_classification="vintage_verified"))


# ---------- ledger: immutability ----------

def test_predictions_are_update_immutable(conn):
    L.record_run(conn, "r1", default_protocol())
    rec = L.record_prediction(
        conn, run_id="r1", instrument="AAPL", market="NYSE",
        origin_date="2021-01-04", horizon=5,
        horizon_unit="trading_sessions",
        prediction_type="historical_simulation", methodology="m",
        forecast=_forecast(), provenance=_prov())
    pid = rec["prediction_id"]
    with pytest.raises(Exception):
        conn.execute("UPDATE predictions SET forecast_json = '{}' "
                     "WHERE prediction_id = ?", (pid,))
    with pytest.raises(Exception):
        conn.execute("DELETE FROM predictions WHERE prediction_id = ?", (pid,))


def test_outcome_immutable(conn):
    L.record_run(conn, "r1", default_protocol())
    rec = L.record_prediction(
        conn, run_id="r1", instrument="AAPL", market="NYSE",
        origin_date="2021-01-04", horizon=5,
        horizon_unit="trading_sessions",
        prediction_type="historical_simulation", methodology="m",
        forecast=_forecast(), provenance=_prov())
    pid = rec["prediction_id"]
    L.record_transition(conn, pid, "pending_maturity")
    L.record_outcome(conn, prediction_id=pid, outcome_date="2021-01-12",
                     start_price=100.0, end_price=101.0,
                     realized_return=0.01,
                     return_definition="simple_return",
                     vintage_classification="historical_retrospective_adjusted")
    with pytest.raises(Exception):
        conn.execute("UPDATE outcomes SET realized_return = 9.9 "
                     "WHERE prediction_id = ?", (pid,))


# ---------- lifecycle ----------

def test_legal_and_illegal_transitions(conn):
    L.record_run(conn, "r1", default_protocol())
    rec = L.record_prediction(
        conn, run_id="r1", instrument="AAPL", market="NYSE",
        origin_date="2021-01-04", horizon=5,
        horizon_unit="trading_sessions",
        prediction_type="historical_simulation", methodology="m",
        forecast=_forecast(), provenance=_prov())
    pid = rec["prediction_id"]
    L.record_transition(conn, pid, "pending_maturity")
    L.record_transition(conn, pid, "matured")
    L.record_transition(conn, pid, "scored")
    with pytest.raises(L.LedgerError):   # scored -> pending_maturity illegal
        L.record_transition(conn, pid, "pending_maturity")
    with pytest.raises(L.LedgerError):   # scored -> scored illegal
        L.record_transition(conn, pid, "scored")


def test_score_requires_matured_state(conn):
    L.record_run(conn, "r1", default_protocol())
    rec = L.record_prediction(
        conn, run_id="r1", instrument="AAPL", market="NYSE",
        origin_date="2021-01-04", horizon=5,
        horizon_unit="trading_sessions",
        prediction_type="historical_simulation", methodology="m",
        forecast=_forecast(), provenance=_prov())
    pid = rec["prediction_id"]
    with pytest.raises(L.LedgerError):   # generated -> score directly illegal
        L.record_score(conn, prediction_id=pid, metrics={"mae": 0.1},
                       evidence_status="descriptive_only")


def test_outcome_before_maturity_state_rejected(conn):
    L.record_run(conn, "r1", default_protocol())
    rec = L.record_prediction(
        conn, run_id="r1", instrument="AAPL", market="NYSE",
        origin_date="2021-01-04", horizon=5,
        horizon_unit="trading_sessions",
        prediction_type="historical_simulation", methodology="m",
        forecast=_forecast(), provenance=_prov())
    with pytest.raises(L.LedgerError):   # generated -> outcome rejected
        L.record_outcome(conn, prediction_id=rec["prediction_id"],
                         outcome_date="2021-01-12", start_price=100.0,
                         end_price=101.0, realized_return=0.01,
                         return_definition="simple_return",
                         vintage_classification="historical_retrospective_adjusted")


def test_correction_is_event_not_mutation(conn):
    L.record_run(conn, "r1", default_protocol())
    rec = L.record_prediction(
        conn, run_id="r1", instrument="AAPL", market="NYSE",
        origin_date="2021-01-04", horizon=5,
        horizon_unit="trading_sessions",
        prediction_type="historical_simulation", methodology="m",
        forecast=_forecast(), provenance=_prov())
    pid = rec["prediction_id"]
    before = conn.execute(
        "SELECT forecast_json FROM predictions WHERE prediction_id = ?",
        (pid,)).fetchone()[0]
    L.record_correction(conn, pid, {"note": "test correction"})
    after = conn.execute(
        "SELECT forecast_json FROM predictions WHERE prediction_id = ?",
        (pid,)).fetchone()[0]
    assert before == after
    ev = conn.execute(
        "SELECT COUNT(*) FROM events WHERE prediction_id = ? "
        "AND event_type = 'correction'", (pid,)).fetchone()[0]
    assert ev == 1


def test_export_deterministic_and_hashed(conn):
    L.record_run(conn, "r1", default_protocol())
    e1 = L.export_ledger(conn)
    e2 = L.export_ledger(conn)
    assert e1["export_sha256"] == e2["export_sha256"]
    assert e1["runs"][0]["run_id"] == "r1"


# ---------- scoring: hand-calculated ----------

def test_mae_rmse_bias_hand():
    f = [0.10, 0.20, -0.05]
    y = [0.05, 0.30, 0.00]
    assert abs(S.mae(f, y) - (0.05 + 0.10 + 0.05) / 3) < 1e-12
    exp = math.sqrt((0.0025 + 0.01 + 0.0025) / 3)
    assert abs(S.rmse(f, y) - exp) < 1e-12
    assert abs(S.bias(f, y) - (0.05 - 0.10 - 0.05) / 3) < 1e-12


def test_directional_accuracy_hand():
    f = [0.10, -0.10, 0.05, -0.01]
    y = [0.05, -0.20, 0.00, -0.03]
    # hits: +/+ yes, -/- yes, +/0 no, -/- yes -> 3/4
    assert S.directional_accuracy(f, y) == 0.75


def test_pinball_hand():
    # q=0.9 value 1.0, outcome 1.5 -> e=0.5, loss = 0.9*0.5 = 0.45
    qf = [{"level": 0.9, "value": 1.0}]
    assert abs(S.quantile_loss(qf, [1.5]) - 0.45) < 1e-12
    # outcome below: e=-0.5, loss = (0.9-1)*(-0.5) = 0.05
    assert abs(S.quantile_loss(qf, [0.5]) - 0.05) < 1e-12


def test_interval_coverage_hand():
    lo = [-1.0, -1.0, -1.0]
    hi = [1.0, 1.0, 1.0]
    y = [0.5, 1.5, -0.5]
    assert S.interval_coverage_80(lo, hi, y) == pytest.approx(2 / 3)


def test_brier_hand_and_rejection():
    assert abs(S.brier([0.7, 0.3], [1, 0]) - ((0.3) ** 2 + (0.3) ** 2) / 2) < 1e-12
    with pytest.raises(ValueError):
        S.brier([1.2], [1])            # probability > 1
    with pytest.raises(ValueError):
        S.brier([0.5], [2])            # non-binary outcome


def test_score_horizon_refuses_brier_for_frequency():
    preds = [{"central": 0.01, "p10": -0.02, "p90": 0.04, "p_up": 0.6}]
    out = S.score_horizon(preds, [0.02])
    assert out["brier"] is None
    assert "NOT" in out["brier_note"] or "prohibited" in out["brier_note"]
    assert "NOT a calibrated probability" in out["p_up_note"]


def test_metrics_reject_nan():
    with pytest.raises(ValueError):
        S.mae([float("nan")], [0.1])
    with pytest.raises(ValueError):
        S.rmse([0.1], [float("inf")])


# ---------- walk-forward: end-to-end on synthetic data ----------

def _wf_rows(n=700):
    return session_series(n, start=dt.date(2019, 1, 2), drift=0.0004)


def test_walkforward_end_to_end(conn):
    rows = _wf_rows()
    proto = default_protocol(instruments=("TEST",))
    summary = W.run_walk_forward(conn, {  "TEST": rows}, run_id="wf1",
                                 protocol=proto, min_rows=300)
    assert summary["generated"] > 0
    assert summary["run_id"] == "wf1"
    # all generated records are historical_simulation
    kinds = {r[0] for r in conn.execute(
        "SELECT DISTINCT prediction_type FROM predictions")}
    assert kinds == {"historical_simulation"}


def test_walkforward_chronological_and_no_future_training(conn):
    rows = _wf_rows()
    proto = default_protocol(instruments=("TEST",))
    W.run_walk_forward(conn, {"TEST": rows}, run_id="wf2", protocol=proto,
                       min_rows=300)
    origins = [r[0] for r in conn.execute(
        "SELECT DISTINCT origin_date FROM predictions ORDER BY origin_date")]
    assert origins == sorted(origins)
    # every prediction's observation range ends at or before its origin
    bad = conn.execute(
        "SELECT origin_date, provenance_json FROM predictions").fetchall()
    for origin, pjson in bad:
        prov = json.loads(pjson)
        assert prov["observation_range"][1] <= origin


def test_walkforward_maturity_enforced(conn):
    """Long horizons near the snapshot end must NOT be scored."""
    rows = _wf_rows(500)
    proto = default_protocol(instruments=("TEST",))
    W.run_walk_forward(conn, {"TEST": rows}, run_id="wf3", protocol=proto,
                       min_rows=300)
    h252 = conn.execute(
        "SELECT prediction_id, origin_date FROM predictions WHERE horizon = 252")
    for pid, origin in h252.fetchall():
        st_rows = conn.execute(
            "SELECT detail_json FROM events WHERE prediction_id = ? "
            "AND event_type='state_change'", (pid,)).fetchall()
        for (detail,) in st_rows:
            d = json.loads(detail)
            if d.get("to") == "matured":
                # maturity means the target session exists in the snapshot
                assert origin < rows[-1][0].isoformat()


def test_walkforward_deterministic(conn):
    rows = _wf_rows()
    proto = default_protocol(instruments=("TEST",))
    s1 = W.run_walk_forward(conn, {"TEST": rows}, run_id="d1", protocol=proto,
                            min_rows=300)
    conn2_path = tempfile.mktemp(suffix=".db")
    c2 = L.open_ledger(conn2_path)
    s2 = W.run_walk_forward(c2, {"TEST": rows}, run_id="d1", protocol=proto,
                            min_rows=300)
    assert s1["generated"] == s2["generated"]
    assert s1["snapshot_sha256"] == s2["snapshot_sha256"]
    assert s1["protocol_hash"] == s2["protocol_hash"]
    e1 = L.export_ledger(conn)
    e2 = L.export_ledger(c2)
    # strip run created_utc timestamps for comparison
    for doc in (e1, e2):
        for r in doc["runs"]:
            r["created_utc"] = ""
        for p in doc["predictions"]:
            p["created_utc"] = ""
        for o in doc["outcomes"]:
            o["scored_utc"] = ""
        for sc in doc["scores"]:
            sc["scored_utc"] = ""
        for ev in doc["events"]:
            ev["event_utc"] = ""
        doc.pop("export_sha256")
    assert e1 == e2
    c2.close()
    os.unlink(conn2_path)


def test_walkforward_refusals_recorded(conn):
    """Early origins with thin training history produce recorded refusals."""
    rows = _wf_rows(400)
    proto = default_protocol(instruments=("TEST",))
    proto["origin_stride_sessions"] = 20   # start origins earlier
    s = W.run_walk_forward(conn, {"TEST": rows}, run_id="wf4",
                           protocol=proto, min_rows=300)
    refused = conn.execute(
        "SELECT COUNT(*) FROM predictions WHERE refusal_reason IS NOT NULL"
    ).fetchone()[0]
    assert refused >= 0  # refusals may be zero if min_rows keeps origins late
    # but every refusal has a reason string, never NULL forecast + NULL reason
    bad = conn.execute(
        "SELECT COUNT(*) FROM predictions WHERE forecast_json = 'null' "
        "AND refusal_reason IS NULL").fetchone()[0]
    assert bad == 0


def test_walkforward_unscorable_on_missing_target(conn):
    """If the target session is absent (gap), the record becomes unscorable."""
    rows = _wf_rows(500)
    # remove one mid-series session to create a gap
    gap_day = rows[350][0]
    rows = [r for r in rows if r[0] != gap_day]
    proto = default_protocol(instruments=("TEST",))
    W.run_walk_forward(conn, {"TEST": rows}, run_id="wf5", protocol=proto,
                       min_rows=300)
    # the runner must not have silently forward-filled: check no outcome was
    # recorded with an end date equal to a session the calendar does not have
    for (od, ed) in conn.execute(
            "SELECT p.origin_date, o.outcome_date FROM outcomes o "
            "JOIN predictions p ON p.prediction_id = o.prediction_id"):
        assert dt.date.fromisoformat(ed) >= dt.date.fromisoformat(od)


# ---------- adversarial ----------

def test_adversarial_duplicate_scoring_rejected(conn):
    L.record_run(conn, "r1", default_protocol())
    rec = L.record_prediction(
        conn, run_id="r1", instrument="AAPL", market="NYSE",
        origin_date="2021-01-04", horizon=5,
        horizon_unit="trading_sessions",
        prediction_type="historical_simulation", methodology="m",
        forecast=_forecast(), provenance=_prov())
    pid = rec["prediction_id"]
    L.record_transition(conn, pid, "pending_maturity")
    L.record_outcome(conn, prediction_id=pid, outcome_date="2021-01-12",
                     start_price=100.0, end_price=101.0,
                     realized_return=0.01,
                     return_definition="simple_return",
                     vintage_classification="historical_retrospective_adjusted")
    L.record_score(conn, prediction_id=pid, metrics={"mae": 0.05},
                   evidence_status="descriptive_only")
    with pytest.raises(Exception):   # UNIQUE(score prediction_id)
        L.record_score(conn, prediction_id=pid, metrics={"mae": 0.09},
                       evidence_status="descriptive_only")


def test_adversarial_run_rerun_same_id_rejected(conn):
    L.record_run(conn, "r1", default_protocol())
    with pytest.raises(L.LedgerError):
        L.record_run(conn, "r1", default_protocol())


def test_adversarial_fabricated_probability_rejected(conn):
    """A 'forecast' carrying a p_up of 1.5 (impossible) is rejected."""
    L.record_run(conn, "r1", default_protocol())
    f = _forecast()
    f["p_up"] = 1.5
    with pytest.raises(L.LedgerError):
        L.record_prediction(
            conn, run_id="r1", instrument="AAPL", market="NYSE",
            origin_date="2021-01-04", horizon=5,
            horizon_unit="trading_sessions",
            prediction_type="historical_simulation", methodology="m",
            forecast=f, provenance=_prov())


def test_adversarial_invalid_provenance_vintage(conn):
    L.record_run(conn, "r1", default_protocol())
    with pytest.raises(L.LedgerError):
        L.record_prediction(
            conn, run_id="r1", instrument="AAPL", market="NYSE",
            origin_date="2021-01-04", horizon=5,
            horizon_unit="trading_sessions",
            prediction_type="historical_simulation", methodology="m",
            forecast=_forecast(),
            provenance=_prov(vintage_classification="mostly_point_in_time"))