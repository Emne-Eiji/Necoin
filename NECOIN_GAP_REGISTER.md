# NECOIN GAP REGISTER — Assignment 001
**Date:** 2026-12-22 · Companion to `NECOIN_AUDIT_REPORT.md`
**Classification key:** [C] Critical · [H] High · [M] Medium · [L] Low · [V] Verified-OK
**Type key:** DEFECT = confirmed defect · REC = recommendation · ASSUMPTION = unverified assumption

---

## G-01 · No version control — [C] DEFECT
**Evidence:** `git rev-parse` fails at repo root and `prompt-suite/`; no `.git` in tree.
**Impact:** every artifact (manifest, prompts, knowledge store, engine) has no baseline, no diffability, no rollback. The suite's own rule 8 ("never hand-edit generated files; change the source and rebuild") is unenforceable without history.
**Fix:** `git init` at NECOIN root, initial commit, remote backup. See roadmap R-0.1.

## G-02 · No out-of-sample validation of any forecast — [C] DEFECT (for the product)
**Evidence:** `market-advisor/engine.py` computes distributions on full history only; no backtest, train/test, or walk-forward code exists in the directory.
**Impact:** the platform cannot honestly claim directional accuracy; "very accurate prediction" goals are unsupported by current evidence.
**Fix:** prediction ledger + walk-forward backtest before any accuracy claim. R-2.x.

## G-03 · Zero tests for market-advisor — [C] DEFECT
**Evidence:** recursive search for `test_*` / `*test*` in `market-advisor/`: no results. Contrast: prompt-suite has 651 passing tests.
**Impact:** the component that faces users and produces numbers is the least-guarded. Regressions in `engine.py` quantiles, regime labels, or the PIT filter would ship silently.
**Fix:** port the suite's philosophy: schema tests, rejection tests, PIT tests, golden-value tests. R-1.x.

## G-04 · Data vintage not pinned; provider revisions flow in silently — [H] DEFECT
**Evidence:** two `fetch_daily('AAPL')` calls minutes apart returned different current-day closes (341.37 vs 341.39) and different `data_sha256`. Yahoo adjustment method/version unpinned.
**Impact:** "reproducible" claims hold only conditional on vintage; historical rows can be restated by the provider without detection.
**Fix:** daily snapshot archive (append-only, hashed), pinned adjustment policy, diff alerts on historical restatement. R-1.3.

## G-05 · Overlapping-window sample sizes overstated — [H] DEFECT
**Evidence:** computed this audit: 1y horizon has 3,519 windows but ≈13 independent blocks. Reported n (1,339 regime-conditional) implies ~100× more information than exists.
**Impact:** P2/P98 tails and P(up) precision at 1m/1y are far weaker than the numbers suggest; any user reading "n=1339" as 1,339 independent years is misled even with the prose caveat.
**Fix:** report effective sample size (block count), block-bootstrap CIs, or non-overlapping estimates. R-2.2.

## G-06 · Probabilities uncalibrated — [H] DEFECT
**Evidence:** no Brier score, reliability diagram, or scoring of P(up) against realized outcomes anywhere in the repo. Naive CI for AAPL 24h P(up)=51.1% is [48.5%, 53.7%] — includes 50%.
**Impact:** "P(up) 78% at 1y" is an unconditional historical base rate, not a validated probability. Presenting it beside confidence labels invites over-trust.
**Fix:** prediction ledger → periodic calibration report. R-2.1.

## G-07 · LLM output not validated against evidence — [H] DEFECT
**Evidence:** `llm_client.SYSTEM_PROMPT` constrains by prompt only; `server.py` returns model text with no post-hoc check (no number-whitelist, no principle-id check).
**Impact:** a model deviation could put unsupported figures in user-facing prose; the platform's core guarantee ("model never creates numbers") is aspirational, not enforced.
**Fix:** output validator: extract numerals from synthesis, require each to appear in the evidence bundle JSON; reject or flag on mismatch. R-1.5.

## G-08 · Unauthenticated local API — [H] DEFECT (deployment-gating)
**Evidence:** `server.py` contains no auth/origin/CSRF/token logic (verified by string search); `/api/model` accepts writes; binds 127.0.0.1 only.
**Impact:** any local process or malicious webpage (DNS-rebinding/CSRF style) can overwrite model config and exfiltrate the API key as a Bearer token to an attacker `base_url`.
**Fix:** loopback token auth + Origin check + reject config writes without it, before any deployment beyond a personal laptop. R-1.4.

## G-09 · Knowledge store has no change control — [M] DEFECT
**Evidence:** `make_knowledge.py` regenerates `knowledge.json` with a fresh `generated_utc` on every run; hash pins content but nothing pins *who/why* changed a principle; no changelog file.
**Impact:** the "auditable knowledge" property is half-built: hash detects change, but provenance of change (which gate/human approved a new principle) is not recorded.
**Fix:** knowledge changelog + version discipline; later, route principle additions through the prompt-suite gate process. R-3.2.

## G-10 · PR-MR-01 describes a reversal tilt the engine does not implement — [M] DEFECT (docs vs code)
**Evidence:** `principles.py` PR-MR-01 `role_in_engine` says "Tiny, capped tilt only"; `engine.py` contains no reversal term at 24h/2d.
**Impact:** the knowledge store claims an engine behavior that does not exist — exactly the class of drift the suite forbids.
**Fix:** either implement the (capped) tilt or amend the card text to "reserved; not active in v1.0.0". R-1.6.

## G-11 · LLM synthesis not reproducible — [M] DEFECT
**Evidence:** `temperature: 0.2` (`llm_client.py` line 50); no response caching or hashing of synthesis text.
**Impact:** advisories cannot be re-audited verbatim; two runs differ.
**Fix:** temperature 0 + store synthesis text+hash in the prediction ledger. R-2.1.

## G-12 · No trading-calendar / missing-session validation — [M] DEFECT
**Evidence:** features slice by session count; one silent gap found (2012-10-26→10-31); no exchange-calendar check.
**Impact:** suspensions/halt-heavy names would produce distorted vol and horizons; AAPL/MSFT are clean, the future universe may not be.
**Fix:** calendar cross-check + gap threshold that refuses or flags. R-1.3.

## G-13 · No transaction-cost netting — [M] DEFECT
**Evidence:** no cost model in `engine.py`; 24h median +0.04% < realistic round-trip cost; prose acknowledges this but numbers are pre-cost.
**Impact:** short-horizon "central move" overstates tradable edge.
**Fix:** report cost-adjusted medians at ≤1-week horizons. R-2.3.

## G-14 · Manual, unscored news pipeline — [M] DEFECT
**Evidence:** `live_context.json` bullets hand-curated; no fetch automation, dedupe, or source-trust scoring; injection defense is prompt-level only.
**Impact:** freshness depends on a human remembering to POST `/api/news`; untrusted-text quarantine is unverified by tests.
**Fix:** scheduled fetch + per-bullet source scoring + injection tests. R-3.1.

## G-15 · Environment: `make test` broken by Store-stub Python — [M] DEFECT (env)
**Evidence:** `python` resolves to WindowsApps stubs; real interpreter at `%LOCALAPPDATA%\Programs\Python\Python312\python.exe`.
**Fix:** point `Makefile` `PY` at the real interpreter or document full-path invocation.

## G-16 · Prompt-suite never executed against a live model — [H] ASSUMPTION
**Evidence:** `harness/stubs.py`, `harness/pipeline.py` — all runtime agents are deterministic stubs; guide states prompts never run against a live model.
**Impact:** every gate/schema guarantee is verified against stub behavior only; real-model failure modes (tool-call errors, timeouts, hallucinated tool args) are unexercised.
**Fix:** R-3.3 (live driver for one domain).

## G-17 · Human signature is a test stub — [H] ASSUMPTION (declared)
**Evidence:** `harness/common.py` stub; guide's own limits section.
**Impact:** GATE-5 capital-authorization control is untested against a real human-in-the-loop flow.

## G-18 · Overlays unreviewed by practitioners/legal — [M] ASSUMPTION (declared)
**Evidence:** guide limits; `runtime/overlays/D1,D2`.

## G-19 · "Regime breaks sit outside every band" — [L] ASSUMPTION
**Evidence:** presentation/advisory disclaimer text; never tested (no stress scenario in market-advisor).
**Fix:** either test with historical crisis windows (2020, 2022) or soften wording.

## G-20 · Crypto domain absent from advisor — [L] REC (by design)
**Evidence:** advisor is traditional-only; suite has crypto overlays compiled and ready.
**Fix:** only after traditional run survives live contact (per agreed sequence).

---

### Rollup
- Confirmed defects: 15 (3 Critical, 5 High, 6 Medium, 1 Low)
- Unverified assumptions: 4 (2 High, 1 Medium, 1 Low) — all declared by the project itself except G-19
- Recommendations only: 1 (G-20)
- Verified-OK highlights: knowledge/model separation; engine determinism given vintage; fail-closed refusals; suite test health (651/651); guide currency; domain isolation.