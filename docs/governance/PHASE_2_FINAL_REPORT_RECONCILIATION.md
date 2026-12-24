# NECOIN Phase 2 — Final Report Reconciliation Addendum

**Date:** 2026-12-24 · **Scope:** read-only verification of published
evaluation results; no source, methodology, record, configuration, or commit
changes. This addendum corrects and qualifies
`PHASE_2_PREDICTION_LEDGER_WALK_FORWARD_REPORT.md` (commit `c210d23`);
that document and all protected refs are unchanged.

Authoritative artifacts (unchanged, read-only inspection):
ledger `market-advisor/out/evaluation/ledger_neco-eval-20261224T045526Z.sqlite`
and results JSON `evaluation_neco-eval-20261224T045526Z.json`
(export SHA-256 `47234d2f…`-series run; protocol hash `295b54de…`;
snapshot `a9f6c216…`).

---

## 1. Prediction count reconciliation (verified from the ledger)

Current lifecycle state per prediction, derived from the append-only
`events` log (last `state_change` per prediction; insert-time `unscorable`
rows otherwise), queried directly:

| Current state | Count |
|---|---|
| generated (transient insert state, never terminal) | 0 |
| pending_maturity | **116** |
| matured | **6,574** |
| scored | **10** |
| unscorable | **240** |
| invalidated | **0** |
| refused (insert-time; `refusal_reason` set) | **0** |
| **Total** | **6,940** ✓ |

**The 116 unexplained records are `pending_maturity`, not missing.** They
are predictions whose target session lies beyond the last observation in the
cached snapshot (origins near the data end, longest horizons last). They are
correctly retained as open obligations, not failures. Cross-checks:
`outcomes` = 6,584 = 6,574 matured + 10 scored; events log
`outcome_available` = 6,584; `unscorable` events = 240. The categories are
mutually exclusive and sum exactly to 6,940.

**Terminology correction to the main report.** "Scored: 6,584" in the
published report counts *scored outcomes* (each (instrument, horizon) group
is scored once and attached to the group-head prediction; remaining members
carry a `correction` event linking them to the group score). The `scored`
*lifecycle state* count is 10 (one head per instrument × horizon group);
the other 6,574 group members sit in `matured` with their score linked by
correction events. Both readings are ledger-true; the addendum records both
to prevent double-counting confusion. No scores are duplicated: the `scores`
table has exactly 10 rows, one per group, enforced by its UNIQUE constraint.

### By instrument and horizon

| Instrument | h | pending_maturity | matured | scored | unscorable | total |
|---|---|---|---|---|---|---|
| AAPL | 1 | 1 | 692 | 1 | 0 | 694 |
| AAPL | 2 | 1 | 691 | 1 | 1 | 694 |
| AAPL | 5 | 1 | 689 | 1 | 3 | 694 |
| AAPL | 21 | 4 | 677 | 1 | 12 | 694 |
| AAPL | 252 | 51 | 538 | 1 | 104 | 694 |
| MSFT | 1 | 1 | 692 | 1 | 0 | 694 |
| MSFT | 2 | 1 | 691 | 1 | 1 | 694 |
| MSFT | 5 | 1 | 689 | 1 | 3 | 694 |
| MSFT | 21 | 4 | 677 | 1 | 12 | 694 |
| MSFT | 252 | 51 | 538 | 1 | 104 | 694 |
| **Total** | | **116** | **6,574** | **10** | **240** | **6,940** |

The 240 unscorable records span horizons 2 (1+1), 5 (3+3), 21 (12+12) and
252 (104+104); every one carries a preserved reason of the form "target
observation … is not the expected session …" — the 252nd calendar session
from the origin differs from the 252nd observed data row because of
exchange closures within the outcome window. The fail-closed design
preserved each with its reason instead of scoring against the wrong date.

## 2. Two-session horizon results (recovered from the ledger scores table)

The main report's Section D table omitted the horizon-2 row; the results
were computed and stored. Verified from the `scores` table:

### AAPL, h = 2
- Generated 694 · matured outcomes 692 · scored (group) 1 · unscorable 1 ·
  pending maturity 1
- MAE **0.018341** vs zero-return benchmark MAE **0.018301** (benchmark
  marginally better)
- RMSE 0.025539 · bias **+0.000667** (block-bootstrap 95% CI
  [−0.001235, +0.002466], includes zero)
- Directional accuracy 0.5116 (descriptive)
- 80% interval coverage 0.7702 · base-rate up share 0.5159
- Dependence: 692 raw overlapping 2-session windows;
  `n_eff_blocks` = 346, order-of-magnitude only
- Evidence: **evaluated_not_calibrated**

### MSFT, h = 2
- Generated 694 · matured outcomes 692 · scored (group) 1 · unscorable 1 ·
  pending maturity 1
- MAE **0.016531** vs zero-return benchmark MAE **0.016494** (benchmark
  marginally better)
- RMSE 0.024197 · bias **+0.001382** (95% CI [−0.000572, +0.003277],
  includes zero)
- Directional accuracy 0.5188 (descriptive)
- 80% interval coverage 0.7529 · base-rate up share 0.5173
- Dependence: 692 raw overlapping 2-session windows; `n_eff_blocks` = 346,
  order-of-magnitude only
- Evidence: **evaluated_not_calibrated**

**Qualification:** at h=2 the central-median forecast does NOT beat the
zero-return benchmark on MAE for either instrument (the gap is ~0.04 bp,
well inside the bias CIs). The "modest MAE edge at 5–21 sessions" statement
in the main report stands (h=5 and h=21 both beat their benchmarks for both
names), but h=2 must not be described as an edge.

## 3. Long-horizon (252-session) qualification (unchanged, confirmed)

Verified from the scores table: AAPL h=252 n_raw = 539,
`n_eff_blocks` = **2**; MSFT h=252 n_raw = 539, `n_eff_blocks` = **2**.
Five hundred thirty-nine overlapping annual windows across roughly 14 years
contain, at most, two independent year-scale episodes. The
`descriptive_only` classification is structurally correct and is NOT
upgraded by this addendum. The block-bootstrap bias CI reported in the main
report for h=252 ([−0.180, +0.075] AAPL; [−0.085, +0.115] MSFT) rests on two
blocks and must not be read as a reliable interval.

## 4. Corrections and qualifications issued by this addendum

1. The Section D table in the main report omits the horizon-2 row (results
   existed and are reproduced above; omission was a presentation error in
   the report, not a data gap).
2. "Scored: 6,584" is a scored-outcome count; the ledger's `scored` state
   count is 10 group-head predictions. Both figures are given above.
3. Horizon 2 shows no MAE edge over zero-return and must not be described
   as an improvement over the benchmark.
4. All other published figures (counts, per-horizon metrics for h=1/5/21/252,
   evidence classifications, vintage labels, protected-ref status) were
   re-verified against the ledger and results JSON and stand.

**Scope confirmation:** no source code, evaluation methodology, prediction
records, configuration, or existing commits were modified. No evaluation
rerun. No Phase 3 or other-phase work performed.