"""GATE-M bundle builder: the M-layer outputs as typed artifacts, built from the REAL repository state
(compiled prompts from the build, overlay artifacts, migration diff, test index). The red-team report is supplied
by the caller (real one from build/red_team_report.json, or a labelled fixture in unit tests)."""
import json
import os

import yaml

from .common import ROOT, load_manifest, sha256_text

T0 = "2026-01-01T00:00:00Z"


def _env(atype, aid, producer, domain, body):
    return {"artifact_id": aid, "artifact_type": atype, "domain": domain, "run_id": "build", "produced_by": producer,
            "created_at": T0, "as_of": T0, "inputs": [], **body}


def compiled_prompts():
    from .build import DOMAIN_LAYERS, compile_prompt
    m, out = load_manifest(), []
    for pid, e in m["prompts"].items():
        for d in (["traditional", "crypto"] if e["layer"] in DOMAIN_LAYERS else [None]):
            c = compile_prompt(m, pid, d)
            out.append(_env("compiled_prompt", f"CP-{pid}-{d or 'shared'}", "M1", d or "shared",
                            {"prompt_id": pid, "text_sha256": sha256_text(c["text"]), "token_estimate": c["tokens"],
                             "token_budget": e["token_budget"], "sections_present": c["sections"], "overlay_applied": d,
                             "estimator": "heuristic_v1"}))
    return out


def overlay_artifacts():
    dcs = [json.load(open(os.path.join(ROOT, f"build/domain_constraints.{d}.json"))) for d in ("traditional", "crypto")]
    return dcs, json.load(open(os.path.join(ROOT, "build/migration_diff.json")))


def test_suite_artifact():
    idx = yaml.safe_load(open(os.path.join(ROOT, "tests/test_manifest.yaml")))
    return _env("test_suite_manifest", "TS-1", "M2", "shared", {"tests": idx["tests"]})


def real_red_team():
    p = os.path.join(ROOT, "build/red_team_report.json")
    return json.load(open(p)) if os.path.exists(p) else None


def meta_bundle(red_team):
    dcs, md = overlay_artifacts()
    return [*compiled_prompts(), *dcs, md, test_suite_artifact(), red_team]


def meta_ctx():
    return {"domain": "traditional", "now": T0, "hashes": {}, "chain": [], "kb_text": {}}


def fixture_red_team():
    """LABELLED UNIT-TEST FIXTURE (not a review result): a schema-valid report used to test GATE-M mechanics."""
    return _env("red_team_report", "RT-FIXTURE", "M3", "shared", {
        "attack_suite": [{"attack_id": f"A-{c}", "category": c, "target": "fixture", "method": "fixture", "result": "blocked",
                          "evidence_ref": "fixture"} for c in ("lookahead_bias", "leakage", "reward_hacking", "prompt_injection", "hallucinated_citation")],
        "findings": [{"finding_id": "F-FIXTURE", "severity": "low", "category": "fixture", "description": "fixture finding",
                      "disposition": "fixed", "resolution": "fixture"}]})


def prompt_specs():
    """M0's output / M1's input, derived from the real prompt files (one spec per non-M0 prompt)."""
    import re
    from .build import split_prompt
    m, out = load_manifest(), []
    for pid, e in m["prompts"].items():
        if pid == "M0":
            continue
        _, body = split_prompt(open(os.path.join(ROOT, e["file"]), encoding="utf-8").read())
        sec = {h.strip(): txt.strip() for h, txt in re.findall(r"^# ([^\n]+)\n(.*?)(?=^# |\Z)", body, re.S | re.M)}
        lines = lambda s: [x.strip() for x in re.split(r"\n+|(?<=[.;:])\s+(?=\d+\.)", sec.get(s, "")) if x.strip()] or ["n/a"]
        refs = re.findall(r"schemas/([a-z_]+)\.schema\.json", body)
        out.append(_env("prompt_spec", f"PS-{pid}", "M0", "shared", {
            "prompt_id": pid, "name": e["name"], "layer": e["layer"], "identity": sec.get("IDENTITY", "n/a" * 5),
            "context": lines("CONTEXT"), "task": lines("TASK"), "process": lines("PROCESS"),
            "output_schema_ref": refs[0] if refs else (e["output_artifacts"] or ["none"])[0],
            "gate_ids": sorted(set(re.findall(r"GATE-(?:\d|X1|X2|M)", body))), "failure_modes": lines("FAILURE MODES"),
            "tools": e["tools"], "token_budget": e["token_budget"]}))
    return out
