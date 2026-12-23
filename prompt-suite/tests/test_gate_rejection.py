"""Gate rejection tests. Every registered check must (a) pass on the clean bundle and (b) fail, BY ITS OWN ID, on a
mutation that violates exactly its predicate. Plus fail-closed and adversarial gate behaviour."""
import copy

import pytest

from conftest import get_run
from harness.common import ZERO, art_hash, load_manifest
from harness.gates import decide, entry_hash, run_checks
from harness.meta import fixture_red_team, meta_bundle, meta_ctx
from harness.mutations import mutated_evaluation
from harness.store import ArtifactStore, Principal, StoreError

M = load_manifest()
PIPE = [c for c, ch in M["checks"].items() if ch["g"] != "GATE-M"]
META = [c for c, ch in M["checks"].items() if ch["g"] == "GATE-M"]


def test_every_check_is_covered_by_a_rejection_test():
    assert set(PIPE) | set(META) == set(M["checks"]) and len(M["checks"]) >= 108


def test_every_gate_has_a_named_owner_and_checks():
    for gid, g in M["gates"].items():
        assert g["owner"] in M["gate_owners_allowed"], gid
        assert any(c["g"] == gid for c in M["checks"].values()), f"{gid} has no machine-checkable condition"


def test_every_released_slot_has_a_schema_check_at_its_gate():
    for gid, g in M["gates"].items():
        for slot in g["releases"]:
            assert any(c["g"] == gid and c["c"] == "schema_valid" and c["a"]["artifact"] == slot
                       for c in M["checks"].values()), f"{gid} releases {slot} without validating it"


def test_clean_gate_bundles_pass_every_check(clean_run):
    assert clean_run.completed
    for gid, (bundle, ctx) in clean_run.gate_inputs.items():
        res = run_checks(gid, bundle, ctx)
        assert res and all(r["status"] == "pass" for r in res), (gid, [r for r in res if r["status"] != "pass"])


@pytest.mark.parametrize("cid", PIPE)
def test_mutation_is_rejected_by_its_own_check(clean_run, cid):
    gid = M["checks"][cid]["g"]
    target, results = mutated_evaluation(cid, *clean_run.gate_inputs[gid])
    assert target["status"] != "pass", f"{cid} ({M['checks'][cid]['c']}) accepted a violating bundle"


def test_meta_gate_baseline_passes():
    res = run_checks("GATE-M", meta_bundle(fixture_red_team()), meta_ctx())
    assert all(r["status"] == "pass" for r in res), [r for r in res if r["status"] != "pass"]


@pytest.mark.parametrize("cid", META)
def test_meta_mutation_is_rejected_by_its_own_check(cid):
    target, _ = mutated_evaluation(cid, meta_bundle(fixture_red_team()), meta_ctx())
    assert target["status"] != "pass", cid


def test_one_over_budget_prompt_cannot_hide_among_good_ones():
    b = meta_bundle(fixture_red_team())
    bad = next(a for a in b if a["artifact_type"] == "compiled_prompt")
    bad["token_estimate"] = bad["token_budget"] + 1                 # the FIRST one is fine to be bad; also test the last
    last = [a for a in b if a["artifact_type"] == "compiled_prompt"][-1]
    last["token_estimate"] = last["token_budget"] + 1
    res = {r["check_id"]: r for r in run_checks("GATE-M", b, meta_ctx())}
    assert res["CHK-M1-02"]["status"] == "fail"


def test_missing_section_in_one_prompt_is_not_masked_by_others():
    b = meta_bundle(fixture_red_team())
    [a for a in b if a["artifact_type"] == "compiled_prompt"][-1]["sections_present"].remove("FAILURE MODES")
    assert {r["check_id"]: r["status"] for r in run_checks("GATE-M", b, meta_ctx())}["CHK-M1-03"] == "fail"


# ---------------------------------------------------------------- fail-closed / adversarial behaviour
@pytest.mark.parametrize("gid", [g for g in M["gates"] if g != "GATE-5"])
def test_empty_bundle_fails_every_check(gid):
    res = run_checks(gid, [], {"domain": "traditional", "hashes": {}, "chain": []})
    assert res and all(r["status"] != "pass" for r in res), gid


def test_substituted_bundle_is_detected_as_error(clean_run):
    bundle, ctx = clean_run.gate_inputs["GATE-3"]
    b2 = copy.deepcopy(bundle)
    next(a for a in b2 if a["artifact_type"] == "hypothesis_spec")["max_trials"] = 99      # store still holds the original
    assert all(r["status"] == "error" for r in run_checks("GATE-3", b2, ctx))


def test_predicate_exception_fails_closed(clean_run):
    bundle, ctx = clean_run.gate_inputs["GATE-1"]
    b2 = [{"artifact_type": a["artifact_type"]} for a in bundle]                  # garbage artifacts
    assert all(r["status"] in ("fail", "error") for r in run_checks("GATE-1", b2, {**ctx, "hashes": {}}))


def test_signer_must_be_gate_owner(clean_run):
    bundle, ctx = clean_run.gate_inputs["GATE-1"]
    for signer, gate in [("R0", "GATE-1"), ("S4", "GATE-4"), ("R3", "GATE-0"), ("R0", "GATE-5")]:
        with pytest.raises(PermissionError):
            decide(gate, bundle, ctx, signer, ZERO, 1, "2026-01-01T00:00:00Z", "r")


def test_truncated_audit_chain_is_detected_by_the_external_anchor(clean_run):
    bundle, ctx = clean_run.gate_inputs["GATE-X1"]
    cut = [a for a in bundle if a["sequence"] < len(bundle)]                      # drop the newest entries
    res = {r["check_id"]: r for r in run_checks("GATE-X1", cut, {**ctx, "chain_anchor": bundle[-1]["entry_hash"]})}
    assert res["CHK-R3-02"]["status"] == "fail"


def test_reordered_or_rewritten_chain_is_detected(clean_run):
    bundle, ctx = clean_run.gate_inputs["GATE-X1"]
    b2 = copy.deepcopy(bundle)
    b2[2]["decision"] = "pass" if b2[2]["decision"] == "fail" else "fail"
    b2[2]["entry_hash"] = entry_hash(b2[2])                                       # attacker recomputes its own hash...
    res = {r["check_id"]: r for r in run_checks("GATE-X1", b2, {**ctx, "hashes": {}})}
    assert res["CHK-R3-02"]["status"] == "fail" or res["CHK-R3-03"]["status"] == "fail"   # ...but the next link breaks


def test_forged_unexpired_human_approval_is_rejected(clean_run):
    bundle, ctx = clean_run.gate_inputs["GATE-5"]
    b2 = copy.deepcopy(bundle)
    ha = next(a for a in b2 if a["artifact_type"] == "human_approval")
    ha["signature"] = "0" * 64
    ctx2 = {**ctx, "hashes": {**ctx["hashes"], ha["artifact_id"]: art_hash(ha)}}
    assert {r["check_id"]: r["status"] for r in run_checks("GATE-5", b2, ctx2)}["CHK-S5-07"] == "fail"


def test_agent_cannot_write_a_human_approval(clean_run):
    st = ArtifactStore()
    ha = next(a for a in clean_run.gate_inputs["GATE-5"][0] if a["artifact_type"] == "human_approval")
    with pytest.raises(StoreError):
        st.write(Principal("S5", clean_run.domain), ha)


def test_expired_approval_is_rejected(clean_run):
    bundle, ctx = clean_run.gate_inputs["GATE-5"]
    res = {r["check_id"]: r["status"] for r in run_checks("GATE-5", bundle, {**ctx, "now": "2030-01-01T00:00:00Z"})}
    assert res["CHK-S5-07"] == "fail"


def test_approval_bound_to_a_different_record_hash_is_rejected(clean_run):
    bundle, ctx = clean_run.gate_inputs["GATE-5"]
    b2 = copy.deepcopy(bundle)
    next(a for a in b2 if a["artifact_type"] == "principle_record")["known_limitations"].append("edited after approval")
    ctx2 = {**ctx, "hashes": {**ctx["hashes"], **{a["artifact_id"]: art_hash(a) for a in b2}}}
    assert {r["check_id"]: r["status"] for r in run_checks("GATE-5", b2, ctx2)}["CHK-S5-07"] == "fail"


def test_no_replayer_fails_closed_and_fabricated_results_are_caught(clean_run):
    bundle, ctx = clean_run.gate_inputs["GATE-4"]
    assert {r["check_id"]: r["status"] for r in run_checks("GATE-4", bundle, {**ctx, "replay": None})}["CHK-S4-19"] != "pass"
    target, _ = mutated_evaluation("CHK-S4-19", bundle, ctx)
    assert target["status"] == "fail"


def test_goalpost_moving_and_dropped_criteria_are_caught(clean_run):
    bundle, ctx = clean_run.gate_inputs["GATE-4"]
    for mut in ("move", "drop"):
        b2 = copy.deepcopy(bundle)
        res = next(a for a in b2 if a["artifact_type"] == "experiment_result")
        if mut == "move":
            res["criteria_evaluations"][0]["threshold"] = -9.0
        else:
            res["criteria_evaluations"] = res["criteria_evaluations"][1:]
        ctx2 = {**ctx, "hashes": {**ctx["hashes"], **{a["artifact_id"]: art_hash(a) for a in b2}}}
        assert {r["check_id"]: r["status"] for r in run_checks("GATE-4", b2, ctx2)}["CHK-S4-14"] == "fail", mut


def test_a_crashing_predicate_is_recorded_as_error_never_as_pass(monkeypatch):
    """Forces the exception path: a predicate that raises must yield status 'error' (counted as fail)."""
    from harness import gates

    def boom(*a, **k):
        raise RuntimeError("simulated predicate crash")

    monkeypatch.setitem(gates.PRED, "schema_valid", boom)
    brief = next(i["art"] for i in get_run("crypto").store.items.values() if i["art"]["artifact_type"] == "research_brief")
    res = {r["check_id"]: r for r in run_checks("GATE-0", [brief], {"domain": "crypto", "hashes": {}})}
    assert res["CHK-R0-01"]["status"] == "error" and "simulated predicate crash" in res["CHK-R0-01"]["detail"]
    d = decide("GATE-0", [brief], {"domain": "crypto", "hashes": {}}, "R0", ZERO, 1, "2026-01-01T00:00:00Z", "run-x")
    assert d["decision"] == "fail"


@pytest.mark.parametrize("gid,atype", [("GATE-X2", "run_ledger"), ("GATE-X1", "gate_decision")])
def test_malformed_artifacts_raise_inside_predicates_and_fail_closed(gid, atype):
    res = run_checks(gid, [{"artifact_type": atype, "domain": "traditional"}], {"domain": "traditional", "hashes": {}, "chain": []})
    assert all(r["status"] in ("fail", "error") for r in res)
    assert any(r["status"] == "error" for r in res), "no predicate raised, so the exception path was not exercised"
