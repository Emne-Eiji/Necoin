# NECOIN METHODOLOGICAL ADDENDUM (Rev. 2) — documentation review corrections
**Date:** 2026-12-22 · Supersedes specific passages of the Assignment 001 deliverables as marked.
**Basis:** independent owner review of commit `310e9a7`. This revision is documentation-only: **no application, prompt-suite, configuration, dependency, dataset, or runtime file was changed; no implementation or remediation was started; the original audit baseline and findings remain identifiable in git history.**

This addendum records every substantive correction and reconciles the document set. Where the original reports said X and this addendum says Y, the original text remains in the repository as the historical audit record; this addendum and the marked inline edits govern current interpretation.

---

## C-1 · Severity reconciliation (assignment §3.1)

The severity addendum (agreed with the reviewer) supersedes the original G-01…G-08 labels. Reconciled table, now authoritative across all documents:

| Gap | Current severity | Note |
|---|---|---|
| G-01 No version control | **High** | Downgraded from original Critical: weakens change control/recovery but does not invalidate forecasting mathematics. |
| G-02 No out-of-sample validation | **Critical** | Unchanged. |
| G-03 Zero market-advisor tests | **Critical** | Unchanged. |
| G-04 Data vintage unpinned | **High** | Downgraded: no look-ahead demonstrated (see C-3); retained as a required control. |
| G-05 Overlapping windows | **High** | Unchanged. |
| G-06 Uncalibrated probabilities | **High** | Unchanged. |
| G-07 LLM output not validated | **High** | Unchanged; boundary strengthened per C-5. |
| G-08 Unauthenticated local API | **High — elevated** | **Critical before any deployment beyond loopback, or upon established credential exposure.** |

**Recalculated rollups.** Original register (15 defects + 4 assumptions + 1 recommendation = 20 findings) and report §7 stated "3 Critical · 5 High". Corrected rollup under the agreed table:

- Confirmed defects (15): **2 Critical** (G-02, G-03) · **8 High** (G-01, G-04, G-05, G-06, G-07, G-08, plus G-13 reclassified High, see C-8) · 4 Medium (G-09, G-10, G-11, G-15) · 1 Low (G-12, reclassified Low, see C-2).
  - Reclassification notes: **G-13 (no transaction-cost netting) Medium → High**: cost-blind medians at ≤1-week horizons systematically overstate tradable edge and therefore bear on validity of financial evidence, not merely presentation. **G-12 (calendar validation) Medium → Low as a defect**: the specific "gap" that motivated it (2012-10-26→10-31) is a documented legitimate closure (C-2); the general validation requirement is retained as a *recommended control* (R-1.3), not a demonstrated defect.
- Unverified assumptions (4): G-16 High, G-17 High, G-18 Medium, G-19 Low — unchanged.
- Recommendations (1): G-20 — unchanged.
- Failure-class separation (reviewer, retained): G-02/G-04/G-05/G-06/G-13 threaten **validity of financial evidence**; G-03 threatens **software correctness**; G-08 threatens **security and operational integrity**; G-01 threatens **change control**.

The conditional escalation criteria in the severity addendum §2 remain in force verbatim.

## C-2 · The October 2012 "gap" is a documented market closure, not missing data

The audit's finding 4.4 cited a gap 2012-10-26 → 2012-10-31 as an example of a silent data gap. **Correction:** the U.S. equity markets were closed Monday 2012-10-29 and Tuesday 2012-10-30 for Hurricane Sandy (NYSE and Nasdaq announced both-day closures; markets reopened Wednesday 2012-10-31). Sources: ISDA Hurricane Sandy guidance ("closing of U.S. exchanges on Monday October 29 and Tuesday October 30 due to Hurricane Sandy", isda.org/a/uViDE); NYSE/Nasdaq closure announcements reported by NBC News and USA Today, 2012-10-28/29. The last trading day before the closure was Friday 2012-10-26 and the reopening was 2012-10-31 — exactly the observed row sequence. **The gap is a valid calendar artifact, not missing observations, and must not be counted as evidence of data loss.**

What survives of the finding, correctly scoped:

- **Recommended control (unchanged):** features must be validated against the relevant exchange calendar; "21 sessions" ≠ "21 calendar days" must be explicit; horizon mapping must state its session convention.
- **New requirement:** the validator must distinguish *legitimate exchange closures* (scheduled holidays, exceptional closures such as Sandy, emergency halts) from *unexpected missing sessions* (provider outages, ticker changes, suspensions). Exceptional-closure lists and trading-calendar changes must be handled as first-class inputs.
- **Classification:** calendar validation = recommended control (R-1.3); the specific 2012 gap = resolved, no defect.

## C-3 · Point-in-time integrity: four distinct properties, one unproven

The audit's verification ("fetch with as_of=2020-01-15 returned 0 rows after that date") demonstrated **observation-time filtering only**. It does not, and cannot, demonstrate data-vintage integrity. The four properties, now explicitly distinguished throughout:

1. **Observation-time integrity** — did the observation occur before the simulated decision timestamp? *Current status: demonstrated for the date filter (`data.fetch_daily` keeps rows with `date <= as_of`).* Classification: verified.
2. **Data-vintage integrity** — was the exact historical *value* available in that form at that timestamp, free of later revisions? *Current status: NOT established and NOT establishable from the current source.* Yahoo's series is a **retrospectively adjusted** close series: adjustment factors for future splits/dividends are baked into past values, and provider restatements can silently alter history. A date-filtered retrospective dataset **must not be described as a point-in-time dataset**. Classifications: *methodological limitation* (not a demonstrated defect — no look-ahead bias has been proven in the current implementation, and none is claimed).
3. **Corporate-action integrity** — adjusted vs unadjusted prices, dividends, splits handled consistently and labelled. *Current status: unpinned (G-04); adjusted series used without disclosure of the adjustment convention.* Classification: confirmed documentation defect (labeling), methodological limitation (vintage).
4. **Universe integrity** — the historical universe reflects what was actually investable: delisted securities, ticker changes, mergers, historical index membership. *Current status: moot today (single-ticker, manually chosen, modern survivors), but a **future capability** requirement for any market-wide layer (R-3.5). Choosing AAPL and MSFT in 2026 and backtesting them over 15 years is survivorship-shaped by construction.* Classification: unverified assumption for backtest claims; required control before any discovery feature.

**Consequences now binding on the roadmap:**
- Archiving snapshots **going forward** (R-1.2) does not reconstruct vintages that were never archived. It enables honest *prospective* research only.
- Retrospectively adjusted prices must never be presented as proof of point-in-time availability.
- Any historical simulation run on retrospectively adjusted data **must be labelled** "retrospective / adjusted-vintage simulation", never "point-in-time backtest".
- **Evidence required before any genuine point-in-time backtest claim:** (a) a vintage-aware source (vendor as-of data, or an archive accumulated from day one), (b) documented corporate-action handling (C-3.3), (c) a point-in-time universe definition (C-3.4), (d) an explicit statement of what each property covers. Until (a) exists, all historical results are labeled per the rule above and prospective shadow predictions (C-4) carry the evidentiary weight.

## C-4 · Prediction-ledger, backtest, and calibration: horizon-aware, maturity-aware

The blanket "≥60 days of logged predictions" exit criterion is **withdrawn**. It is meaningless for a 1-year horizon and would count overlapping windows as independent. Replaced by:

**Definitions (binding):**
- **Historical simulated prediction:** engine output reconstructed for a past date. Valid only where the data supports the claimed methodology (see C-3); always labelled with its vintage limitation.
- **Prospective shadow prediction:** generated and ledger-recorded *before* outcomes are known. The only admissible evidence for predictive-skill claims about the live system.
- **Matured prediction:** one whose full evaluation horizon has elapsed since its anchor date. Only matured predictions are scorable; a 1-year prediction is not scorable until 252 sessions after its anchor.
- **Overlap treatment:** predictions at horizon h drawn from adjacent anchor dates share h−1 days of outcome window. Reporting must use dependence-adjusted effective sample size (block counts, Newey-West-style or moving-block bootstrap); raw counts are never evidence of sufficiency.

**Revised evaluation sequence (replaces roadmap Phase 2 ordering):**
1. Establish automated market-advisor tests (R-1.1) — software correctness first.
2. Document and enforce data-integrity limitations (C-3; R-1.2 bounded to what snapshotting can prove).
3. Establish trading-calendar and missing-session validation (R-1.3, per C-2).
4. Implement statistically appropriate overlap and effective-sample-size treatment (R-2.2) — *before* any evaluation consumes the numbers.
5. Establish an immutable, append-only, auditable prediction ledger (R-2.1): every entry carries anchor date, horizon, full distribution, data sha256, knowledge hash, model+synthesis hash, and a maturity date.
6. Generate historical walk-forward simulations **only where the data supports the claimed methodology**, labelled per C-3; otherwise they are illustrative, not evidential.
7. Generate prospective shadow predictions; score **only after maturity**.
8. Evaluate calibration and predictive skill **separately by horizon**, reporting at minimum: calibration (reliability per horizon); discrimination (e.g. AUC where a binary event is defined); skill vs an appropriate baseline (same-horizon unconditional base rate, and a cost-aware benchmark); statistical uncertainty with effective sample size; regime robustness (per-regime breakdown); cost-adjusted performance where the horizon is tradable.
9. Consider confidence/advisory-eligibility gates **only after** sufficient horizon-specific matured evidence exists.

**Statistical sufficiency:** no universal raw count is adopted. Where a threshold is needed (e.g. before a confidence label may leave "low"), the roadmap requires a **pre-registered statistical design decision**: power analysis stating the effect size that would matter, the dependence structure of the horizon, the matured-sample requirement, and the decision rule — written down and hash-pinned before data collection, per the project's fail-closed culture. **Brier improvement over a historical base rate alone does not establish a tradable edge**; it establishes calibration improvement, which is necessary but not sufficient.

## C-5 · LLM numerical-output boundary: typed structures, not numeral matching

The R-1.5 proposal (extract numerals from LLM text; require presence in the evidence JSON) is **withdrawn as insufficient**: a number can be present in evidence yet attached to the wrong ticker, horizon, unit, or interpretation. Replaced boundary:

- The **deterministic engine owns all numerical calculation and forecast values** (unchanged, and the audit confirms it: no code path admits model output into `engine.py`).
- Numerical outputs are returned through **typed, schema-validated structures** (the evidence bundle already is JSON; the requirement is that it be schema-validated and versioned like the prompt-suite artifacts).
- The **frontend renders numerical values directly from those structures**, never from model prose.
- The **LLM provides qualitative interpretation only**: explanation, synthesis, risk narrative.
- Any numerical reference inside LLM-generated text must carry an **explicit traceability marker** binding it to an evidence identifier and context (e.g. `[evidence:horizon.1y.p10]`), and a validator checks the marker resolves to the cited field — semantic traceability, not numeral presence.
- **LLM output cannot modify** forecast values, confidence values, model parameters, knowledge artifacts, or governance decisions. This is an architectural invariant to be regression-tested (the audit's structural finding supports it today: no write path exists).
- **Residual free-form numerical output:** if any is permitted, it must (a) pass marker-resolution validation, (b) be rendered with a visible "interpretation — unvalidated figure" style, and (c) trigger a logged validation failure (reject or flag, per fail-closed) when unresolvable.

## C-6 · Safe Git baseline procedure (replaces R-0.1)

"git init and commit everything" is **withdrawn**. The baseline commit requires, in order:

1. **File inventory and classification** — every file classified: source / generated / dataset / cache / credential-bearing / personal / provenance-unknown.
2. **Credential and secret scanning** — automated scan (e.g. gitleaks-class patterns) over the whole tree; zero findings required, or findings quarantined out of the baseline.
3. **Configuration review** — every config file opened and judged: `config.json` (would hold an API key) must be excluded by design; no endpoint URLs or account identifiers committed without review.
4. **Generated-artifact review** — `build/`, `out/`, `schemas/` generated content: what is reproducible from source is not committed as truth, or is committed only with a regeneration command stated.
5. **Dataset review** — any cached/downloaded market data: license, size, redistribution rights checked before commit.
6. **Personal/sensitive information review** — usernames, paths, machine names, tokens in docs or code (the audit deliverables themselves were scanned before publication; the same scan gates the baseline).
7. **Source provenance and licensing review** — every third-party file's origin and license recorded.
8. **Explicit allowlist** — the initial commit contains only allowlisted files; `.gitignore` is a backstop, **not a substitute for this review**.
9. **Staged-content verification** — `git status`/`git diff --cached` reviewed line-by-line before the first commit.
10. **Remote backup only after** the reviewed baseline exists locally.

**Key/API handling:** keys live in environment variables or an excluded local config; the repository contains only a documented `config.example.json`; no credential ever appears in git history (history is append-only truth — a committed secret is a permanently leaked secret).

## C-7 · Hash-manifest correction (assignment §3.7)

The originally published `market-advisor/.audit_baseline_hashes.txt` (commit `310e9a7`) used **16-character truncated SHA-256 prefixes**, with algorithm, coverage policy, and exclusions undocumented in the file itself. Disclosed limitation: **truncated digests do not provide the same assurance as full SHA-256 digests** (collision resistance is reduced; the file also did not state whether coverage was exhaustive).

Correction performed in this revision **without altering the original record**:
- The original file remains exactly as published at `310e9a7`, identifiable in git history as the original audit baseline.
- A **Rev. 2 manifest** replaces it for verification purposes: **full 64-hex lowercase SHA-256 digests**, with an in-file header stating algorithm, coverage (all `market-advisor/` files), exclusions (`__pycache__/` — reproducible bytecode; `out/` — regenerated outputs and binary), the relationship to the original manifest, and the independent verification procedure (`Get-FileHash`/`sha256sum` per line).
- Coverage statement: the manifest covers **all 14 substantive market-advisor files** (13 implementation/doc files plus `knowledge/knowledge.json`, `live_context.json`, `web/index.html` counted within the 14); it excludes only the two categories above and does not list itself.
- Regeneration: rescanning the directory with the same exclusions reproduces it; no application file is touched.
- The original 16-char digests remain **verifiable as prefixes** of the full digests (a consistency check across revisions), which is the strongest claim honestly available for them.

## C-8 · Roadmap dependency and phase-gate corrections (assignment §3.8)

Supersedes the dependency map in the severity addendum §3 and the roadmap phase tables where they conflict:

- **Data-vintage limitation must be resolved or explicitly bounded before any historical backtesting claim** (C-3). R-1.2 is re-scoped: snapshotting yields *prospective* vintage integrity only; historical claims stay labelled until a vintage-aware source exists.
- **Calendar validation (C-2/R-1.3) and overlap treatment (R-2.2) precede meaningful forecast evaluation** (C-4 steps 3–4 before 6–8).
- **Ledger evaluation separates historical simulations from prospective predictions** (C-4); scoring applies only to matured predictions.
- **Calibration gates are horizon-specific** (C-4 step 8–9); no blanket day-count.
- **Market-wide discovery (R-3.5) must include universe integrity** (C-3.4): point-in-time constituent lists, delisted securities, ticker changes — survivorship-safe by construction.
- **Anomaly detection (R-3.4) remains distinct from directional prediction**: unusual movement is a surveillance signal, not a forecast, and must not be reported with predictive confidence language.
- **Security (G-08/R-0.3 + key hygiene) must be satisfied before deployment beyond loopback** — unchanged and now explicitly a phase gate for any hosting.
- **Crypto remains deferred** until traditional-market evidence satisfies the governance gate established in C-4 (horizon-specific matured evidence), unchanged from the original roadmap.
- **No new predictive principles or models are introduced by this revision** (assignment constraint, honored).

## C-9 · Classification key applied to all new requirements

Every requirement introduced or revised above is classified per assignment §4:

| Requirement | Classification |
|---|---|
| Observation-time date filter works | Verified |
| Data-vintage integrity absent from current source | Methodological limitation |
| Retrospective data mislabelled as PIT (in docs/UI wording) | Confirmed defect (documentation), fixed by this revision |
| Calendar validation, closure-vs-missing distinction | Recommended control |
| 2012 Sandy "gap" as missing data | Resolved — was a false positive of the audit's own scan heuristic |
| Overlap/effective-n treatment | Recommended control (statistical validity) |
| Typed numerical structures + traceable LLM references | Recommended control (architectural) |
| Horizon-specific matured-prediction scoring | Recommended control |
| Safe git baseline procedure | Recommended control |
| Full-digest manifest | Confirmed defect (original manifest), corrected in Rev. 2 |
| Universe integrity for discovery | Future capability requirement |
| Vintage-aware data source | Future capability |
| "Regime breaks sit outside every band" | Unverified assumption (unchanged from G-19) |

## C-10 · What this revision did NOT do

- No application, prompt-suite, schema, test, harness, dependency, configuration, dataset, or runtime file was modified anywhere (local tree or repository).
- No Git repository was initialized in the local NECOIN workspace.
- No roadmap phase was started; no remediation performed.
- No predictive principle, model, or threshold was invented; sufficiency thresholds are deferred to pre-registered design decisions (C-4).
- No look-ahead bias is claimed as demonstrated; C-3 states precisely what was and was not verified.