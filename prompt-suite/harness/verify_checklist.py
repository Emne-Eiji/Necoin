#!/usr/bin/env python3
"""Mechanically verify the ten quality gates from M0 ('QUALITY GATES FOR YOUR OWN OUTPUT'). Exit 1 if any fails.
  python harness/verify_checklist.py          items 1-8 and 10 (fast)
  python harness/verify_checklist.py --full   also item 9: run the single test command
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from harness.build import build, split_prompt  # noqa: E402
from harness.common import est_tokens, load_manifest  # noqa: E402
from harness.mutations import mutated_evaluation  # noqa: E402
from harness.pipeline import Pipeline  # noqa: E402

M = load_manifest()
P = M["prompts"]


def pytest_k(expr, *files):
    r = subprocess.run([sys.executable, "-m", "pytest", *files, "-k", expr, "-p", "no:cacheprovider"], cwd=ROOT, capture_output=True, text=True)
    return r.returncode == 0, (r.stdout.strip().splitlines() or [""])[-1]


def main(full):
    res = []
    head = ["id", "name", "layer", "domain", "depends_on", "tools", "input_artifacts", "output_artifacts", "gate_criteria", "token_budget"]
    bad = []
    for pid, e in P.items():
        txt = open(os.path.join(ROOT, e["file"]), encoding="utf-8").read()
        hdr, body = split_prompt(txt)
        if not hdr or any(k not in hdr for k in head):
            bad.append(pid)
        secs = [s for s in M["required_sections"] if (e.get("section_map", {}).get(s) in body if pid == "M0" else re.search(rf"^# {s}\s*$", body, re.M))]
        if len(secs) != 7:
            bad.append(pid)
    res.append((1, "All 20 prompts exist with the required header and 5-layer body", len(P) == 20 and not bad, f"{len(P)} files; defects: {bad or 'none'}"))
    ok = all(set(e["depends_on"]) <= set(P) for e in P.values())
    res.append((2, "Every dependency in manifest.yaml resolves to an existing prompt", ok, f"{sum(len(e['depends_on']) for e in P.values())} edges"))
    sch = all(os.path.exists(os.path.join(ROOT, "schemas", f"{a}.schema.json")) for a in M["artifacts"])
    ok3, t3 = pytest_k("real_examples_validate or required_field", "tests/test_schema_validation.py")
    res.append((3, "Every artifact has a JSON Schema and a validation test", sch and ok3, f"{len(M['artifacts'])} schemas; {t3}"))
    survivors, n = [], 0
    for dom in ("traditional", "crypto"):
        run = Pipeline(dom, "clean").run()
        for cid, ch in M["checks"].items():
            if ch["g"] in run.gate_inputs:
                n += 1
                if mutated_evaluation(cid, *run.gate_inputs[ch["g"]])[0]["status"] == "pass":
                    survivors.append((dom, cid))
    from harness.meta import fixture_red_team, meta_bundle, meta_ctx
    for cid, ch in M["checks"].items():
        if ch["g"] == "GATE-M":
            n += 1
            if mutated_evaluation(cid, meta_bundle(fixture_red_team()), meta_ctx())[0]["status"] == "pass":
                survivors.append(("meta", cid))
    res.append((4, "Every gate has a rejection test", not survivors, f"{len(M['checks'])} checks, {n} mutation runs, survivors: {survivors or 'none'}"))
    _, table, problems = build()
    hits = [k for k, v in table.items() if v.get("domain_term_hits")]
    res.append((5, "No shared prompt contains a domain-specific rule (heuristic denylist)", not hits and not problems, f"term hits: {hits or 'none'}; manual review still required (REVIEW.md)"))
    ok6, t6 = pytest_k("orchestrator_cannot_bypass or r0_cannot_sign or ledger_that_dispatches", "tests/test_architecture_invariants.py", "tests/test_end_to_end_dry_run.py")
    res.append((6, "The orchestrator cannot bypass R3", ok6, t6))
    ok7, t7 = pytest_k("no_direct_path or s5_cannot_read or s4_cannot_write", "tests/test_architecture_invariants.py", "tests/test_end_to_end_dry_run.py")
    res.append((7, "S4 cannot promote to S5 without R3's gate", ok7, t7))
    ok8, t8 = pytest_k("c1_has_independent", "tests/test_end_to_end_dry_run.py")
    res.append((8, "C1 has independent access to the hypothesis and the test results", ok8, t8))
    if full:
        r = subprocess.run(["make", "test"], cwd=ROOT, capture_output=True, text=True)
        res.append((9, "The test harness runs with a single command (make test)", r.returncode == 0, (r.stdout.strip().splitlines() or [""])[-1]))
    else:
        res.append((9, "The test harness runs with a single command (make test)", None, "not run here; use --full"))
    over = [k for k, v in table.items() if v.get("status") != "ok"]
    res.append((10, "Token budgets are reported per prompt", not over and os.path.exists(os.path.join(ROOT, "build/token_table.json")),
                f"build/token_table.json + ARCHITECTURE.md; over budget: {over or 'none'}"))
    for i, name, ok, ev in res:
        print(f"[{'PASS' if ok else ('----' if ok is None else 'FAIL')}] {i:2d}. {name}\n         {ev}")
    return 0 if all(ok in (True, None) for _, _, ok, _ in res) else 1


if __name__ == "__main__":
    sys.exit(main("--full" in sys.argv))
