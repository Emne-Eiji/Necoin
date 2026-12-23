# NECOIN Phase 1 — Advisor Integrity Foundations Report

Date: 2026-12-22/23
Assignment: NECOIN PHASE 1 — ADVISOR INTEGRITY FOUNDATIONS
Status: **COMPLETE**

## A. Executive outcome

Phase 1 is complete. The advisor now has a deterministic, offline automated
test suite (98 tests), typed data provenance with explicit vintage
classification, NYSE calendar validation with the Hurricane Sandy regression,
and dependence-aware statistical reporting (effective sample size, block
bootstrap, interpolated quantiles with tail-sufficiency flags). The LLM
numerical boundary is intact and protected by tests. No prohibited roadmap
work was performed.

## B. Baseline

- Starting commit: `02df035f802909b09f6eb9fd8f13e00e77c659d1` (Phase 0 baseline, `main`)
- Phase 1 branch: `phase1/advisor-integrity` (created from the baseline)
- Final commit: see Section I (recorded after commit)
- Changed tracked files: `market-advisor/advisory.py`, `market-advisor/data.py`,
  `market-advisor/engine.py`, `market-advisor/server.py` (234 insertions, 14 deletions)
- New files: `market-advisor/calendar_us.py`, `market-advisor/calendar_validate.py`,
  `market-advisor/provenance.py`, `market-advisor/PHASE_1_INTEGRITY.md`,
  `market-advisor/tests/` (conftest + 6 test modules)
- Scope: advisor integrity only. No new forecasting strategies, principles,
  calibration gates, ledger, surveillance, news, alerts, crypto, or live LLM.

## C. Test coverage

- Framework: pytest 9.2.0 (already used by prompt-suite; no new dependencies)
- Count: **98 tests, all passing**, in `market-advisor/tests/`
- Command: `python -m pytest market-advisor/tests -q` from the repository root
- Categories:
  - `test_data_ingestion.py` (17): valid/malformed/empty payloads, missing
    fields, wrong structure, insufficient history, provider failure,
    NaN/inf/non-positive/non-numeric values, duplicate dates, unsorted
    input, as_of exclusion with boundary inclusion, ticker normalization,
    provenance attachment, calendar report on fetch, Sandy non-flagging
  - `test_calendar.py` (15): weekends, normal sessions, July 4 observation,
    Christmas weekend shift, Thanksgiving, day-after-Thanksgiving rule,
    unsupported markets return None, Sandy closure recognition (2 tests +
    provenance check), mid-series missing detection, duplicates, unsorted,
    non-session observations, edge classification, empty report, clean week,
    multi-day closure (Thanksgiving 2020)
  - `test_features.py` (14): std sample formula, small-sample std, exact
    log-returns, geometric-series volatility/momentum exactness, uptrend and
    zero drawdown, insufficient-history None fields, regime high/low/unknown,
    truncation consistency (no future leakage), last-date correctness
  - `test_engine.py` (17): all 5 horizons present, explicit horizon_unit,
    exact forward returns on geometric series, hand-computed endpoint case,
    sample-count upper bounds, quantile interpolation values, single-element
    quantile, quantile method reporting, tails_reliable flag, effective
    sample size, n_eff_blocks per horizon, overlap note presence, regime
    conditioning, direction confidence cap, bootstrap determinism/refusal/
    empty/time-order, insufficient-history refusal
  - `test_provenance.py` (12): valid record, invalid vintage rejected,
    negative rows rejected, vintage_verified evidence requirement (both
    directions), four standing limitations, never-verified for Yahoo,
    snapshot determinism, content-hash change detection, snapshot fields,
    empty rows, missing-field validation
  - `test_advisory_api.py` (13 + 10 helpers): principle schema and unique ids,
    vintage label in rendered advisory, overlap/P(up) language, absent/present
    live context, stale warning, calendar warning surfaced, evidence payload
    fields, JSON finiteness (no NaN/Infinity), no credentials in status
    payload, system-prompt number prohibition, synthesis prompt marks engine
    numbers as the only allowed numbers, hostile model text quarantined in
    `synthesis` and never merged into evidence, LLMError propagation
- Network independence: all provider calls monkeypatched with deterministic
  fixtures; no live Yahoo, no credentials, no system-date reliance
- Reproducibility: verified by running the suite twice (identical results)
  and from a different working directory (identical results)
- Untested areas (honest list): real Yahoo response shapes beyond the v8
  chart schema; multi-exchange calendars (out of scope by design); HTTP-level
  handler tests for every endpoint branch (the status/evidence branches were
  tested at the payload-construction level); `make_presentation.py` chart
  rendering; `make_knowledge.py` end-to-end regeneration; `run_advisor.py`
  CLI argument handling; web UI behavior.

### Defect found and fixed by the tests

`server.synthesis_prompt` contained a dict-construction bug
(`{p_2: p_2['id'], ...}` — unhashable key) that would raise `TypeError` on
any live synthesis call with a populated knowledge store. Fixed to
`{'id': p_2['id'], 'name': p_2['name']}`; regression test added. This is a
confirmed defect resolved in Phase 1, directly related to the B6 serialization
objective.

## D. Data-vintage integrity

- Implemented: typed provenance record (`provenance.py`, schema
  `neco-prov-1`) attached to every fetch result and to the API evidence
  payload: provider, symbol, retrieval timestamp, requested/actual date
  range, row count, frequency, price field, adjustment policy, currency,
  payload SHA-256, vintage classification, known limitations.
- Vintage classifications: `historical_retrospective_adjusted` (what Yahoo
  data is), `prospective_snapshot` (system-captured), `vintage_verified`
  (refused without an explicit `vintage_evidence` field; never assigned to
  Yahoo data).
- Provider limitations: the four standing limitations (vintage, corporate
  action, universe, provider revision) travel in every record and are
  rendered in the advisory document.
- Retrospective labeling: the advisory now prints
  "Data vintage: historical_retrospective_adjusted — retrospective provider
  pull. The date filter proves observation-time integrity only…". The API
  payload carries `vintage_classification` and `provenance` at top level.
- Prospective snapshots: `provenance.snapshot_record()` produces a
  deterministic, content-hashed, immutable envelope (`neco-snapshot-1`).
  Mechanism implemented and tested; automated capture wiring is future work.
- Corporate-action handling: documented, unchanged. The `close` field is
  provider-retrospectively-adjusted; this is now labeled, not hidden. A full
  point-in-time corporate-action treatment requires an external source and
  remains unresolved (deferred).
- Universe integrity: documented as unresolved; no historical-universe
  reconstruction was built (prohibited in Phase 1).

## E. Calendar integrity

- Calendar source: hand-encoded NYSE regular-session rules in
  `calendar_us.py`, with the official NYSE Hurricane Sandy closure
  (2012-10-29/30, notice of 2012-10-26) and the 9/11/2001 closures as
  provenance-bearing extraordinary closures. No external calendar dependency
  was added (stdlib-only constraint preserved; rules are small, tested, and
  documented).
- Supported markets: NYSE only. `calendar_for()` returns None for anything
  else; callers fail closed instead of substituting.
- Gap classifications: expected_closure / missing_session (edge vs
  mid-series) / non_session_observation / duplicate_session / unsorted —
  all machine-readable in `classify_sessions()`.
- Sandy regression: PASSED. 2012-10-29 and 2012-10-30 are recognized
  closures and never appear as missing data, both in unit tests and in the
  end-to-end fetch test.
- Other calendar tests: all 15 pass (holidays, observations, weekend shifts,
  multi-day closures, duplicates, non-session observations, edge handling).
- Remaining limitations: the calendar covers regular sessions only (no
  half-days/early closes); historical calendar changes before 2010 are not
  encoded; a future multi-exchange expansion needs per-market calendars.

## F. Statistical integrity

- Overlap analysis: every horizon's forward windows are dependent; the
  engine now states this per horizon (`overlap_note`) and reports
  `n_eff_blocks = samples // h` as the non-overlapping-equivalent count,
  explicitly labeled order-of-magnitude.
- Effective sample size method: non-overlapping block count with documented
  assumptions (iid-daily-returns baseline; clustering makes true dependence
  at least this strong). Not presented as exact.
- Block bootstrap: moving-block bootstrap (Politis & Romano 1994), block
  length = horizon, seed-controlled, deterministic, refuses intervals for
  samples shorter than two blocks. Documented as quantifying sampling
  uncertainty only.
- Quantile method: linear interpolation (type-7 equivalent), replacing the
  single-observation integer index. Reported per distribution as
  `quantile_method`; `tails_reliable` flag (n >= 200) marks P2/P98
  sufficiency. No universal minimum-sample threshold invented.
- Reporting separation: raw `samples`, `n_eff_blocks`, method, and
  interpretation are distinct fields. P(up) carries
  `p_up_interpretation: "empirical historical frequency … NOT a calibrated
  forecast probability"`. No calibration claims, no arbitrary thresholds.

## G. LLM boundary

The deterministic engine owns all numbers. Tests enforce: the system prompt
forbids number creation and capital authorization; the synthesis prompt marks
engine output as "the ONLY numbers you may use"; a hostile model response is
quarantined in the `synthesis` field and cannot alter the evidence payload
(asserted by equality of engine output before/after a mocked malicious
response); no API key or credential appears in status/evidence payloads; all
serialized floats are finite. No live model was integrated.

## H. Regression and verification

- `python -m pytest market-advisor/tests -q` → 98 passed (run twice, plus
  once from a different cwd: identical)
- `python -m pytest prompt-suite/tests -q` → all passed (651 tests, exit 0;
  run after the Phase 1 changes: no regressions)
- Tests do not modify production data: `git status` after execution shows no
  changes outside the intentional Phase 1 files
- Environment: Python 3.12.10, Windows, pytest 9.2.0

## I. Git and publication

- Local branch: `phase1/advisor-integrity` from `02df035`
- Commit: `8460b2d7058f43de0cf33670f690b3928af6939c`
  ("feat(market-advisor): Phase 1 advisor integrity foundations",
  16 files, +2,220/−14)
- Remote branch: `origin/phase1/advisor-integrity` at the same hash
  (pushed without force; no PR created)
- Protected refs verified unchanged after push:
  `baseline/local-project` at `02df035f802909b09f6eb9fd8f13e00e77c659d1`,
  `review/necoin-audit-roadmap` at `c0b08266fd07c527433e02a12f75f6898a658a3b`
- Phase 0 governance files and the original audit manifest remain untracked
  and untouched

## J. Remaining risks

Resolved defects:
- `server.synthesis_prompt` dict-key crash (fixed + regression test)
- Coarse quantile estimator (replaced, documented)
- Raw sample counts presented without dependence context (now reported with
  n_eff_blocks and overlap notes)

Methodological limitations (open, by design):
- Data-vintage, corporate-action, and universe integrity remain unresolved;
  Yahoo data cannot establish them
- No matured-outcome evaluation exists; calibration remains untested and no
  thresholds were set
- n_eff_blocks is an order-of-magnitude statement, not a confidence measure
- Calendar covers NYSE regular sessions only

Deferred architecture work:
- Automated prospective snapshot capture pipeline
- Historical-universe reconstruction (survivorship)
- Multi-exchange calendar support

Future roadmap requirements (not Phase 1):
- Prediction ledger, walk-forward evaluation, horizon-specific power
  analysis for calibration gates (all require separate authorization)