"""Architecture invariants: manifest resolution, headers, sections, budgets, tool permissions, R3 cannot be bypassed,
stage prompts name their exact schemas, and the repository matches the required output tree."""
import json
import os
import re
from pathlib import Path

import pytest
import yaml

from conftest import ROOT
from harness.build import DOMAIN_LAYERS, compile_prompt, split_prompt
from harness.common import est_tokens, load_manifest

M = load_manifest()
P = M["prompts"]
TEXT = {pid: Path(ROOT, e["file"]).read_text() for pid, e in P.items()}
BODY = {pid: split_prompt(t)[1] for pid, t in TEXT.items()}


def test_there_are_exactly_twenty_prompts_in_the_required_layers():
    layers = {}
    for e in P.values():
        layers[e["layer"]] = layers.get(e["layer"], 0) + 1
    assert len(P) == 20 and layers == {"meta": 5, "runtime_shared": 4, "stage": 5, "cross_cutting": 4, "overlay": 2}


def test_every_dependency_tool_artifact_and_gate_resolves():
    for pid, e in P.items():
        assert Path(ROOT, e["file"]).exists(), pid
        assert set(e["depends_on"]) <= set(P), pid
        assert set(e["tools"]) <= set(M["tools"]), pid
        for a in e["input_artifacts"]:
            prods = [x for x in M["artifacts"][a]["producers"] if x != "HUMAN"]
            assert not prods or any(x in e["depends_on"] or x == pid for x in prods), (pid, a)
        for a in e["output_artifacts"]:
            assert pid in M["artifacts"][a]["producers"], (pid, a)
    for cid, c in M["checks"].items():
        assert c["p"] in P and c["g"] in M["gates"], cid
    for a, reg in M["artifacts"].items():
        assert set(reg["producers"]) <= set(P) | {"HUMAN"} and set(reg.get("pre_gate_readers", [])) <= set(P), a


def test_every_prompt_input_is_readable_by_that_prompt():
    released = {slot.split("@")[0] for g in M["gates"].values() for slot in g["releases"]}
    for pid, e in P.items():
        if pid in ("R3",):
            continue                                                   # R3 reads submitted artifacts by construction
        for a in e["input_artifacts"]:
            reg = M["artifacts"][a]
            assert reg.get("public") or pid in reg["producers"] or pid in reg.get("pre_gate_readers", []) or a in released, (pid, a)


def test_gate_criteria_equal_the_checks_each_prompt_is_accountable_for():
    for pid, e in P.items():
        assert sorted(e["gate_criteria"]) == sorted(c for c, ch in M["checks"].items() if ch["p"] == pid), pid


def test_headers_equal_the_manifest_and_have_all_required_fields():
    need = ["id", "name", "layer", "domain", "depends_on", "tools", "input_artifacts", "output_artifacts", "gate_criteria", "token_budget"]
    for pid, e in P.items():
        hdr = split_prompt(TEXT[pid])[0]
        assert hdr and all(k in hdr for k in need), pid
        assert hdr["id"] == pid and all(hdr[k] == e[k] for k in need[1:]), pid


@pytest.mark.parametrize("pid", [p for p in P if p != "M0"])
def test_five_layer_body_plus_gates_and_failure_modes(pid):
    heads = re.findall(r"^# ([A-Z ]+)\s*$", BODY[pid], re.M)
    expected = M["required_sections"] + (["CONSTRAINTS"] if P[pid]["layer"] == "overlay" else [])
    assert heads == expected, (pid, heads)


def test_m0_maps_every_required_section():
    for section, marker in P["M0"]["section_map"].items():
        assert marker in BODY["M0"], section


@pytest.mark.parametrize("pid", [p for p in P if p != "M0"])
def test_quality_gate_section_names_every_check_the_prompt_is_accountable_for(pid):
    gates = BODY[pid].split("# QUALITY GATES")[1].split("# FAILURE MODES")[0]
    nums = set(re.findall(r"CHK-[A-Z0-9]+-(\d\d)", gates)) | set(re.findall(r"(?<![\w-])-(\d\d)\b", gates))
    for a, b in re.findall(r"CHK-[A-Z0-9]+-(\d\d) to CHK-[A-Z0-9]+-(\d\d)", gates):
        nums |= {f"{i:02d}" for i in range(int(a), int(b) + 1)}
    for c in P[pid]["gate_criteria"]:
        assert c.split("-")[-1] in nums and (c in gates or f"CHK-{c.split('-')[1]}" in gates), f"{pid}: {c} not stated machine-checkably"


# ---------------------------------------------------------------- stage prompts name exact schemas
SCHEMA = lambda t: f"schemas/{t}.schema.json"


@pytest.mark.parametrize("pid", [p for p, e in P.items() if e["layer"] == "stage"])
def test_stage_prompts_reference_exact_schemas_consumed_and_produced(pid):
    for t in P[pid]["output_artifacts"] + P[pid]["input_artifacts"]:
        assert SCHEMA(t) in BODY[pid], f"{pid} does not name {SCHEMA(t)}"


@pytest.mark.parametrize("pid", [p for p, e in P.items() if e["layer"] in ("runtime_shared", "cross_cutting", "meta") and p != "M0"])
def test_other_agents_reference_the_exact_schemas_they_produce(pid):
    for t in P[pid]["output_artifacts"]:
        assert SCHEMA(t) in BODY[pid], f"{pid} does not name {SCHEMA(t)}"


# ---------------------------------------------------------------- budgets
def test_token_budgets_hold_for_every_compiled_prompt_in_both_domains():
    table = json.load(open(os.path.join(ROOT, "build/token_table.json")))
    for pid, e in P.items():
        cap = 4000 if pid in ("R0", "M0") else 2500
        assert e["token_budget"] == cap, pid
        for dom in (["traditional", "crypto"] if e["layer"] in DOMAIN_LAYERS else [None]):
            c = compile_prompt(M, pid, dom)
            assert est_tokens(c["text"]) <= e["token_budget"], (pid, dom, est_tokens(c["text"]))
        assert table[pid]["max_total"] <= e["token_budget"] and table[pid]["status"] == "ok"


def test_reported_token_estimates_are_recomputed_not_trusted():
    table = json.load(open(os.path.join(ROOT, "build/token_table.json")))
    for pid, e in P.items():
        worst = max(est_tokens(compile_prompt(M, pid, d)["text"]) for d in (["traditional", "crypto"] if e["layer"] in DOMAIN_LAYERS else [None]))
        assert table[pid]["max_total"] == worst == M["token_estimates"][pid]["max_total"], pid


def test_tool_descriptions_stay_under_300_tokens():
    for name, t in M["tools"].items():
        assert est_tokens(t["description"]) <= M["token_caps"]["tool_description"] == 300, name


# ---------------------------------------------------------------- no domain rules in shared prompts
@pytest.mark.parametrize("pid", [p for p, e in P.items() if e["layer"] != "overlay" and p != "M0"])
def test_shared_prompts_contain_no_market_specific_terms(pid):
    for dom, terms in M["domain_term_denylist"].items():
        for t in terms:
            assert not re.search(r"(?<![A-Za-z0-9])" + re.escape(str(t)) + r"(?![A-Za-z0-9])", BODY[pid], re.I), (pid, dom, t)


def test_every_domain_bound_prompt_declares_the_overlay_rule_and_is_domain_shared():
    for pid, e in P.items():
        if e["layer"] in DOMAIN_LAYERS:
            assert "DOMAIN OVERLAY" in BODY[pid] and "missing_overlay" in BODY[pid], pid
        assert e["domain"] == {"D1": "traditional", "D2": "crypto"}.get(pid, "shared")


# ---------------------------------------------------------------- tool permissions / R3 cannot be bypassed
def _holders(tool):
    return {p for p, e in P.items() if tool in e["tools"]}


def test_tool_permissions():
    assert _holders("audit_append") == {"R0", "R3"} and _holders("gate_submit") == {"R0"}
    assert _holders("request_human_approval") == {"R0", "S5"} and _holders("kb_write") == {"R1"}
    assert _holders("repo_write") <= {"M0", "M1", "M2", "M4"} and not _holders("repo_write") & set(P) - {"M0", "M1", "M2", "M4"}
    assert _holders("sandbox_run") == {"S4", "R2", "C1", "R3"}
    assert _holders("pit_query") <= {"S4", "R2", "C1", "C3"}
    assert "artifact_write" not in P["R3"]["tools"]          # R3 writes decisions only through audit_append
    assert {"gate_submit", "audit_append", "request_human_approval"}.isdisjoint(P["S4"]["tools"])
    assert {"gate_submit", "audit_append"}.isdisjoint(P["S5"]["tools"])
    assert {"sandbox_run", "pit_query", "kb_write", "kb_query"}.isdisjoint(P["R0"]["tools"])


def test_orchestrator_cannot_bypass_r3():
    a = M["artifacts"]["gate_decision"]
    assert set(a["producers"]) == {"R0", "R3"}
    r3_gates = {g for g, v in M["gates"].items() if v["owner"] == "R3"}
    assert r3_gates >= {"GATE-1", "GATE-2", "GATE-3", "GATE-4", "GATE-X2", "GATE-M"}
    assert {g for g, v in M["gates"].items() if v["owner"] == "R0"} == {"GATE-0", "GATE-X1"}
    assert M["gates"]["GATE-5"]["owner"] == "HUMAN"
    for stage, gate in ((s, g) for g, v in M["gates"].items() for s in [v["to"]] if v["to"] in ("S2", "S3", "S4", "S5")):
        assert M["gates"][gate]["owner"] == "R3", (stage, gate)                       # every stage entry past S1 is R3-guarded
    assert "cannot sign an R3-owned gate" in BODY["R0"] or "sign an R3-owned gate" in BODY["R0"]
    assert "never" in BODY["R3"] and "waivers" in BODY["R3"]


def test_s4_has_no_direct_path_to_s5():
    assert M["gates"]["GATE-4"]["from"] == "S4" and M["gates"]["GATE-4"]["to"] == "S5" and M["gates"]["GATE-4"]["owner"] == "R3"
    s5_inputs = set(P["S5"]["input_artifacts"])
    for t in s5_inputs:
        released_at = [g for g, v in M["gates"].items() if any(r.split("@")[0] == t for r in v["releases"])]
        assert released_at or M["artifacts"][t].get("public"), f"S5 reads {t}, which no gate releases"


def test_every_gate_has_an_owner_and_the_human_gate_gates_capital():
    for g, v in M["gates"].items():
        assert v["owner"] in ("R0", "R3", "HUMAN"), g
    assert M["gates"]["GATE-5"]["to"] == "DEPLOYMENT"


# ---------------------------------------------------------------- repository tree
REQUIRED = """README.md USAGE.md ARCHITECTURE.md REVIEW.md manifest.yaml meta/M0_master_architect.md meta/M1_prompt_compiler.md
meta/M2_test_harness_generator.md meta/M3_red_team_reviewer.md meta/M4_domain_adapter.md runtime/shared/R0_orchestrator.md
runtime/shared/R1_knowledge_curator.md runtime/shared/R2_data_integrity_guardian.md runtime/shared/R3_evaluation_gatekeeper.md
runtime/stages/S1_material_scout.md runtime/stages/S2_deep_study_analyst.md runtime/stages/S3_kmh_generator.md
runtime/stages/S4_experiment_backtest_engineer.md runtime/stages/S5_principle_governance_agent.md
runtime/cross_cutting/C1_falsification_critic.md runtime/cross_cutting/C2_risk_compliance_sentinel.md
runtime/cross_cutting/C3_regime_drift_monitor.md runtime/cross_cutting/C4_provenance_auditor.md
runtime/overlays/D1_traditional_markets.md runtime/overlays/D2_crypto_markets.md tests/test_manifest.yaml
tests/test_schema_validation.py tests/test_gate_rejection.py tests/test_domain_isolation.py tests/test_lookahead_bias.py
tests/test_prompt_injection.py tests/test_end_to_end_dry_run.py""".split()


def test_repository_tree_matches_the_required_output_format():
    missing = [f for f in REQUIRED if not Path(ROOT, f).exists()]
    assert not missing, missing


def test_test_manifest_lists_only_files_that_exist():
    for t in yaml.safe_load(open(Path(ROOT, "tests/test_manifest.yaml")))["tests"]:
        assert Path(ROOT, t["file"]).exists(), t["file"]


def test_build_is_up_to_date():
    from harness import build
    files, _, problems = build.build()
    assert not problems, problems
    drift = [p for p, c in files.items() if not os.path.exists(p) or open(p, encoding="utf-8").read() != c]
    assert not drift, [os.path.relpath(d, ROOT) for d in drift]


def _repo_files():
    out = []
    for dp, dn, fn in os.walk(ROOT):
        dn[:] = [d for d in dn if d not in ("__pycache__", ".pytest_cache")]
        out += [os.path.relpath(os.path.join(dp, f), ROOT).replace(os.sep, "/") for f in fn]
    return [f for f in out if not f.startswith("build/compiled/")]


def test_agent_guide_covers_every_file_check_prompt_artifact_gate_and_tool():
    g = Path(ROOT, "AGENT_INSTRUCTIONS.md").read_text(encoding="utf-8")
    missing = {"files": [f for f in _repo_files() if f"`{f}`" not in g],
               "checks": [c for c in M["checks"] if f"`{c}`" not in g], "prompts": [p for p in P if f"| {p} |" not in g],
               "artifacts": [a for a in M["artifacts"] if f"`{a}`" not in g], "gates": [x for x in M["gates"] if x not in g],
               "tools": [t for t in M["tools"] if f"`{t}`" not in g],
               "phases": [x for x in ("P0", "P1", "P2", "P3", "P4", "P5", "P6", "B0", "B1", "B2", "B3", "B4", "B5") if f"### {x}." not in g]}
    assert not any(missing.values()), {k: v for k, v in missing.items() if v}
    assert f"**{len(M['checks'])} machine-checkable checks**" in g, "the guide's check count is stale: run python harness/make_agent_guide.py"


def test_agent_guide_phases_reference_real_gates_and_prompts():
    from harness import guide_text as T
    for ph in T.PHASES:
        assert set(ph["prompts"]) <= set(P), ph["id"]
        for gid in [x for x in M["gates"] if x in ph["gate"]]:
            assert gid in M["gates"]
    covered = {g for ph in T.PHASES for g in M["gates"] if g in ph["gate"]}
    assert covered >= {"GATE-0", "GATE-1", "GATE-2", "GATE-3", "GATE-4", "GATE-5", "GATE-X1", "GATE-X2"}
