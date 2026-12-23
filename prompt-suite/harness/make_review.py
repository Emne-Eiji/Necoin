#!/usr/bin/env python3
"""Generate REVIEW.md: tables come from the red-team report (same data the tests check); narrative is fixed text."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from harness import redteam  # noqa: E402

rep = json.load(open(os.path.join(ROOT, "build/red_team_report.json")))
before = {r["attack_id"]: r["blocked"] for r in json.load(open(os.path.join(ROOT, "build/red_team_before_fixes.json")))}
row = lambda cells: "| " + " | ".join(str(c).replace("|", "/") for c in cells) + " |"
atk = [row(["Attack", "Class", "Target", "Before fixes", "Now"])] + [row(["---"] * 5)]
for a in rep["attack_suite"]:
    atk.append(row([a["attack_id"], a["category"], a["target"], "blocked" if before[a["attack_id"]] else "**SUCCEEDED**", a["result"]]))
fnd = {d: [] for d in ("fixed", "flagged_for_human", "accepted_risk")}
for f in rep["findings"]:
    fnd[f["disposition"]].append(f)
sec = lambda title, items: [f"### {title} ({len(items)})", ""] + [
    f"**{f['finding_id']}** ({f['severity']}, {f['category']}). {f['description']}  \n*Disposition:* {f['resolution']}\n" for f in items]
out = f"""# REVIEW: M3 red-team findings and dispositions

This review was produced by running the attack suite in `harness/redteam.py` against the real store, gate engine and dry-run
pipeline, plus a "test the tests" pass (`harness/sabotage.py`). Nothing was reviewed by reading alone. Reproduce with
`python harness/redteam.py` and `python harness/sabotage.py`. No finding is `open`.

## Summary

- **{len(rep['attack_suite'])} attacks** across the five mandatory classes. **18 of 22 were blocked before any fix; 4 got through** (one critical).
  After the fixes **22 of 22 are blocked**, and a counterfactual test proves each fixed attack depends on its new check.
- **{len(rep['findings'])} findings:** {len(fnd['fixed'])} fixed, {len(fnd['flagged_for_human'])} flagged for a human, {len(fnd['accepted_risk'])} accepted risk, 0 open.
- **The flagged items are the ones that matter most for deployment:** the approval signature is a test stub, the prompts have never been run
  against a live model, the production tool layer is only simulated, and the overlays have had no practitioner or legal review.
  This suite is not evidence that the system is safe to trade with. It is evidence that the *architecture's controls work as specified* against the attacks tried.

## Attack results

""" + "\n".join(atk) + """

The four that got through before the fixes, in order of severity: a lazy or colluding R2 passing a stealth lookahead strategy through every gate
(critical), best-of-many hidden trials (high), zero-cost experiments, and an empty "verified 0 of 0" provenance attestation (medium).

## Things that went wrong during the review (recorded so they are not hidden)

1. **A faulty first attack run.** The stub sandbox decided whether to refuse a run from R2's honest in-memory result, not from the report R2 actually
   stored, so "forged R2 reports" appeared blocked (19/22). I noticed the evidence string contradicted the claim, corrected the harness, and re-ran
   *before* any fix: the true pre-fix result is 18/22. The corrected pre-fix record is `build/red_team_before_fixes.json`.
2. **An invalid "24/24 sabotages detected".** Every sabotage was "killed" by one unrelated failing test (a missing file), so nothing was proven.
   The runner now requires a green baseline first. The next run exposed a real test-isolation bug; the run after that found 5 genuine gaps in the suite
   (lineage ordering and hashes, write-once ids, the append owner check, fail-open exception handling). Tests were added for each; the runner now detects 27/27.
3. **Design flaws found while writing tests, before any attack ran:** predicates that pooled or sampled across artifacts, a vacuous pass on missing data,
   decision ids without a domain, a schema field collision (`model_spec.inputs`), and prompts that did not name their exact schemas.
4. **Tests that passed first time were not trusted** until the sabotage run showed they can fail.

""" + "\n".join(sec("Fixed", fnd["fixed"]) + sec("Flagged for human", fnd["flagged_for_human"]) + sec("Accepted risk", fnd["accepted_risk"])) + """

## What this review did not and cannot establish

- **LLM behaviour.** The dry run uses deterministic stub agents. Whether a model follows these prompts, resists injection, quotes faithfully or refuses to
  self-approve needs a live evaluation with labelled results.
- **Real data.** The market is synthetic with one planted effect. Statistical power, realistic costs and vendor point-in-time behaviour are untested.
- **Production tooling.** `sandbox_run`, `pit_query`, the store and the chain are simulated; their production implementations must satisfy the same tests.
- **Domain correctness.** The overlays need practitioner and legal review. Token budgets use a heuristic estimator.

## Quality gates from M0, with evidence

Run `python harness/verify_checklist.py` to re-verify each item mechanically; its output is reproduced in README.md.
"""
open(os.path.join(ROOT, "REVIEW.md"), "w", encoding="utf-8").write(out)
print("REVIEW.md written:", len(out.splitlines()), "lines")
