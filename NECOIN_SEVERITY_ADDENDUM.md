# NECOIN SEVERITY ADDENDUM & DEPENDENCY MAP — Assignment 001 (Rev. 1)
**Date:** 2026-12-22 · Addendum to `NECOIN_AUDIT_REPORT.md` and `NECOIN_GAP_REGISTER.md` · **Rev. 2 note (2026-12-22):** the agreed table in §1 has now been propagated into the audit report and gap register (labels corrected in place; original labels preserved in git history at 310e9a7). Conditional escalation criteria in §2 remain in force. Methodological corrections beyond severity: see `NECOIN_METHODOLOGICAL_ADDENDUM_REV2.md`.
**Status:** severity classifications agreed with reviewer; read-only baseline preserved. **No implementation authorized.** No files were modified, no Git initialized, no dependencies installed, no configuration changed in producing this document.

---

## 1. Agreed severity table (final for this review)

| Gap | Final severity | Rationale (reviewer) | Supporting evidence (audit) |
|---|---|---|---|
| G-01 No version control | **High** | Weakens change control, reproducibility, recovery; does not itself invalidate the forecasting mathematics. | `git rev-parse` fails at root and `prompt-suite/`; no `.git` in tree (142 files inventory). |
| G-02 No out-of-sample validation | **Critical** | Predictive validity has not been established; generalization beyond construction data is unproven. | No backtest/train-test/prediction-log code in `market-advisor/`; all distributions fit and reported on full history (`engine.horizon_table`). |
| G-03 Zero advisor tests | **Critical** | Core calculations and advisory behavior lack automated verification. | Recursive search: no `test_*` in `market-advisor/`; contrast 651 passing tests in `prompt-suite/`. |
| G-04 Data vintage pinning | **High** | No look-ahead identified in the current implementation; explicit vintage pinning still needed for reproducible historical research. | PIT filter verified: fetch with `as_of=2020-01-15` returned 0 rows after that date (n=2,028, last row 2020-01-15). Residual risk is provider-side restatement (two same-day fetches differed on the live close: 341.37→341.39) and unpinned adjustment policy. |
| G-07 LLM numerical influence | **High** | Architecture prevents the LLM from influencing numerical outputs; retain as governance/regression-control requirement, not an established integrity breach. | `server.py` builds the evidence bundle and returns model text verbatim; no code path lets model output enter `engine.py`; knowledge store is read-only to the server (`server.py` lines 34, 40–43). Residual gap: no post-hoc output validator (prompt-level constraint only). |
| G-08 API authentication | **High — elevated. Critical before any non-loopback deployment.** | Loopback-only reduces exposure, but credentials can still be exposed and config writes are consequential. | `server.py` binds `127.0.0.1` (line 220); no auth/origin/CSRF logic (string search); `/api/model` accepts writes and can redirect `base_url`, which would exfiltrate the key as a Bearer token. |

**Failure-class separation (reviewer):** G-02/G-04 threaten validity of the financial evidence; G-03 threatens software correctness; G-08 threatens security and operational integrity. Different classes, all must be addressed.

## 2. Escalation triggers (conditions that re-raise severity)

| Gap | Escalates to | If |
|---|---|---|
| G-04 | Critical | Any evidence that historical inputs can contain information unavailable at the simulated decision time (e.g. a backtest harness that reads restated/unfiltered provider data), or if snapshots show silent historical restatements. |
| G-07 | Critical | Any finding that the LLM can silently influence numerical forecasts, alter validated knowledge, or bypass governance gates (e.g. a code path where synthesis text is parsed back into figures or config). |
| G-08 | Critical | Any deployment beyond strict loopback, any exposure of credentials/sensitive data, or any remotely reachable instance. |
| G-01 | Critical | Any lost or corrupted work with no recovery path (first real accident). |
| G-02/G-03 | — | Already Critical; de-escalation only on evidence (calibrated ledger results; green test suite with rejection tests). |

## 3. Dependency map (order follows technical prerequisites, not severity)

```
Layer 0 — containment (unblocks everything else)
  R-0.1 git init .................. none (first move; makes all later work recoverable)
  R-0.3 server auth ............... none (independent; contains G-08 exposure)

Layer 1 — establish mathematical behavior (engineering verification)
  R-1.1 advisor test suite ........ R-0.1 (baseline to diff against)
        tests engine.quantiles, regime labels, PIT filter, refusals, API contracts
        BLOCKER for: R-2.3. Per reviewer: the ledger/backtest must not be trusted
        merely because it is implemented; the engine's math is established by tests FIRST.
  R-1.2 vintage pinning + snapshots  R-0.1
        pins G-04 residual risk; prerequisite for any honest backtest input
  R-1.3 calendar/gap validation ..... independent; feeds R-1.1 test fixtures
  R-1.5 LLM output validator ......... independent; regression-tests the G-07 boundary
  R-1.6 knowledge/code reconciliation  R-1.1 (a test proves "reserved vs active" claims)

Layer 2 — verify evaluation methodology (financial-model validation)
  R-2.2 statistical honesty pass ..... R-1.1 (tests prove the corrected statistics)
        effective-n, block bootstrap; changes what n means BEFORE any scoring uses it
  R-2.3 walk-forward backtest ........ R-1.1 + R-1.2 + R-1.3 + R-2.2 (all four)
        honest engine + pinned data + clean calendar + honest statistics, in that order
  R-2.1 prediction ledger ............ R-1.1, R-1.5 (logged predictions carry validator results)
  R-2.4 calibration decision rule .... R-2.1 + R-2.3 (rule written after methodology verified)

Layer 3 — product capabilities (only after Layer 2 exit gates)
  R-3.1 news pipeline, R-3.2 knowledge change control, R-3.3 live-model driver,
  R-3.4 surveillance, R-3.5 discovery, R-3.6 web UX
  (each depends on the layer beneath it; R-3.3 additionally depends on prompt-suite
   live-driver work and G-16/G-17 assumption resolution)

Layer 4 — crypto domain
  R-Phase4 ................ traditional ledger shows calibrated performance ≥1 quarter
```

**Key reviewer constraint, recorded:** *"Do not treat the prediction ledger and walk-forward backtest as trustworthy merely because they have been implemented. First establish the advisor's mathematical behavior through tests, then verify the historical data and evaluation methodology, and only then use the results to assess predictive performance."* → R-2.3 is hard-blocked on R-1.1, R-1.2, R-1.3, R-2.2.

## 4. Implementation boundaries

| Boundary | Contents | Authorization state |
|---|---|---|
| **Immediate containment** | R-0.1 (git baseline), R-0.3 (loopback auth). No behavioral change to engine or knowledge. | Pending explicit authorization |
| **Engineering verification** | R-1.1–R-1.6: tests, vintage pinning, calendar checks, output validator, knowledge reconciliation. Proves software correctness; changes no financial claims. | Pending |
| **Financial-model validation** | R-2.1–R-2.4: ledger, statistical honesty pass, walk-forward backtest, calibration rule. Produces the first admissible evidence about predictive performance. | Pending; gated on engineering layer |
| **Product build** | Layer 3–4 items. | Pending; gated on validation layer |

## 5. Review disposition

- Read-only audit baseline: **preserved.** No source file, manifest, prompt, dependency, or configuration was modified during the audit or this addendum. The only writes were the four deliverable documents at the NECOIN root.
- The three original reports remain unmodified; this addendum supersedes only the severity labels in §G-01…G-08 of the register, per the agreed table above.
- Next step belongs to the reviewer: approve (or amend) an implementation sequence. No phase is started without explicit authorization.