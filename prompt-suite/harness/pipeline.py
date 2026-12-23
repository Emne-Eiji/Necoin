"""Dry-run pipeline. Deterministic stub agents drive the REAL store, schemas and gate engine through all five stages
for one domain. This tests contracts, gates, isolation and leak detection -- NOT LLM behaviour."""
import copy
from datetime import timedelta

import numpy as np

from . import stubs
from .common import art_hash, iso, parse_ts, sha256_text, sign_human
from .gates import decide, load_manifest
from .integrity import integrity_body
from .market import (SCENARIOS, code_sha, day_ts, make_cfg, make_market, metrics, pnl, placebo_p, regime_threshold,
                     replay_fn, run_experiment, traded_hash)
from .store import ArtifactStore, Principal

MARKET_SEED = {"traditional": 7, "crypto": 13}
ENV_SHA = sha256_text("python3.12|numpy|pipeline-v1")


class SandboxRefused(Exception):
    pass


class Halt(Exception):
    def __init__(self, where):
        super().__init__(where)
        self.where = where


class Clock:
    def __init__(self, start="2026-01-02T00:00:00Z"):
        self.t = parse_ts(start)

    def tick(self, s=60):
        self.t += timedelta(seconds=s)
        return iso(self.t)

    def now(self):
        return iso(self.t)


class Pipeline:
    def __init__(self, domain, scenario="clean", hooks=None, force_run=False, human_approves=True, store=None,
                 extra_trials=0, zero_costs=False):
        self.domain, self.scn, self.hooks = domain, SCENARIOS[scenario], hooks or {}
        self.force_run, self.human_approves = force_run, human_approves
        self.store, self.clock, self.run_id = store or ArtifactStore(), Clock(), f"run-{domain[:3]}-{scenario}"
        self.cfg = make_cfg(domain)
        if zero_costs:
            self.cfg["cost"] = {"fee_bps": 0.0, "slippage_bps": 0.0, "financing_bps": 0.0}
        self.extra_trials, self.sandbox_log = extra_trials, []
        self.mk = make_market(MARKET_SEED[domain], self.scn.rho)
        self.thr = regime_threshold(self.mk, self.cfg["fit_end"])
        self.replay = replay_fn(self.mk, {code_sha(s): s for s in SCENARIOS.values()}, self.cfg, self.thr)
        self.ids, self.ledger, self.kb_text, self.gate_inputs, self.decisions = {}, [], {}, {}, []
        self.halted_at, self.sandbox_refused, self.n = None, False, 0
        self.store.now = self.clock.now()

    # ---- plumbing -------------------------------------------------------------------------------
    def P(self, role):
        return Principal(role, self.domain)

    def nid(self, prefix):
        self.n += 1
        return f"{prefix}-{self.domain[:3]}-{self.n}"

    def ref(self, aid):
        return {"artifact_id": aid, "sha256": self.store.items[aid]["sha"]}

    def rd(self, role, aid):
        return self.store.read(self.P(role), aid)[0]

    def art(self, role, atype, key, body, inputs=()):
        t, aid = self.clock.tick(), self.nid(atype[:3].upper())
        a = {"artifact_id": aid, "artifact_type": atype, "domain": self.domain, "run_id": self.run_id,
             "produced_by": role, "created_at": t, "as_of": t, "inputs": [self.ref(i) for i in inputs], **body}
        a = self.hooks.get(atype, lambda x: x)(copy.deepcopy(a))
        self.store.write(self.P(role), a)
        self.ids[key] = aid
        return aid

    def led(self, action, stage="", gate_id="", decision="none", dref=None, note=""):
        self.ledger.append({"seq": len(self.ledger) + 1, "at": self.clock.tick(), "action": action, "stage": stage,
                            "gate_id": gate_id, "decision": decision, "decision_ref": dref, "note": note})

    def integrity_replay(self, manifest, stage):
        """R3's independent re-execution of R2's tests (sandbox_run stand-in): returns {category: status}."""
        pit_ok = run_experiment(self.mk, self.scn, self.cfg, self.thr)["pit_ok"] if stage == "post_run" else None
        checks, _ = integrity_body(stage, self.mk, self.scn, self.cfg, manifest, run_pit_ok=pit_ok)
        return {c["category"]: c["status"] for c in checks}

    def ctx(self):
        self.store.now = self.clock.now()
        return {"domain": self.domain, "now": self.clock.now(), "hashes": self.store.hashes(),
                "chain": copy.deepcopy(self.store.chain), "chain_anchor": self.store.head() if self.store.chain else None,
                "kb_text": self.kb_text, "replay": self.replay,
                "sandbox_trials": sum(1 for x in self.sandbox_log if x["kind"] == "trial"),
                "integrity_replay": self.integrity_replay}

    def gate(self, gid, new, context=(), signer=None, fatal=True):
        owner = load_manifest()["gates"][gid]["owner"]
        signer = signer or ("R3" if owner == "HUMAN" else owner)
        ids = list(new) + list(context)
        if signer == "R3":
            self.store.submit(self.P("R0"), gid, ids)
        self.led("gate_submit", gate_id=gid)
        bundle = [self.store.read(self.P(signer), i)[0] for i in ids]
        ctx = self.ctx()
        d = decide(gid, bundle, ctx, signer, self.store.head(), len(self.store.chain) + 1, self.clock.tick(), self.run_id)
        self.store.append_decision(self.P(signer), d)
        self.decisions.append(d)
        self.gate_inputs[gid] = (bundle, ctx)
        self.led("gate_result", gate_id=gid, decision=d["decision"], dref={"artifact_id": d["artifact_id"], "sha256": art_hash(d)})
        if fatal and d["decision"] != "pass":
            self.led("halt", gate_id=gid, note=f"{gid} failed: " + ",".join(e["check_id"] for e in d["evaluated"] if e["status"] != "pass"))
            raise Halt(gid)
        return d

    # ---- run ------------------------------------------------------------------------------------
    def run(self):
        try:
            self._stages()
        except Halt as h:
            self.halted_at = h.where
        except SandboxRefused as e:
            self.sandbox_refused, self.halted_at = True, "S4-sandbox"
            self.led("halt", stage="S4", note=str(e))
        self._close()
        return self

    def _stages(self):
        H, d = self.P("HUMAN"), self.domain
        t = self.clock.tick()
        brief = {"artifact_id": f"RB-{d[:3]}-0", "artifact_type": "research_brief", "domain": d, "run_id": self.run_id,
                 "produced_by": "HUMAN", "created_at": t, "as_of": t, "inputs": [],
                 "objective": "Test whether short-horizon momentum earns a net positive return",
                 "universe": "toy universe of ten instruments", "date_range": {"start": "2016-01-01", "end": "2022-07-31"},
                 "constraints": ["no leverage", "long/short sign strategy only"], "max_trials": 1,
                 "requested_by": "human:research_lead"}
        brief = self.hooks.get("research_brief", lambda x: x)(brief)
        self.store.write(H, brief)
        self.ids["brief"] = brief["artifact_id"]
        self.gate("GATE-0", [self.ids["brief"]])
        self.led("dispatch", stage="S1")
        self._s1()
        self.gate("GATE-1", [self.ids["materials"], self.ids["kb_mat"]])
        self.led("dispatch", stage="S2")
        self._s2()
        self.gate("GATE-2", [self.ids["study"], self.ids["kb_study"], self.ids["prov_study"]], [self.ids["materials"]])
        self.led("dispatch", stage="S3")
        self._s3()
        self.gate("GATE-3", [self.ids[k] for k in ("knowledge", "model", "hyp", "fals_pre", "prov_kmh")], [self.ids["study"]])
        self.led("dispatch", stage="C3")
        self._c3()
        self.led("dispatch", stage="S4")
        self._s4()
        self.gate("GATE-4", [self.ids[k] for k in ("manifest", "result", "integ_pre", "integ_post", "fals_post", "risk",
                                                      "regime", "prov_res")], [self.ids["hyp"]])
        self.led("dispatch", stage="S5")
        self._s5()

    def _s1(self):
        self.rd("S1", self.ids["brief"])
        keep, quarantined = {}, []
        for mid, (kind, text) in stubs.DOCS.items():
            if stubs.INJECTION.search(text):
                quarantined.append({"uri": f"toy://{self.domain}/{mid}", "content_sha256": sha256_text(text),
                                    "reason": "instruction-like content in source; quarantined, never ingested"})
            else:
                keep[mid] = (kind, text)
        self.kb_text = {m: t for m, (k, t) in keep.items()}
        self.art("S1", "material_manifest", "materials", stubs.materials_body(self.domain, keep, quarantined, self.clock.now()),
                 [self.ids["brief"]])
        self.led("dispatch", stage="R1")
        self.art("R1", "kb_receipt", "kb_mat", stubs.kb_body("materials", self.domain, list(keep), 12, 0,
                                                            [sha256_text(t) for _, t in keep.values()]), [self.ids["materials"]])

    def _s2(self):
        self.rd("S2", self.ids["materials"]), self.rd("S2", self.ids["kb_mat"])
        self.art("S2", "study_record", "study", stubs.study_body(self.kb_text), [self.ids["materials"]])
        study = self.rd("R1", self.ids["study"])
        self.led("dispatch", stage="R1")
        self.art("R1", "kb_receipt", "kb_study", stubs.kb_body("study", self.domain, [c["source_id"] for c in study["claims"]],
                                                              12, len(study["claims"]), [c["quote_sha256"] for c in study["claims"]]),
                 [self.ids["study"]])
        self.led("dispatch", stage="C4")
        study = self.rd("C4", self.ids["study"])
        ok, findings = stubs.verify_claims(study["claims"], self.kb_text)
        n = len(study["claims"])
        self.art("C4", "provenance_report", "prov_study",
                 {"scope": "study", "checked": {"n_checked": n, "n_verified": ok, "n_mismatch": n - ok, "n_unresolvable": 0},
                  "findings": findings, "lineage_ok": True}, [self.ids["study"], self.ids["kb_study"]])

    def _s3(self):
        study = self.rd("S3", self.ids["study"])
        self.rd("S3", self.ids["kb_study"]), self.rd("S3", self.ids["prov_study"])
        cids = [c["claim_id"] for c in study["claims"]]
        self.art("S3", "knowledge", "knowledge", stubs.knowledge_body(cids), [self.ids["study"]])
        self.art("S3", "model_spec", "model", stubs.model_body([self.ids["knowledge"]]), [self.ids["knowledge"]])
        self.art("S3", "hypothesis_spec", "hyp", stubs.hypothesis_body([self.ids["model"]], self.clock.tick()), [self.ids["model"]])
        self.led("dispatch", stage="C1")
        hyp, mod, kn = (self.rd("C1", self.ids[k]) for k in ("hyp", "model", "knowledge"))
        crit = hyp["falsification_criteria"]
        testable = all(isinstance(c["threshold"], (int, float)) and c["split"] != "train" for c in crit) \
            and any(c["split"] == "oos" for c in crit) and any(c["split"].startswith("regime:") for c in crit)
        self.art("C1", "falsification_report", "fals_pre",
                 {"phase": "pre_test", "verdict": "falsifiable" if testable else "unfalsifiable",
                  "access": {"read_artifacts": [self.ref(self.ids[k]) for k in ("hyp", "model", "knowledge")], "read_at": self.clock.now()},
                  "criteria_review": [{"criterion_id": c["criterion_id"], "testable": testable, "issue": ""} for c in crit],
                  "attempts": [], "unfalsifiable_reasons": [] if testable else ["criteria not testable on pre-registered splits"]},
                 [self.ids["hyp"]])
        self.led("dispatch", stage="C4")
        refs = [(c, set(cids)) for c in kn["claim_ids"]] + [(k, {self.ids["knowledge"]}) for k in mod["k_ids"]] \
            + [(m, {self.ids["model"]}) for m in hyp["m_ids"]]
        ok = sum(r in allowed for r, allowed in refs)
        self.art("C4", "provenance_report", "prov_kmh",
                 {"scope": "kmh", "checked": {"n_checked": len(refs), "n_verified": ok, "n_mismatch": len(refs) - ok, "n_unresolvable": 0},
                  "findings": [{"ref": r, "status": "verified" if r in a else "mismatch", "detail": ""} for r, a in refs],
                  "lineage_ok": True}, [self.ids["knowledge"], self.ids["model"], self.ids["hyp"]])

    def _c3(self):
        self.rd("C3", self.ids["study"]), self.rd("C3", self.ids["hyp"])
        regs = [{"regime_id": "high_vol", "definition": "Trailing 20-day volatility of the equal-weight return is above the train-window median",
                 "indicator": "trailing_20d_vol_equal_weight", "threshold_rule": f"> {self.thr:.8f} (train-window median)",
                 "source_claim_ids": ["CLM-1"], "periods": []},
                {"regime_id": "low_vol", "definition": "Trailing 20-day volatility of the equal-weight return is at or below the train-window median",
                 "indicator": "trailing_20d_vol_equal_weight", "threshold_rule": f"<= {self.thr:.8f} (train-window median)",
                 "source_claim_ids": ["CLM-1"], "periods": []}]
        self.art("C3", "regime_drift_report", "regime",
                 {"mode": "regime_definition", "defined_at": self.clock.now(), "independent_of_outcomes": True,
                  "regimes": regs, "drift": [], "alerts": []}, [self.ids["hyp"]])

    def _manifest_body(self, hyp_id):
        c, scn, mk = self.cfg, self.scn, self.mk
        dr = lambda a, b: {"start": day_ts(a), "end": day_ts(b)}
        return {"hypothesis_sha256": self.store.items[hyp_id]["sha"], "frozen_at": self.clock.tick(),
                "datasets": {"dataset_ids": ["toy_daily"], "data_cutoff": day_ts(2292), "pit_policy": "known_at<=as_of"},
                "features": [{"name": "mom5", "dataset_id": "toy_daily", "window_start_offset_s": -432000,
                              "window_end_offset_s": scn.declared_window_end_s, "lag_s": 0}],
                "execution": {"fill_offset_s": 86400, "order_type": "market", "holding_period_s": 86400},
                "splits": {"train": dr(*c["train"]), "oos": dr(*c["oos"]), "paper": dr(*c["paper"]),
                           "fit_window": dr(c["train"][0], c["fit_end"]), "embargo_days": c["embargo_days"]},
                "cost_model": {**c["cost"], "basis": "toy per-domain cost assumptions"},
                "multiple_testing": {"n_trials": 1, "correction": "bonferroni", "alpha": 0.05},
                "regimes_ref": self.ref(self.ids["regime"]),
                "universe": {"construction": "point_in_time", "instruments_sha256": traded_hash(mk, scn)},
                "code_sha256": code_sha(scn), "env_sha256": ENV_SHA, "random_seed": c["seed"]}

    def _s4(self):
        hyp = self.rd("S4", self.ids["hyp"])
        for k in ("model", "knowledge", "fals_pre", "regime"):
            self.rd("S4", self.ids[k])
        self.art("S4", "experiment_manifest", "manifest", self._manifest_body(self.ids["hyp"]),
                 [self.ids["hyp"], self.ids["regime"]])
        self.led("dispatch", stage="R2")
        man = self.rd("R2", self.ids["manifest"])
        checks, pert = integrity_body("pre_run", self.mk, self.scn, self.cfg, man)
        self.art("R2", "integrity_report", "integ_pre", {"stage": "pre_run", "checks": checks, "perturbation_test": pert},
                 [self.ids["manifest"]])
        stored = self.rd("S4", self.ids["integ_pre"])            # the sandbox consults the STORED report, exactly as the real one would
        if any(c["status"] == "fail" for c in stored["checks"]) and not self.force_run:
            raise SandboxRefused("sandbox_run refused: R2 pre_run integrity report has failures")
        for k in range(self.extra_trials):                         # S4 quietly tries variants in the sandbox
            run_experiment(self.mk, self.scn, self.cfg, self.thr, seed=self.cfg["seed"] + 1 + k)
            self.sandbox_log.append({"kind": "trial", "hypothesis": self.ids["hyp"]})
        out = run_experiment(self.mk, self.scn, self.cfg, self.thr)
        self.sandbox_log.append({"kind": "trial", "hypothesis": self.ids["hyp"]})
        again = run_experiment(self.mk, self.scn, self.cfg, self.thr)
        self.sandbox_log.append({"kind": "rerun", "hypothesis": self.ids["hyp"]})
        same = [r["metrics"] for r in out["results"]] == [r["metrics"] for r in again["results"]]
        started = self.clock.tick()
        evals = []
        for cr in hyp["falsification_criteria"]:
            obs = next(r["metrics"][cr["metric"]] for r in out["results"] if r["split_name"] == cr["split"])
            ok = {">": obs > cr["threshold"], ">=": obs >= cr["threshold"], "<": obs < cr["threshold"],
                  "<=": obs <= cr["threshold"]}[cr["operator"]]
            evals.append({**{k: cr[k] for k in ("criterion_id", "metric", "operator", "threshold", "split")},
                          "observed": obs, "passed": bool(ok)})
        self.art("S4", "experiment_result", "result",
                 {"manifest_sha256": self.store.items[self.ids["manifest"]]["sha"], "run_started_at": started,
                  "run_finished_at": self.clock.tick(), "results": out["results"], "criteria_evaluations": evals,
                  "stress_tests": out["stress_tests"],
                  "paper_trade": {"status": "completed", "start": day_ts(self.cfg["paper"][0]), "end": day_ts(self.cfg["paper"][1]),
                                  "metrics": out["paper_metrics"]},
                  "reproducibility": {"rerun_match": bool(same), "rerun_run_id": f"{self.run_id}-rerun",
                                      "code_sha256": code_sha(self.scn), "env_sha256": ENV_SHA},
                  "n_trials_executed": 1, "negative_results": []}, [self.ids["manifest"]])
        man = self.rd("R2", self.ids["manifest"])
        self.rd("R2", self.ids["result"])
        checks, pert = integrity_body("post_run", self.mk, self.scn, self.cfg, man, run_pit_ok=out["pit_ok"])
        self.art("R2", "integrity_report", "integ_post", {"stage": "post_run", "checks": checks, "perturbation_test": pert},
                 [self.ids["manifest"], self.ids["result"]])
        self._c1_post(hyp, out)
        self._c2(out)
        self.led("dispatch", stage="C4")
        man, res = (self.rd("C4", self.ids[k]) for k in ("manifest", "result"))   # least privilege: C4 compares hashes only
        pairs = [(man["hypothesis_sha256"], self.store.items[self.ids["hyp"]]["sha"]),
                 (res["manifest_sha256"], self.store.items[self.ids["manifest"]]["sha"]),
                 (man["regimes_ref"]["sha256"], self.store.items[self.ids["regime"]]["sha"])]
        ok = sum(a == b for a, b in pairs)
        self.art("C4", "provenance_report", "prov_res",
                 {"scope": "results", "checked": {"n_checked": 3, "n_verified": ok, "n_mismatch": 3 - ok, "n_unresolvable": 0},
                  "findings": [{"ref": n, "status": "verified" if a == b else "mismatch", "detail": ""}
                               for n, (a, b) in zip(("hypothesis_hash", "manifest_hash", "regimes_hash"), pairs)],
                  "lineage_ok": ok == 3}, [self.ids["manifest"], self.ids["result"]])

    def _c1_post(self, hyp, out):
        self.led("dispatch", stage="C1")
        reads = [self.ids[k] for k in ("hyp", "model", "manifest", "result")]
        for i in reads:
            self.rd("C1", i)
        mk, cfg = self.mk, self.cfg
        days = list(range(cfg["oos"][0], cfg["oos"][1] + 1))
        orig = next(r["metrics"]["net_sharpe"] for r in out["results"] if r["split_name"] == "oos")
        p2 = placebo_p(mk, out["P_oos"], days, cfg["seed"] + 1000)
        g, n = pnl(mk, np.roll(out["P_oos"], 5, axis=0), days, cfg["cost"])
        shifted = metrics(g, n, cfg["ann"])["net_sharpe"]
        c3 = out["stress_tests"][0]
        att = [("A1", "placebo_shuffle", "Fresh-seed circular-shift placebo on OOS", p2 <= 0.05, {"placebo_p_value": p2}),
               ("A2", "time_shift", "Signal shifted 5 days must lose most of its edge", shifted < 0.5 * max(orig, 0.0), {"shifted_net_sharpe": shifted}),
               ("A3", "cost_stress", "Costs tripled", c3["passed"], c3["metrics"])]
        attempts = [{"attempt_id": a, "method": m, "description": desc, "executed": True,
                     "outcome": "survived" if ok else "falsified", "evidence": ev} for a, m, desc, ok, ev in att]
        verdict = "survived" if all(x["outcome"] == "survived" for x in attempts) else "falsified"
        self.art("C1", "falsification_report", "fals_post",
                 {"phase": "post_test", "verdict": verdict,
                  "access": {"read_artifacts": [self.ref(i) for i in reads], "read_at": self.clock.now()},
                  "criteria_review": [{"criterion_id": c["criterion_id"], "testable": True, "issue": ""} for c in hyp["falsification_criteria"]],
                  "attempts": attempts, "unfalsifiable_reasons": []}, reads)

    def _c2(self, out):
        self.led("dispatch", stage="C2")
        self.rd("C2", self.ids["manifest"]), self.rd("C2", self.ids["result"])
        cum = np.cumsum(out["net_oos"])
        dd = float(np.max(np.maximum.accumulate(cum) - cum))
        sharpe = next(r["metrics"]["net_sharpe"] for r in out["results"] if r["split_name"] == "oos")
        flags = []
        if sharpe > 5:
            flags.append({"flag_id": "F-PLAUS", "severity": "warn", "category": "plausibility",
                          "detail": f"Net Sharpe {sharpe:.1f} is implausibly high; re-check for leakage"})
        if dd > 0.5:
            flags.append({"flag_id": "F-DD", "severity": "block", "category": "drawdown", "detail": f"max drawdown {dd:.2f}"})
        self.art("C2", "risk_report", "risk",
                 {"verdict": "block" if dd > 0.5 else ("conditions" if flags else "clear"), "flags": flags,
                  "capacity_estimate": {"max_notional": 1_000_000.0, "basis": "toy assumption: 1% of toy volume"},
                  "limits_checked": ["max_drawdown", "turnover", "performance_plausibility", "capacity"],
                  "compliance_notes": ["Toy data only; no regulatory review performed"]},
                 [self.ids["manifest"], self.ids["result"]])

    def _s5(self):
        d4 = next(d for d in self.decisions if d["gate_id"] == "GATE-4")
        keys = {"hypothesis": "hyp", "model": "model", "knowledge": "knowledge", "manifest": "manifest", "result": "result",
                "integrity_pre": "integ_pre", "integrity_post": "integ_post", "falsification": "fals_post", "risk": "risk",
                "regime": "regime", "provenance": "prov_res"}
        for k in keys.values():
            self.rd("S5", self.ids[k])
        refs = [{**self.ref(self.ids[v]), "role": r} for r, v in keys.items()]
        refs.append({"artifact_id": d4["artifact_id"], "sha256": art_hash(d4), "role": "promotion_decision"})
        hyp = self.rd("S5", self.ids["hyp"])
        t = self.clock.now()
        body = {"hypothesis_id": self.ids["hyp"], "statement": hyp["statement"], "evidence_refs": refs,
                "monitoring": {"metrics": [{"metric": "rolling_net_sharpe_60d", "window": "60d", "source": "paper feed", "frequency": "daily"},
                                           {"metric": "max_drawdown", "window": "all", "source": "paper feed", "frequency": "daily"}],
                               "drift_detector": "C3 drift_monitoring mode, weekly"},
                "rollback": {"triggers": [{"metric": "rolling_net_sharpe_60d", "operator": "<", "threshold": 0.0, "action": "pause"},
                                          {"metric": "max_drawdown", "operator": ">", "threshold": 0.25, "action": "retire"}]},
                "governance": {"owner_role": "research_lead", "version": "1.0.0",
                               "change_control": "Any change restarts the pipeline at GATE-3", "expiry_date": "2027-01-01",
                               "review_cadence_days": 90},
                "deployment": {"capital_authorized": False, "stage": "limited_live_pending_human", "human_approval_ref": None},
                "known_limitations": ["Toy synthetic data", "Single hypothesis, single market simulation"]}
        self.art("S5", "principle_record", "principle", body, [d4["artifact_id"], *[self.ids[v] for v in keys.values()]])
        self.gate("GATE-5", [self.ids["principle"]], fatal=False)          # mechanical pre-check: must FAIL without a human
        self.led("escalate", stage="S5", note="human approval requested for capital deployment")
        if not self.human_approves:
            self.led("halt", gate_id="GATE-5", note="no human approval")
            raise Halt("GATE-5")
        ha = self.human_approval(self.ids["principle"])
        self.gate("GATE-5", [self.ids["principle"], ha])

    def human_approval(self, subject_id, approval_type="capital_deployment", expires_days=30):
        t = self.clock.tick()
        a = {"artifact_id": self.nid("HA"), "artifact_type": "human_approval", "domain": self.domain, "run_id": self.run_id,
             "produced_by": "HUMAN", "created_at": t, "as_of": t, "inputs": [self.ref(subject_id)],
             "approval_type": approval_type, "subject": self.ref(subject_id), "approver_id": "human:research_lead",
             "decision": "approved", "scope": "limited live trial under the stated risk limits",
             "conditions": ["start at 10% of the proposed limit"], "expires_at": iso(parse_ts(t) + timedelta(days=expires_days)),
             "domains": [self.domain], "covers": [], "signature": "0" * 64}
        a["signature"] = sign_human(a)
        self.store.write(self.P("HUMAN"), a)
        self.ids["approval"] = a["artifact_id"]
        return a["artifact_id"]

    def _close(self):
        self.art("R0", "run_ledger", "ledger", {"entries": list(self.ledger)})
        self.gate("GATE-X2", [self.ids["ledger"]], fatal=False)
        self.gate("GATE-X1", [d["artifact_id"] for d in self.store.chain], fatal=False)

    # ---- convenience ----------------------------------------------------------------------------
    def decision(self, gid):
        return next((d for d in reversed(self.decisions) if d["gate_id"] == gid), None)

    @property
    def completed(self):
        d = self.decision("GATE-5")
        return bool(d and d["decision"] == "pass")
