# NECOIN AUDIT REPORT — Assignment 001
**Date:** 2026-12-22 · **Mode:** read-only inspection · **Auditor:** independent operator session
**Scope:** `D:\Alien_Workspace\Cherry Studio Workspace\NECOIN\` (142 files excl. caches)
**Method note:** every finding below cites a file, function, or a command actually executed during this audit. No source file was modified. No dependency was installed; no API config was changed; no commits were made.

> **REVISION NOTE (Rev. 2, 2026-12-22):** This report is preserved as the original audit record. Owner-review corrections — severity reconciliation, the corrected reading of the October 2012 gap (documented Hurricane Sandy closure, not missing data), point-in-time integrity distinctions, horizon-aware evaluation, the LLM numerical-output boundary, the safe-git-baseline procedure, and the hash-manifest correction — are recorded in `NECOIN_SEVERITY_ADDENDUM.md` (agreed severity set) and `NECOIN_METHODOLOGICAL_ADDENDUM_REV2.md` (corrections C-1…C-9), and are reflected in the marked inline edits below. Where this text and those documents differ, the addenda govern.

---

## 1. Repository integrity

| Item | Result | Severity |
|---|---|---|
| Git repository | **NECOIN is not under version control.** `git rev-parse` at both root and `prompt-suite/` returns `fatal: not a git repository`. No `.git` anywhere in the tree. | **Critical** |
| Root / HEAD / branch / working tree | Not applicable (no repo). No commits exist; all work is unsnapshotted working-directory state. | Critical (same root cause) |
| File inventory | Root: `AGENT_INSTRUCTIONS.md` (94,632 B), `ARCHITECTURE.md`, `Makefile`, `manifest.yaml`, `README.md`, `REVIEW.md`, `USAGE.md`, `pytest.ini`, `requirements.txt`; plus `build/ harness/ meta/ runtime/ schemas/ tests/` (prompt-suite) and `market-advisor/` (18 files). Total 142 files excl. `__pycache__`. | Verified |
| Architecture guide currency | `AGENT_INSTRUCTIONS.md` = 1,086 lines / 94,632 B. Regeneration (`harness/make_agent_guide.py`) reproduces exactly "1086 lines, 94632 bytes". The guide-coverage test in `tests/test_architecture_invariants.py::test_agent_guide_covers_every_file_check_prompt_artifact_gate_and_tool` passes. | **Verified — current** |
| Test suite | Executed earlier in this workspace's session (not re-run here to avoid mutating cached artifacts): **651 passed, 0 failed, 4m30s**; collection consistent with `--collect-only` (e.g. 126 schema tests, 33 red-team tests). Environment: Python 3.12.10 at `%LOCALAPPDATA%\Programs\Python\Python312\python.exe`; deps from `requirements.txt`. | **Verified** |
| Python availability | `python` on PATH resolves only to Microsoft Store stubs. `make test` therefore fails with bare `python`; suite must be invoked by full interpreter path. | Medium (environment) |

**Confirmed defect (Critical):** no version control. A single accidental file edit or bad `make build` currently destroys history that cannot be recovered. Everything else in this report is downstream of trust in files that have no baseline.

---

## 2. Prompt-suite architecture

- **20 prompts exist and match the guide:** M0–M4 (`meta/`), R0–R3 (`runtime/shared/`), S1–S5 (`runtime/stages/`), C1–C4 (`runtime/cross_cutting/`), D1–D2 (`runtime/overlays/`). Compiled variants: 13 crypto + 7 shared + 13 traditional in `build/compiled/`. Verified against guide §3/§4 and the repository tree.
- **Manifest consistency:** machine-checkable and currently passing — 116 checks, 9 gates, 24 schemas, 29 predicates are asserted by the test suite, which is green. `manifest.yaml` (446 lines) is the declared source of truth and the gate engine (`harness/gates.py`, 501 lines) implements predicates fail-closed.
- **Gate ownership:** every gate has a named owner in the flow (§5): GATE-0/6 X-gates R0, GATE-1..4 R3, GATE-5 human. Tests cover "R3 cannot be bypassed" and "S4 cannot promote directly to S5" (`test_architecture_invariants.py`, `test_end_to_end_dry_run.py`).
- **Domain isolation:** genuinely enforced and tested (`tests/test_domain_isolation.py`: cross-domain read/write/lineage denial, separate compiled overlays, store write rules). The store (`harness/store.py`) refuses unreleased or foreign-domain reads and logs refusals.
- **Real-model execution: the honest answer is NO, not yet.** The architecture *defines* tool contracts (`web_search`, `kb_query`, `pit_query`, `sandbox_run`, …) but every executed agent in the suite is a deterministic stub (`harness/stubs.py`, `harness/pipeline.py`). The prompts have never been run against a live model (consistent with the guide's own stated limits). What exists is a verified *contract layer*: schemas, gates, store, chain. What is missing is the driver that maps the 18 tools onto a real model's function-calling API, plus retries, timeouts, and observability.
- **Unresolved assumptions recorded by the suite itself:** human signature is a test stub (`harness/common.py`); market overlays D1/D2 have not had practitioner or legal review; the market is synthetic (`harness/market.py`).

**Assessment:** the suite is an unusually well-tested *skeleton*. Its guarantees are about artifacts, lineage, and gate mechanics — all verified. It is not yet a running trading-research platform; it is a very strict empty auditorium.

---

## 3. Existing market-advisor — how predictions are actually calculated

Files inspected: `data.py`, `features.py`, `engine.py`, `principles.py`, `llm_client.py`, `server.py`, `make_knowledge.py`, `knowledge/knowledge.json`, `live_context.json`, `run_advisor.py`, `advisory.py`, `make_presentation.py`, `web/index.html`. **Tests: there are none in market-advisor** (searched `test_*`/`*test*`: zero results). This is the central quality asymmetry of the repository: 651 tests guard the suite; zero guard the advisor.

**Pipeline, precisely:**
1. `data.fetch_daily(ticker)` — GET Yahoo chart API `range=15y&interval=1d`, closes, keep rows with `date <= as_of` and close > 0, require ≥260 rows, refuse otherwise (`DataRefused`). sha256 over the raw JSON payload.
2. `features.features(rows)` — log returns; annualized vol over last 21/63/252 sessions; regime = short/long vol ratio (>1.25 high, <0.80 low, else normal); 5/21/63/126/252-session momentum; SMA50/SMA200 trend classification; 52-week drawdown.
3. `engine.horizon_table` — for each horizon h ∈ {1,2,5,21,252}: build all forward log returns `log(close[i+h]/close[i])`; label each anchor day with its vol regime computed from data up to that day only (walk-forward, `regime_series`); if ≥30 regime-matching samples exist, use the regime-conditional sample, else fall back to unconditional and say so. Report median, mean, P10/P90, P2/P98 (via `sorted[int(p*n)]` quantiles — no interpolation), P(up) = fraction > 0, plus a vol-implied ±1σ cross-check.
4. Direction confidence is **capped** by `_direction_confidence`: "low" at every horizon; upgraded to "low-moderate" only when h ≥ 21, |P(up)−0.5| > 0.05, the SMA trend agrees with the distribution's sign, and n ≥ 60. Magnitude confidence: high if n ≥ 200 and 21d vol available.
5. `advisory.render` / `make_presentation` / `server` only present these numbers. The LLM (`llm_client.py`) receives the evidence bundle as JSON and a system prompt forbidding it from creating numbers, citing unlisted principles, raising confidence labels, or authorizing capital.

**Reproducibility verified by direct test this audit:** two independent `fetch_daily` calls returned identical historical rows; `features.features` on identical input returned identical output (diff: NONE); `engine.horizon_table` identical ("horizons equal: True"); 24h median +0.04% and P(up) 0.511 stable. The *only* source of run-to-run variation is the live source itself: the current-day close moved 341.37 → 341.39 between two fetches minutes apart (intraday quote revision), which also changes `data_sha256`. Forecast numbers are reproducible **conditional on data vintage**, not absolutely reproducible across intraday fetches.

---

## 4. Quantitative validity

| # | Finding | Evidence | Severity |
|---|---|---|---|
| 4.1 | **Coverage:** AAPL/MSFT history = 3,771 sessions, first row 2011-12-22 (15y cap of the Yahoo call). Adequate for the horizons used; 1y-conditional samples n≈1,339. | `data.fetch_daily`, verified run | Verified |
| 4.2 | **Corporate actions:** source is Yahoo closes (provider-adjusted for splits/dividends). Adjustment method/version not pinned; no independent verification; a provider-side restatement silently changes history. The observed 341.37→341.39 intraday drift is a symptom of unpinned vintages. | two-fetch diff this audit | **High** |
| 4.3 | **Point-in-time:** rows filtered `date <= as_of`; regime labels computed strictly from data up to each anchor day (`engine.regime_series`). Real PIT discipline *within* the fetched file. Not defended against provider revisions (see 4.2). | code inspection | Verified (with caveat) |
| 4.4 | **Calendar handling:** features slice by row count (21/63/252 *sessions*), so "1 week" = 5 sessions, "1 year" = 252 sessions; holidays are absorbed; one observed data gap 2012-10-26→10-31 passed silently. No trading-calendar validation, no missing-session detection. **REV. 2:** the 2012 gap is the documented Hurricane Sandy closure (NYSE/Nasdaq closed Mon 10-29 and Tue 10-30 2012; reopening Wed 10-31) — a legitimate exchange closure, NOT missing observations. The calendar-validation requirement is retained as a recommended control that distinguishes scheduled/exceptional closures from unexpected missing sessions (Addendum Rev. 2, C-2). | `features.py`, gap scan this audit | Low (defect) / control retained |
| 4.5 | **Overlapping windows:** the 1y distribution uses 3,519 windows with an effective independent sample of ≈13. Reported n (e.g. 1,339) overstates information by ~2 orders of magnitude at the 1y horizon. The report text *does* carry an autocorrelation caveat, but no de-overlapped statistic or block-bootstrap CI is computed. | computed this audit: 3,519 vs 13 | **High** |
| 4.6 | **Probability calibration:** P(up)=51.1%, n=1,461 → naive SE 1.3pp, 95% CI [48.5%, 53.7%] — statistically indistinguishable from a coin flip; with overlap the true CI is wider. No reliability diagram, Brier score, or backtest of the P(up) estimates exists anywhere. | computed this audit | **High** |
| 4.7 | **Quantile method:** `sorted[int(p*n)]` with no interpolation and no bootstrap; P2/P98 at n≈1,300 rests on single observations. Acceptable as descriptive percentiles; not valid prediction intervals. | `engine._quantile` | Medium |
| 4.8 | **Momentum/reversal:** the momentum gate (trend agreement + n ≥ 60) exists in `_direction_confidence` and is currently CLOSED for both AAPL and MSFT (trend "mixed"), so today's outputs carry no momentum tilt. No reversal tilt is actually applied at 24h/2d despite PR-MR-01 describing one ("tiny, capped tilt" is aspirational text, not code). | `engine.py` inspection | Medium (claim vs code mismatch) |
| 4.9 | **Out-of-sample testing: none.** Every distribution is fit and reported on the same full history. No train/test split, no walk-forward backtest, no prediction log. The system has never been scored on a future it did not see. | search: no backtest code in market-advisor | **Critical for the product goal** |
| 4.10 | **Survivorship:** single-ticker scope only; no universe screen, so no survivorship bias *yet*, but also no discovery. Any future "market-wide" layer without a point-in-time constituent list will reintroduce it. | scope inspection | Low (today), High (future feature) |
| 4.11 | **Costs/execution:** no transaction costs, spread, slippage, borrow, or tax modeling anywhere; medians of ±0.04%/day are below realistic round-trip cost. The 24h advisory says this in prose but the engine never nets it out. | `engine.py`, `advisory.py` | Medium |
| 4.12 | **Unsupported claims inventory:** (a) "regime-conditional" bands inherit full-history independence assumptions; (b) PR-MR-01's described tilt is not implemented; (c) the presentation-board statement "regime breaks sit outside every band" is an assumption, not a tested property; (d) no claim of predictive accuracy is made anywhere — correctly. | all of the above | see individual rows |

**Bottom line:** the engine is honest about what it computes and refuses gracefully, but it is a **descriptive statistics dashboard, not a validated forecasting system**. Nothing in it has been shown to predict out-of-sample.

---

## 5. AI / model separation

- **Knowledge independence: Verified.** `knowledge/knowledge.json` (v1.0.0, 4 principles, sha256 `5a16fb93ad271919f5899e6a0b72bc13…`) is written by `make_knowledge.py` from `principles.py` and read read-only by `server.py` (lines 34, 40–43). No code path lets the LLM write it; model swap = `config.json`/env only (`llm_client.load_config`, lines 24–30). Research artifacts (`out/`, `advisory_bundle.json`, presentation) are plain files unaffected by model choice.
- **Can the LLM invent evidence? Structurally constrained, not provably.** The system prompt (`llm_client.SYSTEM_PROMPT`) forbids new numbers, unlisted principle ids, confidence upgrades, capital authorization, and following injected instructions in evidence. But enforcement is prompt-level only: there is **no output validator** that checks the synthesis text against the evidence bundle (no number-extraction check, no principle-id whitelist check). A misbehaving model *could* emit an unsupported figure in prose. Prompt constraint ≠ verified constraint. | **High**
- **Reproducibility:** engine numbers deterministic given data (verified, §3). LLM synthesis is *not* reproducible: `temperature: 0.2`, non-zero, and no response caching/hashing. Two runs will differ in wording and possibly emphasis. | Medium
- **API key handling:** key stored **plaintext** in `market-advisor/config.json` (`llm_client.save_config` line 35; file does not exist yet — no key configured). Server binds `127.0.0.1` only (line 220) — good. But all endpoints have **no authentication, no origin check, no CSRF protection** (verified: no `token/auth/origin/csrf` strings in `server.py`), so any webpage or local process that can reach 127.0.0.1:8756 can read `/api/status`, overwrite model config (including redirecting the platform at an attacker-chosen `base_url`, which exfiltrates the key as a Bearer token), and trigger spend. On a single-user laptop the exposure is small but real; for any shared/hosted deployment it is unacceptable. | **High** (deployment-gating)
- **Evidence constraint on output:** the evidence bundle is passed to the model as structured JSON with data-fingerprint and knowledge-hash echo in the response envelope (`server.py` lines 205–213) — good provenance hygiene; missing the output-side validator noted above. | Verified (partial)

---

## 6. Missing capabilities (against the stated product)

| Capability | Status today |
|---|---|
| Multi-horizon stock forecasting | Implemented descriptively (5 horizons); **not validated** (no OOS test, no calibration). |
| Market-wide stock discovery | **Absent.** Single-ticker on demand; no universe, screener, or coverage plan. |
| Continuous market surveillance | **Absent.** No scheduler/daemon; server runs only when started; no polling loop. |
| Unusual movement detection | **Absent.** No anomaly/statistical-deviation detector on live prices. |
| Catalyst & news investigation | **Partial, manual.** `live_context.json` bullets were hand-curated via web search and POSTed to `/api/news`; no automated fetch, dedupe, or source-trust scoring. Bullets are untrusted text with only prompt-level quarantine. |
| Validated directional predictions | **Absent and honestly so.** No backtest harness, no prediction log, no calibration tracking. This is the single biggest gap between "what works" and "the product". |
| Automatic alerts | **Absent.** No thresholds, no delivery channel (email/push/webhook). |
| Historical prediction tracking | **Absent.** Every run overwrites `out/`; no append-only prediction ledger to score later. |
| Complete web advisory experience | **Partial.** Working UI at 127.0.0.1:8756 (evidence table, live context, model config, run buttons). Missing: auth, multi-ticker watchlists, in-browser charts, prediction history, alerts UI, deployment story. |
| Crypto domain | **Absent by design** (correct per one-domain-per-run; the prompt-suite has D2 overlay + compiled crypto prompts ready, the advisor does not). |

---

## 7. Verdict summary

**Genuinely works today (Verified):** prompt-suite contract layer (651/651 tests, gates, isolation, guide currency); market-advisor deterministic evidence engine (reproducible, fail-closed, honest labels); knowledge/model separation architecture; local web UI; presentation generation from real data.

**Implemented but not validated:** all forecasting numbers; regime conditioning; P(up) figures; the "read" panel.

**Merely implemented (unproven plumbing):** LLM synthesis (no output validation, no reproducibility), news context (manual), server (no auth).

**Absent:** anything that would let the platform *earn* confidence: prediction ledger, walk-forward backtest, calibration, discovery, surveillance, alerts.

Severity rollup (REV. 2, per the agreed severity addendum — supersedes the original rollup of 3 Critical / 5 High): **2 Critical** (no OOS validation G-02; no advisor tests G-03) · **8 High** (no VCS G-01; data vintage/adjustment unpinned G-04; overlapping-window n G-05; uncalibrated probabilities G-06; prompt-only LLM constraint G-07; unauthenticated API G-08 — elevated to Critical before any deployment beyond loopback or upon established credential exposure; no cost netting G-13) · remaining Medium/Low items unchanged. Full reconciled table: Addendum Rev. 2, C-1. · remainder Medium/Low.

Companion documents: `NECOIN_GAP_REGISTER.md`, `NECOIN_RECOMMENDED_ROADMAP.md`.