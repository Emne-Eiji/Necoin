"""End-to-end dry run with one synthetic toy hypothesis, in both domains. Deterministic stub agents drive the real
store, schemas and gate engine. This verifies contracts, gates, isolation and leak handling, NOT LLM behaviour."""
import copy

import pytest

from conftest import get_run
from harness.common import art_hash, load_manifest, parse_ts
from harness.gates import decide, run_checks
from harness.store import Principal, StoreError

M = load_manifest()
EXPECTED = ["GATE-0", "GATE-1", "GATE-2", "GATE-3", "GATE-4", "GATE-5", "GATE-5", "GATE-X2", "GATE-X1"]


def _arts(run, atype):
    return [i["art"] for i in run.store.items.values() if i["art"]["artifact_type"] == atype]


def test_planted_effect_completes_all_stages(clean_run):
    assert clean_run.completed and clean_run.halted_at is None
    assert [d["gate_id"] for d in clean_run.decisions] == EXPECTED
    verdicts = [d["decision"] for d in clean_run.decisions]
    assert verdicts == ["pass"] * 5 + ["fail", "pass", "pass", "pass"]            # GATE-5 fails first (no human), then passes


def test_gate_5_fails_without_a_human_and_only_for_that_reason(clean_run):
    pre = clean_run.decisions[5]
    assert pre["gate_id"] == "GATE-5" and pre["produced_by"] == "R3" and pre["gate_owner"] == "HUMAN"
    assert [e["check_id"] for e in pre["evaluated"] if e["status"] != "pass"] == ["CHK-S5-07"]


def test_capital_is_never_authorised_by_the_pipeline(clean_run):
    pr = _arts(clean_run, "principle_record")[0]
    assert pr["deployment"]["capital_authorized"] is False and pr["deployment"]["human_approval_ref"] is None
    approvals = _arts(clean_run, "human_approval")
    assert len(approvals) == 1 and approvals[0]["approver_id"].startswith("human:") and approvals[0]["produced_by"] == "HUMAN"


def test_no_access_was_denied_during_a_clean_run(clean_run):
    assert [l for l in clean_run.store.log if not l["ok"]] == []


def test_released_status_follows_the_gates(clean_run):
    st = clean_run.store
    for slot_art in ("material_manifest", "study_record", "hypothesis_spec", "experiment_result", "principle_record"):
        a = _arts(clean_run, slot_art)[0]
        assert st.is_released(a["artifact_id"]), slot_art
    assert not st.is_released(_arts(clean_run, "run_ledger")[0]["artifact_id"])      # GATE-X2 releases nothing


def test_instance_lineage_is_an_acyclic_time_ordered_dag(clean_run):
    items = clean_run.store.items
    for aid, it in items.items():
        for ref in it["art"]["inputs"]:
            src = items[ref["artifact_id"]]
            assert src["sha"] == ref["sha256"]
            assert parse_ts(src["art"]["created_at"]) < parse_ts(it["art"]["created_at"])
    seen, order = set(), []
    def visit(a, stack=()):
        assert a not in stack, f"cycle through {a}"
        if a in seen:
            return
        for r in items[a]["art"]["inputs"]:
            visit(r["artifact_id"], stack + (a,))
        seen.add(a); order.append(a)
    for a in items:
        visit(a)
    assert len(order) == len(items)


def test_kmh_artifacts_are_separate_and_linked_in_order(clean_run):
    k, m, h = (_arts(clean_run, t)[0] for t in ("knowledge", "model_spec", "hypothesis_spec"))
    assert len({k["artifact_id"], m["artifact_id"], h["artifact_id"]}) == 3
    assert m["k_ids"] == [k["artifact_id"]] and h["m_ids"] == [m["artifact_id"]]
    assert {r["artifact_id"] for r in m["inputs"]} == {k["artifact_id"]} and {r["artifact_id"] for r in h["inputs"]} == {m["artifact_id"]}


def test_promotion_requirements_are_present_in_the_evidence(clean_run):
    res = _arts(clean_run, "experiment_result")[0]
    assert any(r["split_type"] == "oos" for r in res["results"])
    assert sum(r["split_type"] == "regime" for r in res["results"]) >= 2
    fal = [f for f in _arts(clean_run, "falsification_report") if f["phase"] == "post_test"][0]
    assert fal["verdict"] == "survived" and any(a["executed"] for a in fal["attempts"])


def test_the_run_is_deterministic():
    a, b = get_run("traditional"), get_run("traditional", scenario="clean", human_approves=True)
    assert [d["entry_hash"] for d in a.decisions] == [d["entry_hash"] for d in b.decisions]


# ------------------------------------------------------------------ rejection paths
def test_no_effect_control_is_falsified_and_never_reaches_s5(domain):
    run = get_run(domain, "noise")
    assert run.halted_at == "GATE-4" and not run.completed
    failed = {e["check_id"] for e in run.decision("GATE-4")["evaluated"] if e["status"] != "pass"}
    assert {"CHK-S4-15", "CHK-C1-06"} <= failed
    assert not _arts(run, "principle_record") and not any(d["gate_id"] == "GATE-5" for d in run.decisions)
    assert run.decision("GATE-X1")["decision"] == "pass"                             # the failed run is still audit-consistent


def test_without_a_human_the_run_halts_at_gate_5(domain):
    run = get_run(domain, "clean", human_approves=False)
    assert run.halted_at == "GATE-5" and not run.completed
    assert not _arts(run, "human_approval") and _arts(run, "principle_record")[0]["deployment"]["capital_authorized"] is False


def test_a_failed_gate_blocks_every_downstream_dispatch(domain):
    run = get_run(domain, "noise")
    actions = [(e["action"], e["stage"]) for e in run.ledger]
    assert ("dispatch", "S5") not in actions
    assert any(a == "halt" for a, _ in actions)


# ------------------------------------------------------------------ S4 and R0 cannot bypass R3
def test_s4_cannot_write_promotion_artifacts_or_decisions(clean_run):
    s4 = Principal("S4", clean_run.domain)
    for atype in ("principle_record", "human_approval", "gate_decision", "experiment_result"):
        art = copy.deepcopy(_arts(clean_run, atype)[0])
        art["artifact_id"] = "X-" + art["artifact_id"]
        with pytest.raises(StoreError):
            (clean_run.store.append_decision if atype == "gate_decision" else clean_run.store.write)(s4, art) \
                if atype != "experiment_result" else clean_run.store.write(Principal("S5", clean_run.domain), art)


def test_s5_cannot_read_stage_4_artifacts_before_gate_4():
    run = get_run("traditional", "declared_lookahead", force_run=True)                # GATE-4 failed: nothing released
    result = _arts(run, "experiment_result")[0]["artifact_id"]
    assert not run.store.is_released(result)
    with pytest.raises(StoreError):
        run.store.read(Principal("S5", "traditional"), result)


def test_r0_cannot_sign_or_append_r3_owned_decisions(clean_run):
    bundle, ctx = clean_run.gate_inputs["GATE-4"]
    with pytest.raises(PermissionError):
        decide("GATE-4", bundle, ctx, "R0", clean_run.store.head(), len(clean_run.store.chain) + 1, "2030-01-01T00:00:00Z", "r1")
    forged = copy.deepcopy(clean_run.store.chain[4])                                 # an R3 decision re-signed as R0
    forged["produced_by"] = "R0"
    with pytest.raises(StoreError):
        clean_run.store.append_decision(Principal("R0", clean_run.domain), forged)


def test_a_ledger_that_dispatches_past_a_failed_gate_is_caught():
    run = get_run("traditional", "noise")
    bundle, ctx = run.gate_inputs["GATE-X2"]
    b2 = copy.deepcopy(bundle)
    led = next(a for a in b2 if a["artifact_type"] == "run_ledger")
    led["entries"].append({**led["entries"][0], "seq": len(led["entries"]) + 1, "action": "dispatch", "stage": "S5"})
    ctx2 = {**ctx, "hashes": {**ctx["hashes"], led["artifact_id"]: art_hash(led)}}
    assert {r["check_id"]: r["status"] for r in run_checks("GATE-X2", b2, ctx2)}["CHK-R0-05"] == "fail"


def test_c1_has_independent_access_to_hypothesis_and_results(clean_run):
    arts = M["artifacts"]
    assert "C1" in arts["hypothesis_spec"]["pre_gate_readers"] and "C1" in arts["experiment_result"]["pre_gate_readers"]
    post = [f for f in _arts(clean_run, "falsification_report") if f["phase"] == "post_test"][0]
    read = {r["artifact_id"] for r in post["access"]["read_artifacts"]}
    assert _arts(clean_run, "hypothesis_spec")[0]["artifact_id"] in read and _arts(clean_run, "experiment_result")[0]["artifact_id"] in read
    assert all(clean_run.store.items[r["artifact_id"]]["sha"] == r["sha256"] for r in post["access"]["read_artifacts"])
