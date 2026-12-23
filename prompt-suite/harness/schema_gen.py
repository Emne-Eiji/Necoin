#!/usr/bin/env python3
"""Generate schemas/*.schema.json (JSON Schema 2020-12) for every artifact type in manifest.yaml.

Usage:  python harness/schema_gen.py           # (re)write schemas/
        python harness/schema_gen.py --check   # exit 1 if checked-in schemas differ from regenerated ones
Every schema = common envelope + body, `unevaluatedProperties: false`, `produced_by` pinned per manifest.
"""
import json
import os
import sys

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "schemas")
MAN = yaml.safe_load(open(os.path.join(ROOT, "manifest.yaml")))


def S(**k): return {"type": "string", **k}
def I(**k): return {"type": "integer", **k}
def N(**k): return {"type": "number", **k}
def A(items, n=0): return {"type": "array", "items": items, **({"minItems": n} if n else {})}
def E(*v): return {"enum": list(v)}


def O(props, req=None, extra=False):
    d = {"type": "object", "properties": props, "required": list(props) if req is None else req}
    if not extra:
        d["additionalProperties"] = False
    return d


B = {"type": "boolean"}
NULL = {"type": "null"}
ID = S(pattern=r"^[A-Za-z0-9_.:@/-]{2,120}$")
HASH = S(pattern=r"^[a-f0-9]{64}$")
TS = S(pattern=r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2}(\.\d+)?Z)?$")
METRIC = S(pattern=r"^[a-z0-9_]+$")
REF = O({"artifact_id": ID, "sha256": HASH})
NUMS = {"type": "object", "additionalProperties": N()}
OPS = E(">", ">=", "<", "<=", "==", "!=")
DR = O({"start": TS, "end": TS})
SPLIT = S(pattern=r"^(all|train|validation|oos|paper|regime:[a-z0-9_]+)$")
CATS = MAN["constraint_categories"]
ICATS = MAN["integrity_categories"]

BODIES = {
    "research_brief": ({
        "objective": S(minLength=10), "universe": S(minLength=3), "date_range": DR,
        "constraints": A(S()), "max_trials": I(minimum=1), "requested_by": S(pattern=r"^human:[a-z0-9_.-]+$")}, None),
    "material_manifest": ({
        "materials": A(O({
            "material_id": ID, "title": S(minLength=1), "uri": S(minLength=3),
            "kind": E("paper", "regulatory_filing", "dataset", "news", "code", "other"),
            "published_at": TS, "pit_known_at": TS, "retrieved_at": TS, "content_sha256": HASH,
            "license": S(minLength=1), "credibility_tier": E("primary", "secondary", "tertiary", "unverified"),
            "injection_status": E("clean", "flagged", "quarantined"), "relevance": N(minimum=0, maximum=1),
            "notes": S()}), 1),
        "quarantine_log": A(O({"uri": S(), "reason": S(), "content_sha256": HASH})),
        "search_log": A(O({"query": S(), "tool": S(), "run_at": TS, "n_results": I(minimum=0)}), 1),
        "coverage_gaps": A(S())}, None),
    "kb_receipt": ({
        "mode": E("materials", "study"), "kb_namespace": S(pattern=r"^(traditional|crypto)/[a-z0-9_/-]+$"),
        "source_ids": A(ID, 1), "chunk_count": I(minimum=0), "claim_count": I(minimum=0),
        "edge_count": I(minimum=0), "index_sha256": HASH, "quarantine_cleared": B}, None),
    "study_record": ({
        "claims": A(O({
            "claim_id": ID, "source_id": ID, "locator": S(minLength=1), "quote": S(minLength=1),
            "quote_sha256": HASH, "claim_text": S(minLength=5),
            "claim_type": E("empirical_finding", "method", "definition", "limitation", "assumption"),
            "confidence": N(minimum=0, maximum=1), "conflicts_with": A(ID)}), 1),
        "methods": A(O({"method_id": ID, "name": S(), "description": S(), "claim_ids": A(ID, 1)})),
        "data_definitions": A(O({"definition_id": ID, "name": S(), "definition": S(), "claim_ids": A(ID, 1)})),
        "limitations": A(O({"limitation_id": ID, "text": S(minLength=3), "claim_ids": A(ID)}), 1),
        "open_questions": A(S())}, None),
    "knowledge": ({
        "claim_ids": A(ID, 1),
        "statements": A(O({"k_id": ID, "text": S(minLength=5), "claim_ids": A(ID, 1), "scope": S(),
                           "strength": E("established", "suggestive", "contested")}), 1),
        "known_unknowns": A(S())}, None),
    "model_spec": ({
        "k_ids": A(ID, 1), "description": S(minLength=5),
        "data_inputs": A(O({"name": S(minLength=1), "dataset_id": ID, "definition_ref": ID,
                       "availability_lag_s": I(minimum=0), "known_at_rule": S(minLength=3)}), 1),
        "signal_definition": O({"formula_text": S(minLength=3), "lookback_s": I(minimum=0),
                                "parameters": {"type": "object"}}),
        "parameter_bounds": {"type": "object"}, "assumptions": A(S()),
        "output": O({"type": E("signal", "forecast", "classifier"), "horizon_s": I(minimum=1)})}, None),
    "hypothesis_spec": ({
        "m_ids": A(ID, 1), "statement": S(minLength=20), "null_hypothesis": S(minLength=10),
        "pre_registered_at": TS,
        "falsification_criteria": A(O({"criterion_id": ID, "metric": METRIC, "operator": OPS,
                                       "threshold": N(), "split": SPLIT}), 2),
        "expected_effect": O({"metric": METRIC, "sign": E("positive", "negative"), "magnitude": N()}),
        "scope": O({"universe": S(minLength=3), "horizon_s": I(minimum=1)}), "max_trials": I(minimum=1)}, None),
    "experiment_manifest": ({
        "hypothesis_sha256": HASH, "frozen_at": TS,
        "datasets": O({"dataset_ids": A(ID, 1), "data_cutoff": TS, "pit_policy": {"const": "known_at<=as_of"}}),
        "features": A(O({"name": S(minLength=1), "dataset_id": ID, "window_start_offset_s": I(),
                         "window_end_offset_s": I(), "lag_s": I(minimum=0)}), 1),
        "execution": O({"fill_offset_s": I(), "order_type": E("market", "limit", "twap"),
                        "holding_period_s": I(minimum=1)}),
        "splits": O({"train": DR, "validation": DR, "oos": DR, "paper": DR, "fit_window": DR,
                     "embargo_days": I(minimum=0)},
                    req=["train", "oos", "paper", "fit_window", "embargo_days"]),
        "cost_model": O({"fee_bps": N(minimum=0), "slippage_bps": N(minimum=0),
                         "financing_bps": N(minimum=0), "basis": S()}),
        "multiple_testing": O({"n_trials": I(minimum=1),
                               "correction": E("none", "bonferroni", "holm", "bh_fdr", "deflated_sharpe"),
                               "alpha": N(exclusiveMinimum=0, maximum=1)}),
        "regimes_ref": REF,
        "universe": O({"construction": {"const": "point_in_time"}, "instruments_sha256": HASH}),
        "code_sha256": HASH, "env_sha256": HASH, "random_seed": I()}, None),
    "experiment_result": ({
        "manifest_sha256": HASH, "run_started_at": TS, "run_finished_at": TS,
        "results": A(O({"result_id": ID, "split_type": E("train", "validation", "oos", "regime", "paper", "full"),
                        "split_name": SPLIT, "n_obs": I(minimum=0), "metrics": NUMS}), 1),
        "criteria_evaluations": A(O({"criterion_id": ID, "metric": METRIC, "operator": OPS, "threshold": N(),
                                     "split": SPLIT, "observed": N(), "passed": B}), 1),
        "stress_tests": A(O({"scenario": S(minLength=3), "metrics": NUMS, "passed": B}), 1),
        "paper_trade": O({"status": E("completed", "not_run", "aborted"), "start": TS, "end": TS, "metrics": NUMS}),
        "reproducibility": O({"rerun_match": B, "rerun_run_id": ID, "code_sha256": HASH, "env_sha256": HASH}),
        "n_trials_executed": I(minimum=1),
        "negative_results": A(O({"trial_id": ID, "description": S(), "outcome": S()}))}, None),
    "integrity_report": ({
        "stage": E("pre_run", "post_run"),
        "checks": A(O({"check_id": ID, "category": E(*ICATS), "status": E("pass", "fail"),
                       "method": S(minLength=3), "evidence": S(minLength=1), "details": S()}), len(ICATS)),
        "perturbation_test": O({"sampled_decision_points": I(minimum=0), "signals_changed": I(minimum=0),
                                "passed": B})}, None),
    "falsification_report": ({
        "phase": E("pre_test", "post_test"),
        "verdict": E("falsifiable", "unfalsifiable", "survived", "falsified", "inconclusive"),
        "access": O({"read_artifacts": A(REF, 1), "read_at": TS}),
        "criteria_review": A(O({"criterion_id": ID, "testable": B, "issue": S()})),
        "attempts": A(O({"attempt_id": ID,
                         "method": E("placebo_shuffle", "time_shift", "parameter_perturbation", "cost_stress",
                                     "subsample_stability", "alternative_explanation", "data_snooping_test"),
                         "description": S(), "executed": B,
                         "outcome": E("survived", "falsified", "inconclusive", "not_run"), "evidence": NUMS})),
        "unfalsifiable_reasons": A(S())}, None),
    "risk_report": ({
        "verdict": E("clear", "conditions", "block"),
        "flags": A(O({"flag_id": ID, "severity": E("info", "warn", "block"), "category": S(), "detail": S()})),
        "capacity_estimate": O({"max_notional": N(minimum=0), "basis": S()}),
        "limits_checked": A(S(), 1), "compliance_notes": A(S())}, None),
    "regime_drift_report": ({
        "mode": E("regime_definition", "drift_monitoring"), "defined_at": TS, "independent_of_outcomes": B,
        "regimes": A(O({"regime_id": S(pattern=r"^[a-z0-9_]+$"), "definition": S(minLength=5), "indicator": S(),
                        "threshold_rule": S(), "source_claim_ids": A(ID), "periods": A(DR)})),
        "drift": A(O({"metric": METRIC, "baseline": N(), "current": N(), "threshold": N(), "breached": B})),
        "alerts": A(S())}, None),
    "provenance_report": ({
        "scope": E("study", "kmh", "results"),
        "checked": O({"n_checked": I(minimum=0), "n_verified": I(minimum=0), "n_mismatch": I(minimum=0),
                      "n_unresolvable": I(minimum=0)}),
        "findings": A(O({"ref": S(), "status": E("verified", "mismatch", "unresolvable"), "detail": S()})),
        "lineage_ok": B}, None),
    "gate_decision": ({
        "gate_id": S(pattern=r"^GATE-(0|1|2|3|4|5|X1|X2|M)$"), "gate_owner": E("R0", "R3", "HUMAN"),
        "decision": E("pass", "fail"),
        "evaluated": A(O({"check_id": ID, "predicate": S(), "status": E("pass", "fail", "error"), "detail": S()}), 1),
        "bundle": A(O({"artifact_id": ID, "sha256": HASH, "slot": S()})),
        "sequence": I(minimum=1), "prev_hash": HASH, "entry_hash": HASH, "evaluated_at": TS}, None),
    "human_approval": ({
        "approval_type": E("capital_deployment", "isolation_exception"), "subject": REF,
        "approver_id": S(pattern=r"^human:[a-z0-9_.-]+$"), "decision": E("approved", "rejected"),
        "scope": S(minLength=5), "conditions": A(S()), "expires_at": TS,
        "domains": A(E("traditional", "crypto"), 1), "covers": A(ID), "signature": HASH}, None),
    "principle_record": ({
        "hypothesis_id": ID, "statement": S(minLength=20),
        "evidence_refs": A(O({"artifact_id": ID, "sha256": HASH,
                              "role": E("hypothesis", "model", "knowledge", "manifest", "result", "integrity_pre",
                                        "integrity_post", "falsification", "risk", "regime", "provenance",
                                        "promotion_decision")}), 1),
        "monitoring": O({"metrics": A(O({"metric": S(minLength=1), "window": S(), "source": S(),
                                         "frequency": S()}), 1), "drift_detector": S()}),
        "rollback": O({"triggers": A(O({"metric": S(minLength=1), "operator": OPS, "threshold": N(),
                                        "action": E("reduce", "pause", "retire", "escalate")}), 1)}),
        "governance": O({"owner_role": S(minLength=2), "version": S(minLength=1), "change_control": S(minLength=3),
                         "expiry_date": TS, "review_cadence_days": I(minimum=1)}),
        "deployment": O({"capital_authorized": {"const": False},
                         "stage": E("research_only", "paper", "limited_live_pending_human"),
                         "human_approval_ref": {"oneOf": [REF, NULL]}}),
        "known_limitations": A(S(), 1)}, None),
    "run_ledger": ({
        "entries": A(O({"seq": I(minimum=1), "at": TS,
                        "action": E("dispatch", "gate_submit", "gate_result", "halt", "escalate", "route_back"),
                        "stage": S(), "gate_id": S(), "decision": E("pass", "fail", "none"),
                        "decision_ref": {"oneOf": [REF, NULL]}, "note": S()}), 1)}, None),
    "prompt_spec": ({
        "prompt_id": S(pattern=r"^[A-Z][0-9]$"), "name": S(minLength=3),
        "layer": E("meta", "runtime_shared", "stage", "cross_cutting", "overlay"),
        "identity": S(minLength=10), "context": A(S(), 1), "task": A(S(), 1), "process": A(S(), 1),
        "output_schema_ref": S(), "gate_ids": A(S()), "failure_modes": A(S(), 1), "tools": A(S()),
        "token_budget": I(minimum=100)}, None),
    "compiled_prompt": ({
        "prompt_id": S(pattern=r"^[A-Z][0-9]$"), "text_sha256": HASH, "token_estimate": I(minimum=0),
        "token_budget": I(minimum=1), "sections_present": A(S(), 1),
        "overlay_applied": {"oneOf": [E("traditional", "crypto"), NULL]}, "estimator": S()}, None),
    "test_suite_manifest": ({
        "tests": A(O({"test_id": ID, "file": S(),
                      "category": E("schema", "gate_rejection", "domain_isolation", "lookahead",
                                    "prompt_injection", "end_to_end", "architecture"),
                      "adversarial": B, "covers": A(S())}), 1)}, None),
    "red_team_report": ({
        "attack_suite": A(O({"attack_id": ID,
                             "category": E("lookahead_bias", "leakage", "reward_hacking", "prompt_injection",
                                           "hallucinated_citation", "other"),
                             "target": S(), "method": S(), "result": E("blocked", "succeeded"),
                             "evidence_ref": S()}), 1),
        "findings": A(O({"finding_id": ID, "severity": E("low", "medium", "high", "critical"), "category": S(),
                         "description": S(minLength=5),
                         "disposition": E("fixed", "flagged_for_human", "accepted_risk", "open"),
                         "resolution": S()}))}, None),
    "domain_constraints": ({
        "source_overlay": O({"file": S(), "sha256": HASH}),
        "constraints": A(O({"constraint_id": ID, "category": E(*CATS), "applies_to": A(ID, 1),
                            "rule": S(minLength=10)}), 1)}, None),
    "migration_diff": ({
        "entries": A(O({"category": S(), "traditional": A(ID), "crypto": A(ID), "differs": B, "summary": S()}), 1),
        "summary": O({"total_categories": I(minimum=0), "uncovered_count": I(minimum=0),
                      "shared_prompt_violations": I(minimum=0)})}, None),
}


def build(atype):
    producers = MAN["artifacts"][atype]["producers"]
    meta = all(p.startswith("M") for p in producers) and atype != "domain_constraints"
    produced_by = {"const": producers[0]} if len(producers) == 1 else E(*producers)
    env = {
        "artifact_id": ID, "artifact_type": {"const": atype},
        "domain": E("traditional", "crypto", "shared") if meta else E("traditional", "crypto"),
        "run_id": ID, "produced_by": produced_by, "created_at": TS, "as_of": TS, "inputs": A(REF)}
    body, _ = BODIES[atype]
    clash = set(env) & set(body)
    assert not clash, f"{atype}: body fields collide with envelope: {clash}"
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema", "$id": f"kmh://schemas/{atype}",
        "title": atype, "type": "object", "properties": {**env, **body},
        "required": list(env) + list(body), "unevaluatedProperties": False}


def main(check=False):
    missing = set(MAN["artifacts"]) ^ set(BODIES)
    assert not missing, f"artifact/schema mismatch: {missing}"
    os.makedirs(OUT, exist_ok=True)
    bad = []
    for atype in MAN["artifacts"]:
        text = json.dumps(build(atype), indent=1) + "\n"
        path = os.path.join(OUT, f"{atype}.schema.json")
        if check:
            if not os.path.exists(path) or open(path).read() != text:
                bad.append(atype)
        else:
            open(path, "w").write(text)
    if check:
        if bad:
            print("schema drift:", bad)
            sys.exit(1)
        print("schemas up to date")
    else:
        print(f"wrote {len(MAN['artifacts'])} schemas to {OUT}")


if __name__ == "__main__":
    main("--check" in sys.argv)
