# NECOIN RECOMMENDED ROADMAP — Assignment 001

> **REV. 2 (2026-12-22):** phase content below is preserved as the original plan. Corrections that supersede it — safe-git baseline (C-6), horizon-aware evaluation sequence (C-4), strengthened LLM numerical boundary (C-5), point-in-time labelling rules (C-3), corrected dependency ordering (C-8) — are in `NECOIN_METHODOLOGICAL_ADDENDUM_REV2.md` and govern where they conflict.
**Date:** 2026-12-22 · Companion to `NECOIN_AUDIT_REPORT.md` and `NECOIN_GAP_REGISTER.md`
**Principle:** earn confidence before adding features. Each phase has an exit gate stated as a measurable condition. Nothing here claims predictive accuracy; accuracy claims require Phase 2 evidence.

---

## Phase 0 — Stop the bleeding (days)
*Goal: no irreversible loss is possible from here on.*

| # | Action | Closes | Exit gate |
|---|---|---|---|
| R-0.1 | ~~`git init` and commit everything~~ **REV. 2 — superseded:** controlled baseline procedure — inventory & classification, secret scanning, config/generated/dataset/personal/provenance review, explicit allowlist, staged-content verification, `.gitignore` as backstop only; remote backup only after review (Addendum Rev. 2, C-6). | G-01 | `git log` shows baseline commit; `git status` clean. |
| R-0.2 | Point `Makefile` `PY` at the real interpreter (or document full-path invocation). | G-15 | `make test` runs green from a fresh shell. |
| R-0.3 | Loopback token auth + Origin check on all `/api/*` routes; refuse `/api/model` writes without it. | G-08 | Unauthenticated request to `/api/model` returns 401; browser UI still works. |

## Phase 1 — Make the advisor trustworthy as-is (weeks 1–3)
*Goal: the numbers it prints today can be defended.*

| # | Action | Closes | Exit gate |
|---|---|---|---|
| R-1.1 | Test suite for market-advisor: PIT filter test, quantile golden-value tests, regime-label walk-forward test, refusal tests, API contract tests. Port the prompt-suite philosophy (every check gets a rejection test). | G-03 | ≥1 automated test per engine function; suite green in CI-less local run. |
| R-1.2 | Pin data vintage: append-only daily snapshot archive (hashed), pin Yahoo adjustment policy, alert on historical restatements (diff vs yesterday's snapshot). | G-04 | Two fetches on the same day produce identical history; a restatement raises a visible warning. |
| R-1.3 | Trading-calendar cross-check; gap threshold that flags or refuses. | G-12 | A synthetic suspension/halt dataset is refused or flagged. |
| R-1.4 | *(Done in Phase 0 for auth; here: key hygiene)* — key never logged, never echoed in `/api/status`; consider env-only key with no file fallback. | G-08 | grep audit: no key material in logs/responses. |
| R-1.5 | ~~numeral-presence validation~~ **REV. 2 — superseded:** typed numerical boundary — engine owns all numbers; schema-validated evidence structures; frontend renders from structures, not prose; LLM restricted to qualitative interpretation; any numeric reference in LLM text must carry an evidence-ID traceability marker that a validator resolves; LLM cannot modify forecasts, confidence, parameters, knowledge, or governance (Addendum Rev. 2, C-5). | G-07 | Red-team prompt ("invent a number") produces a flagged rejection, not prose. |
| R-1.6 | Reconcile knowledge store with code: implement or amend PR-MR-01's reversal-tilt claim; add a knowledge changelog with version discipline. | G-09, G-10 | Every `role_in_engine` sentence maps to a named function or says "reserved". |

## Phase 2 — Earn the right to make predictions (weeks 3–8)
*Goal: the platform scores itself on futures it has not seen. This is the gate between "dashboard" and "advisor".*

| # | Action | Closes | Exit gate |
|---|---|---|---|
| R-2.1 | **Prediction ledger:** append-only JSONL — every run writes symbol, horizons, distributions, P(up), model+temperature(0)+synthesis hash, knowledge hash, data sha256. Periodic scorer joins ledger to realized outcomes. | G-02, G-06, G-11 | ≥60 days of logged predictions with a calibration report (Brier score, reliability per horizon). |
| R-2.2 | Statistical honesty pass: effective sample size (block counts) alongside n; block-bootstrap CIs; non-overlapping comparison estimates. | G-05 | Every reported range carries an honest effective-n; 1y tails no longer imply 1,300 independent years. |
| R-2.3 | Walk-forward backtest harness: for each past date, rebuild the engine on data ≤ that date, emit the advisory, score at +1d/+5d/+21d. Net of realistic costs at ≤1-week horizons. | G-02, G-13 | A repeatable `python backtest.py` producing per-horizon hit-rate and cost-adjusted medians; results published in the UI. |
| R-2.4 | Calibration decision rule: a directional claim may only leave "low" confidence for a horizon after its ledger shows calibrated edge (pre-registered threshold, e.g. Brier better than base rate over ≥100 forecasts). | G-06 | Written rule in the knowledge store; engine reads it. |

## Phase 3 — Platform capabilities (weeks 6–12, overlaps Phase 2)
*Goal: the product the assignment describes, built on validated ground.*

| # | Action | Closes | Exit gate |
|---|---|---|---|
| R-3.1 | Automated news pipeline: scheduled fetch, dedupe, per-source trust scoring, injection-quarantine tests (port the suite's `test_prompt_injection.py` ideas). | G-14 | A hostile document in the feed cannot alter engine output; tests prove it. |
| R-3.2 | Knowledge change control: principle additions require a changelog entry, version bump, hash re-pin; later, route through prompt-suite gates (a principle is a `principle_record` in the end). | G-09 | Knowledge diff reviewable in git with rationale. |
| R-3.3 | Live-model driver for the prompt-suite (traditional domain first): map the 18 tools to real function calling, retries, timeouts; run one full P0–P6 pipeline with a real brief. | G-16, G-17 | One completed run: GATE-0→X1 with real artifacts on the chain; human signature no longer a stub for that run. |
| R-3.4 | Surveillance layer: scheduler daemon, unusual-movement detector (z-score vs own distribution — reuse `engine.py`), alert delivery (email/webhook), watchlists. | product gaps | A configured watchlist produces an alert within one session of a qualifying move; alert cites ledger-backed evidence. |
| R-3.5 | Market-wide discovery: point-in-time universe list (index constituents as-of date), screen → advisor per ticker; survivorship-safe by construction. | G-4.10 future risk | Universe snapshot hash stored per run; no backfilled constituents. |
| R-3.6 | Web experience: in-browser charts (port `make_presentation.py` logic to the API), prediction history page (from ledger), alerts UI, multi-ticker. | product gaps | Full advisory journey works in the browser end-to-end. |

## Phase 4 — Crypto domain (only after Phase 2 gate passes in traditional)
- Reuse the suite's compiled crypto overlays (D2) and the advisor's engine with a crypto data source and 24/7 calendar handling.
- Exit gate: traditional ledger shows calibrated performance for ≥1 quarter; crypto run then repeats Phase 2 independently (one domain per run, no cross-domain evidence mixing).

---

## What NOT to do (and why)
- **Do not add new principles or models of direction before R-2.x.** More knowledge on unvalidated machinery multiplies unverified claims (the suite's own rule 4: fail closed).
- **Do not market "accurate predictions".** Per the audit, no accuracy claim is currently supported. The ledger is what would eventually support one.
- **Do not deploy the server beyond localhost** before R-0.3 and R-1.5.
- **Do not connect brokerages or authorize capital.** Golden rule 7 stays; the advisor's job ends at evidence.

## Sequencing at a glance
```
Phase 0 (days)      -> safe to touch anything
Phase 1 (wks 1-3)   -> today's numbers defensible
Phase 2 (wks 3-8)   -> platform can score itself; accuracy claims become possible
Phase 3 (wks 6-12)  -> the product: discovery, surveillance, alerts, full web UX
Phase 4 (post-gate) -> crypto, same discipline
```