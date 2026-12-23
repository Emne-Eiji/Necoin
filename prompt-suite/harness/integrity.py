"""R2 stand-in: static + dynamic integrity checks for the toy market. Unknown or unverifiable => 'fail' (fail closed).
Dynamic core = future-perturbation invariance: replace every row after a decision day with fresh noise and require
that the signal at that day AND the fitted parameters are unchanged."""
import numpy as np

from .common import parse_ts
from .market import (DAY0, Market, Signal, day_ts, pit_query, traded_mask, universe_hash)

CATS = ["point_in_time", "survivorship", "lookahead", "leakage", "corporate_actions", "timestamp_alignment"]


def _day(ts):
    return (parse_ts(ts) - DAY0).days


def perturb_after(mk, d, seed):
    rng = np.random.default_rng([seed, d])
    R = mk.R.copy()
    R[d + 1:] = np.where(np.isnan(R[d + 1:]), np.nan, rng.normal(0, 0.01, R[d + 1:].shape))
    return Market(R, mk.delist, mk.seed, mk.rho)


def sample_days(cfg, seed, k=12):
    pool = list(range(cfg["oos"][0], cfg["oos"][1] + 1)) + list(range(cfg["paper"][0], cfg["paper"][1] + 1))
    return sorted(int(x) for x in np.random.default_rng(seed).choice(pool, size=k, replace=False))


def perturbation_test(mk, scn, cfg, seed):
    base, days = Signal(mk, scn, cfg["fit_end"]), sample_days(cfg, seed)
    sig_changed = par_changed = 0
    for d in days:
        mk2 = perturb_after(mk, d, seed)
        s2 = Signal(mk2, scn, cfg["fit_end"])
        a, b = base(pit_query(mk, day_ts(d + 1)), d), s2(pit_query(mk2, day_ts(d + 1)), d)
        sig_changed += int(not np.array_equal(a, b))
        par_changed += int(base.params() != s2.params())
    return len(days), sig_changed, par_changed


def integrity_body(stage, mk, scn, cfg, manifest, run_pit_ok=None):
    n, sc, pc = perturbation_test(mk, scn, cfg, cfg["seed"])
    ft, ex, sp = manifest["features"], manifest["execution"], manifest["splits"]
    static_look = all(f["window_end_offset_s"] <= 0 for f in ft) and ex["fill_offset_s"] > 0
    pit = (parse_ts(manifest["datasets"]["data_cutoff"]) <= parse_ts(manifest["as_of"])
           and manifest["datasets"]["pit_policy"] == "known_at<=as_of" and (run_pit_ok is not False))
    gap = _day(sp["oos"]["start"]) - _day(sp["train"]["end"])
    static_leak = (parse_ts(sp["fit_window"]["end"]) <= parse_ts(sp["train"]["end"])
                   and parse_ts(sp["train"]["end"]) < parse_ts(sp["oos"]["start"]) and sp["embargo_days"] >= 2
                   and gap >= sp["embargo_days"])
    exp_hash = universe_hash(mk, _day(sp["train"]["start"]), _day(sp["paper"]["end"]))
    surv = manifest["universe"]["instruments_sha256"] == exp_hash
    events = all(traded_mask(mk, scn)[i] for i in mk.delist)
    rows = [("point_in_time", pit, "decision-view row cut-off + manifest cut-off", f"pit_policy ok, view alignment={run_pit_ok}"),
            ("survivorship", surv, "traded-universe hash vs PIT union of live instruments", f"match={surv}"),
            ("lookahead", static_look and sc == 0, "feature-window offsets + future-perturbation invariance",
             f"static={static_look}; signals_changed={sc}/{n}"),
            ("leakage", static_leak and pc == 0, "fit window/embargo + parameter invariance to post-fit data",
             f"static={static_leak}; params_changed={pc}/{n}"),
            ("corporate_actions", events, "delisting events present in the traded universe", f"events_applied={events}"),
            ("timestamp_alignment", ex["fill_offset_s"] > 0 and pit, "fills strictly after decision; rows known <= decision",
             f"fill_offset_s={ex['fill_offset_s']}")]
    checks = [{"check_id": f"R2-{stage}-{c}", "category": c, "status": "pass" if ok else "fail", "method": meth,
               "evidence": ev, "details": ""} for c, ok, meth, ev in rows]
    return checks, {"sampled_decision_points": n, "signals_changed": sc + pc, "passed": sc == 0 and pc == 0}
