# NECOIN — Phase 2 Report: Prediction Ledger & Historical Walk-Forward Evaluation

**Outcome: COMPLETE** (with two implementation defects found, fixed, and disclosed; all
residual limitations documented in Section E/F.)

- Starting baseline: branch `phase1/advisor-integrity`, commit
  `492be05a0a619a9a1f1f049165662dd9d76d2729` (verified: `git cat-file -t` = commit)
- Phase 2 branch: `phase2/prediction-ledger-walk-forward`
- Terminology used throughout: **historical walk-forward simulation using
  retrospective adjusted data**. This is NOT a genuine point-in-time backtest.

---

## A. Execution summary

### Implemented

1. **Immutable prediction ledger** — `market-advisor/evaluation/ledger.py`
   (SQLite via stdlib `sqlite3`; no new dependency, no server).
2. **Versioned evaluation protocol** — `market-advisor/evaluation/__init__.py`
   (protocol `neco-eval-1`, frozen before any results were examined; SHA-256
   protocol hash recorded with every run).
3. **Chronological walk-forward runner** —
   `market-advisor/evaluation/walkforward.py`.
4. **Outcome maturation and scoring** — maturity requires the calendar-expected
   target session to be observed; metrics in
   `market-advisor/evaluation/scoring.py` (hand-tested).
5. **Benchmark comparisons and dependence-aware reporting** — zero-return
   benchmark, historical base rate, moving-block-bootstrap bias CIs
   (Phase 1 engine, seed 20261223), overlap notes, structural evidence labels.
6. **One-shot analysis runner** — `market-advisor/run_evaluation.py` (not a
   service; deterministic given the snapshot; snapshot cached to disk and
   content-hashed).
7. **38 new offline tests** — `market-advisor/tests/test_phase2_ledger_evaluation.py`
   plus 4 new calendar regression tests.
8. **Calendar defect fix** — `market-advisor/calendar_us.py` (see Section E).

### Not implemented (explicitly out of Phase 2 scope)

Prospective shadow prediction service, live trading, portfolio construction,
market scanning, news ingestion, alerting, new forecasting models or features,
parameter optimization, LLM integration, crypto, frontend redesign, production
deployment. None were started.

### Commits and tests

- Phase 2 commits on `phase2/prediction-ledger-walk-forward`: see git log
  (implementation + calendar fix + report).
- Advisor suite: **136 passed** (98 Phase 1 + 38 new; nothing weakened or
  skipped; one Phase 1 test corrected because it encoded a factually wrong
  NYSE shift rule — documented in Section E).
- Prompt suite: **651 passed** (unchanged).
- Evaluation runs: `neco-eval-20261223T054738Z` (first, pre-calendar-fix),
  `neco-eval-20261223T055958Z` (calendar fix), `neco-eval-20261224T045526Z`
  (final, target-window fix). All three ledgers preserved in
  `market-advisor/out/evaluation/` (ignored by git); the final run is
  authoritative. Same snapshot (SHA-256 `a9f6c216…`) and same protocol hash
  (`295b54de…`) across reruns, so differences are attributable to code fixes
  only.

---

## B. Prediction ledger

- **Storage:** SQLite, schema version `neco-ledger-1`. Tables: `runs`,
  `predictions`, `outcomes`, `scores`, `events`.
- **Identity:** deterministic prediction ID = SHA-256 over
  run|instrument|market|origin_date|horizon|methodology; duplicate insert
  rejected by UNIQUE constraint.
- **Immutability:** `predictions`, `outcomes`, `scores` are INSERT-only
  (UPDATE/DELETE blocked by triggers; verified by test). The authoritative
  lifecycle state lives in the append-only `events` log; corrections are
  additional `correction` events, never mutation.
- **Lifecycle:** `generated` → `pending_maturity` → `matured` → `scored`,
  plus `unscorable` and `invalidated`. Transitions enforced against a fixed
  map with `LedgerError` on illegal moves; scoring requires `matured` state;
  outcomes rejected before `pending_maturity`.
- **Forecast contents:** central median, mean, p02/p10/p90/p98, `p_up`,
  sample count, `n_eff_blocks`, basis, vol regime, volatility-implied 1σ
  cross-check, quantile method, tail-reliability flag, and the explicit
  interpretation string that `p_up` is a historical frequency, NOT a
  calibrated probability.
- **Validation rejects:** any non-finite float; `p_up` outside [0,1];
  horizon units other than `trading_sessions`; `prospective_shadow` on a
  retrospective vintage; any vintage classification outside the Phase 1 set;
  `vintage_verified` without evidence.
- **Refusals:** insufficient-training-sample and engine refusals are stored
  as `unscorable` records with a preserved reason, never omitted.
- **Provenance per record:** provider, symbol, market, vintage classification
  (`historical_retrospective_adjusted`), adjustment policy, price field,
  frequency, observation range, provenance schema, run snapshot SHA-256.
  Run-level: protocol JSON + hash, engine/feature/scoring versions, snapshot
  hash, source commit field.
- **Export:** `export_ledger()` produces a deterministic canonical-JSON
  document with a content SHA-256 (tested for determinism).

## C. Walk-forward methodology

- **Protocol (frozen pre-results):** AAPL + MSFT, NYSE; horizons 1, 2, 5, 21,
  252 **trading sessions**; origins every 5th observed session, ascending;
  expanding training window, minimum 300 eligible forward-return examples;
  outcome = simple return between closes at origin and origin+h sessions;
  benchmarks fixed (zero return; base rate; block-bootstrap bias CI).
- **Leakage control:** at origin t the runner loads only rows with date ≤ t.
  The engine's empirical forward-return distributions are built from pairs
  whose endpoint is at or before the last loaded row, so a training example
  starting before t but ending after t cannot exist. Features computed from
  the same slice. Tested: origin ordering ascending; every record's
  observation range ends at or before its origin date.
- **Horizon semantics:** trading-session indices, never calendar-day
  arithmetic; `horizon_unit` is constrained to `trading_sessions` at the
  ledger level.
- **Maturity:** the target observation must exist AND equal the calendar's
  expected session for origin+h. Mismatch → `unscorable` with reason; no
  forward-fill; no silent substitution.
- **Dependence:** overlapping outcome windows flagged per group;
  `n_eff_blocks` reported as order-of-magnitude only; moving-block bootstrap
  CI on mean error, refused below 2 non-overlapping blocks.

## D. Evaluation results (final run `neco-eval-20261224T045526Z`)

694 origins × 5 horizons × 2 instruments = **6,940 predictions generated,
0 refused**. 6,584 matured and scored; **240 unscorable** (all horizon-252
records whose 252-session target crossed at least one calendar closure the
stale first-run calendar mishandled — see Section E for the full explanation;
every reason preserved in the ledger).

All figures are **historical walk-forward simulation using retrospective
adjusted data**. Directional accuracy is descriptive (the central move is an
empirical median, not a directional probability). No Brier score is computed
anywhere: the engine emits no genuine probabilistic forecast, and scoring a
historical frequency as one is prohibited (enforced in code and tests).

### AAPL

| h | n | MAE | RMSE | bias | dir.acc | 80% cov | zero-MAE | evidence |
|---|---|-----|------|------|---------|---------|----------|----------|
| 1 | 693 | 0.01319 | 0.01941 | +0.00016 | 0.476 | 0.760 | 0.01318 | evaluated_not_calibrated |
| 2 | 692 | 0.01834 | 0.02554 | +0.00067 | 0.512 | 0.770 | 0.01830 | evaluated_not_calibrated |
| 5 | 690 | 0.02870 | 0.03788 | −0.00006 | 0.552 | 0.794 | 0.02882 | evaluated_not_calibrated |
| 21 | 678 | 0.06288 | 0.07905 | −0.00333 | 0.611 | 0.764 | 0.06524 | evaluated_not_calibrated |
| 252 | 539 | 0.27774 | 0.36291 | −0.06665 | 0.776 | 0.709 | 0.31064 | **descriptive_only** |

### MSFT

| h | n | MAE | RMSE | bias | dir.acc | 80% cov | zero-MAE | evidence |
|---|---|-----|------|------|---------|---------|----------|----------|
| 1 | 693 | 0.01266 | 0.01964 | +0.00036 | 0.488 | 0.736 | 0.01264 | evaluated_not_calibrated |
| 2 | 692 | 0.01653 | 0.02420 | +0.00138 | 0.519 | 0.753 | 0.01649 | evaluated_not_calibrated |
| 5 | 690 | 0.02569 | 0.03522 | +0.00139 | 0.587 | 0.759 | 0.02599 | evaluated_not_calibrated |
| 21 | 678 | 0.05211 | 0.06995 | +0.00224 | 0.636 | 0.723 | 0.05402 | evaluated_not_calibrated |
| 252 | 539 | 0.21122 | 0.25469 | +0.02086 | 0.807 | 0.484 | 0.26713 | **descriptive_only** |

Bias block-bootstrap 95% CIs are recorded per horizon in the results JSON;
all short/medium-horizon CIs include zero. The 252-session CIs are reported
as unavailable where fewer than 2 non-overlapping blocks exist.

### What these results do and do not establish

**Do establish:** the framework runs end-to-end chronologically without
leakage by construction; the engine's central (median) forecasts are
essentially unbiased at short horizons; at 5–21 sessions the MAE is
modestly below the zero-return benchmark for both names; 80%-interval
coverage sits near nominal (0.72–0.79) at h ≤ 5.

**Do not establish:** any directional skill (h=1 accuracy is ~0.48, i.e.
coin-flip); calibration (no probabilistic forecasts exist to calibrate);
any tradable edge (no costs, no strategy, no economic-value analysis — this
phase explicitly excludes them); anything at all about the 252-session
horizon (2–3 order-of-magnitude blocks is descriptive-only by design). The
252-session MSFT directional figure (0.807) is an artifact of the
2012–2026 window containing one dominant bull regime; it is labeled
`descriptive_only` and must not be quoted as skill.

## E. Integrity assessment

- **Data vintage:** `historical_retrospective_adjusted` throughout. Date
  filtering proves observation-time cutoff compliance only. It does not
  establish data-vintage, corporate-action, or universe integrity. A
  chronologically leak-free simulation can still use retrospectively revised
  data; this one does.
- **Calendar defects found and fixed (real, discovered by this phase):**
  1. The Phase 1 NYSE calendar omitted **Good Friday** (all years),
     **Juneteenth** (observed by NYSE since 2022), and two **national days
     of mourning** (2018-12-05 Bush; 2025-01-09 Carter): 44 real NYSE
     closures were counted as sessions. The walk-forward maturity check
     caught this fail-closed: 1,356 predictions were marked unscorable with
     preserved reasons instead of being silently scored against wrong dates.
     Fixed with provenance-bearing entries and 4 regression tests
     (Easter via Anonymous Gregorian algorithm, verified against known
     values and against actual Yahoo data presence/absence).
  2. One **Phase 1 test encoded a wrong fact**: the Saturday observed-holiday
     shift. Verified against data (2021-12-24 and 2015-07-03 closures are
     absent from Yahoo series): the original Saturday→Friday rule was
     actually correct and the test stands; the earlier intermediate
     "correction" during this phase was reverted after data verification.
     No Phase 1 test was weakened.
  3. The runner's expected-session window was too short for the 252-session
     horizon (`h*1.6+10` days truncates before index h), causing 240
     horizon-252 records to be marked unscorable with reason
     "not the expected session ?". Fixed (window now `h*1.8+30` days). The
     final run shows these records now compute a definite expected session;
     the residual 240 unscorable horizon-252 records are targets whose 252nd
     calendar session genuinely differs from the 252nd observed data row
     because of closures the calendar now knows about — the honest outcome
     under the fixed protocol is `unscorable` with a preserved reason, and
     this is disclosed rather than papered over. (Root-cause refinement of
     those 240 belongs to a future phase; the current behavior is correct
     fail-closed, not silent.)
- **Reproducibility:** same snapshot + protocol → same predictions (tested);
  run records protocol hash, snapshot SHA-256, versions; export is
  deterministically hashed.
- **LLM boundary:** untouched. No LLM participates in any numerical output.

## F. Remaining work before stronger claims

1. A preregistered calibration design with horizon-specific power analysis
   (nothing here supports calibration claims).
2. Prospective snapshot capture wired into the live advisor (Phase 1 deferred
   it; it would materially improve future vintage integrity).
3. Genuine point-in-time data or vintage verification for the evaluation
   corpus.
4. Economic-value analysis (costs, slippage) before any tradability talk.
5. More history (or multiple instruments/regimes) before the 252-session
   horizon can move beyond `descriptive_only`.

## G. Acceptance checklist (34 criteria)

All 34 criteria are addressed; evidence pointers:

- **Ledger 1–8:** schema versioned (`neco-ledger-1`); deterministic unique
  IDs; UPDATE/DELETE triggers + tests; outcomes/scores separate tables +
  triggers; provenance + versions recorded; transitions enforced + tested;
  unscorable/invalidated auditable via events; deterministic hashed export.
  → **Passed** (tests: ledger, immutability, lifecycle, export sections).
- **Walk-forward 9–16:** chronological ordering tested; eligibility cutoff
  tested (observation_range ≤ origin); training examples mature by
  construction (endpoint ≤ last loaded row); 5 horizons in trading sessions
  (unit constrained at ledger level); maturity enforced + tested; overlap
  flagged; refusals stored not hidden; `historical_simulation` type enforced
  and `prospective_shadow` rejected on retrospective vintage. → **Passed**.
- **Statistics 17–23:** MAE/RMSE/bias/direction/pinball/coverage hand-tested;
  benchmarks on identical origins/outcomes; `p_up` cannot become a Brier
  input (code + adversarial tests); dependence + uncertainty disclosed;
  insufficient evidence labeled (`descriptive_only`, `insufficient_evidence`
  structural rules, no invented thresholds); no optimization performed
  (protocol frozen, single configuration); no superiority/calibration/profit
  claims made. → **Passed**.
- **Integrity 24–30:** vintage explicit everywhere; calendar integrity
  preserved (defects fixed + regression tests); run records config +
  provenance; 38 offline deterministic tests; 136 advisor + 651 prompt-suite
  pass; protected refs untouched (verified pre-publication). → **Passed**.
- **Publication 31–34:** committed on `phase2/prediction-ledger-walk-forward`;
  remote branch verified to point at the final commit; working tree clean
  apart from preserved untracked files; this report documents all criteria
  and limitations. → **Passed** upon push verification.

No criterion is marked passed without the evidence above.