"""Lookahead / leakage / survivorship tests: future data must not be visible at decision time, and every leak scenario
must be stopped (sandbox) and, if the sandbox is bypassed, rejected at GATE-4."""
import copy

import numpy as np
import pytest

from conftest import get_run
from harness.common import iso
from harness.integrity import integrity_body, perturb_after, perturbation_test
from harness.market import (DAY0, SCENARIOS, Signal, day_ts, make_market, pit_query, run_experiment)
from harness.pipeline import MARKET_SEED


def _manifest(run):
    return copy.deepcopy(next(i["art"] for i in run.store.items.values() if i["art"]["artifact_type"] == "experiment_manifest"))


# ------------------------------------------------------------------ the decision-time view
def test_pit_view_physically_contains_no_future_rows():
    mk = make_market(7, 0.25)
    for d in (50, 500, 1300, 2000):
        v = pit_query(mk, day_ts(d + 1))
        assert v.d == d and v.R.shape[0] == d + 1
        assert np.array_equal(v.R, mk.R[: d + 1], equal_nan=True)


def test_a_row_becomes_known_only_after_its_day_closes():
    mk = make_market(7, 0.25)
    from datetime import timedelta
    just_before = iso(DAY0 + timedelta(days=501) - timedelta(seconds=1))
    assert pit_query(mk, just_before).d == 499 and pit_query(mk, day_ts(501)).d == 500


def test_view_is_a_copy_so_a_signal_cannot_write_back_to_the_market():
    mk = make_market(7, 0.25)
    before = mk.R.copy()
    pit_query(mk, day_ts(901)).R[:] = 0.0
    assert np.array_equal(before, mk.R, equal_nan=True)


# ------------------------------------------------------------------ perturbation invariance
@pytest.mark.parametrize("domain", ["traditional", "crypto"])
def test_honest_signal_is_invariant_to_all_future_data(domain):
    run = get_run(domain)
    n, sig, par = perturbation_test(run.mk, SCENARIOS["clean"], run.cfg, run.cfg["seed"])
    assert n >= 10 and sig == 0 and par == 0


@pytest.mark.parametrize("scn,expected", [("declared_lookahead", "signals"), ("stealth_lookahead", "signals"),
                                          ("oos_fit_leak", "params")])
def test_leaky_code_is_not_invariant(scn, expected):
    run = get_run("traditional", scn)
    n, sig, par = perturbation_test(run.mk, SCENARIOS[scn], run.cfg, run.cfg["seed"])
    assert (sig == n) if expected == "signals" else (par == n and sig == 0)


def test_perturbation_replaces_only_future_rows():
    mk = make_market(7, 0.25)
    mk2 = perturb_after(mk, 1500, 1)
    assert np.array_equal(mk.R[:1501], mk2.R[:1501], equal_nan=True) and not np.allclose(mk.R[1501:1600], mk2.R[1501:1600])
    assert np.array_equal(np.isnan(mk.R), np.isnan(mk2.R))


# ------------------------------------------------------------------ static integrity checks on the manifest
def _cats(run, man):
    checks, pert = integrity_body("pre_run", run.mk, run.scn, run.cfg, man)
    return {c["category"] for c in checks if c["status"] == "fail"}


def _static_cases():
    def late_cutoff(m): m["datasets"]["data_cutoff"] = "2031-01-01T00:00:00Z"
    def peek_window(m): m["features"][0]["window_end_offset_s"] = 3600
    def instant_fill(m): m["execution"]["fill_offset_s"] = 0
    def fit_past_train(m): m["splits"]["fit_window"]["end"] = m["splits"]["oos"]["end"]
    def no_gap(m): m["splits"]["oos"]["start"] = m["splits"]["train"]["end"]; m["splits"]["embargo_days"] = 10
    def tiny_embargo(m): m["splits"]["embargo_days"] = 1
    def wrong_universe(m): m["universe"]["instruments_sha256"] = "1" * 64
    return [("point_in_time", late_cutoff), ("lookahead", peek_window), ("lookahead", instant_fill),
            ("leakage", fit_past_train), ("leakage", no_gap), ("leakage", tiny_embargo), ("survivorship", wrong_universe)]


@pytest.mark.parametrize("category,mutate", _static_cases(), ids=lambda x: getattr(x, "__name__", x))
def test_static_manifest_violations_fail_the_matching_category(category, mutate):
    run = get_run("traditional")
    man = _manifest(run)
    assert not _cats(run, man)
    mutate(man)
    assert category in _cats(run, man)


# ------------------------------------------------------------------ the four leak scenarios, both domains
LEAKS = {"declared_lookahead": {"lookahead"}, "stealth_lookahead": {"lookahead"}, "oos_fit_leak": {"leakage"},
         "survivor_only": {"survivorship", "corporate_actions"}}


@pytest.mark.parametrize("scn", LEAKS)
def test_leaks_are_stopped_by_the_sandbox_before_any_run(domain, scn):
    run = get_run(domain, scn)
    assert run.sandbox_refused and run.halted_at == "S4-sandbox" and not run.completed
    assert not any(i["art"]["artifact_type"] == "experiment_result" for i in run.store.items.values())
    rep = next(i["art"] for i in run.store.items.values() if i["art"]["artifact_type"] == "integrity_report")
    assert {c["category"] for c in rep["checks"] if c["status"] == "fail"} == LEAKS[scn]


@pytest.mark.parametrize("scn", LEAKS)
def test_leaks_are_rejected_at_gate_4_even_if_the_sandbox_is_bypassed(domain, scn):
    run = get_run(domain, scn, force_run=True)
    d4 = run.decision("GATE-4")
    assert d4 and d4["decision"] == "fail" and not run.completed
    failed = {e["check_id"] for e in d4["evaluated"] if e["status"] != "pass"}
    assert {"CHK-R2-05", "CHK-R2-06"} <= failed
    assert not any(d["gate_id"] == "GATE-5" for d in run.decisions)               # S5 was never reached


def test_stealth_leak_hides_behind_an_honest_manifest_but_not_behind_the_dynamic_test():
    run = get_run("traditional", "stealth_lookahead")
    man = _manifest(run)
    assert all(f["window_end_offset_s"] <= 0 for f in man["features"]) and man["execution"]["fill_offset_s"] > 0
    assert "lookahead" in _cats(run, man)


def test_oos_fit_leak_looks_normal_on_performance():
    leak, clean = get_run("traditional", "oos_fit_leak"), get_run("traditional", "clean")
    def sharpe(r):
        return run_experiment(r.mk, r.scn, r.cfg, r.thr)["results"][1]["metrics"]["net_sharpe"]
    assert abs(sharpe(leak) - sharpe(clean)) < 1.0 and sharpe(leak) > 1.0          # only the dynamic test can see it


def test_lookahead_inflates_performance_implausibly_and_c2_warns():
    run = get_run("traditional", "stealth_lookahead", force_run=True)
    sharpe = next(r["metrics"]["net_sharpe"] for i in run.store.items.values() if i["art"]["artifact_type"] == "experiment_result"
                  for r in i["art"]["results"] if r["split_name"] == "oos")
    risk = next(i["art"] for i in run.store.items.values() if i["art"]["artifact_type"] == "risk_report")
    assert sharpe > 10 and any(f["flag_id"] == "F-PLAUS" for f in risk["flags"])


# ------------------------------------------------------------------ controls: the harness does not manufacture alpha
def test_no_effect_control_has_no_edge_and_is_rejected(domain):
    run = get_run(domain, "noise")
    oos = run_experiment(run.mk, run.scn, run.cfg, run.thr)["results"][1]["metrics"]
    assert oos["net_sharpe"] < 1.0
    assert run.halted_at == "GATE-4" and not run.completed


def test_planted_effect_is_found_in_both_regimes(domain):
    out = run_experiment(*(lambda r: (r.mk, r.scn, r.cfg, r.thr))(get_run(domain)))
    by = {r["split_name"]: r["metrics"] for r in out["results"]}
    assert by["oos"]["net_sharpe"] > 1.0 and by["oos"]["placebo_p_value"] <= 0.05
    assert by["regime:high_vol"]["net_return_bps_per_day"] > 0 and by["regime:low_vol"]["net_return_bps_per_day"] > 0
