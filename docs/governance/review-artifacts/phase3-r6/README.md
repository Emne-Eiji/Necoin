# NECOIN Phase 3 R6 Review Artifacts

**Purpose:** independent review of NECOIN Phase 3 corrective revision R6
without publishing the implementation commits. This directory contains
review artifacts ONLY: no implementation source, no R4/R5/R6 implementation
commits. **These artifacts are LOCAL and UNPUBLISHED**; no R6 artifact
branch has been created or pushed.

## Provenance

| Field | Value |
|---|---|
| Source implementation commit (R6) | `5100e51f7a3cdd1091f55ac1389e3522b80e8c83` |
| Parent of R6 (R5) | `191a0d2e643f929fcf6229682ee31db79287116c` |
| Source branch | `phase3/point-in-time-data-integrity` (local only; NOT pushed) |
| Published implementation tip | `d718f65c719bcbe2a0ae378ba73114c9f1d43fef` (R3, on origin) |

R6 was committed locally on 2026-12-25 as a normal child of R5. Neither R5
nor R6 has been pushed. A follow-up documentation commit
(`ddbd34d206c577f8c02632d1ea3c466b7ef6632e`, parent `5100e51`) records the
exact R6 SHA in the governance report lineage section; it is also local.

## Artifacts

| File | Description |
|---|---|
| `necoin-r6.patch` | `git format-patch -1 --stdout 5100e51f7a3cdd1091f55ac1389e3522b80e8c83`, exported 2026-12-25. Header: `From 5100e51f7a3cdd1091f55ac1389e3522b80e8c83`. Original bytes preserved (49,883 B). Single-commit export: the R6 delta over R5 only. |
| `necoin-r6-advisor-testlog.txt` | Raw log of `pytest market-advisor/tests -q -o addopts=` on the final R6 tree. Summary: `324 passed`, exit code 0. |
| `necoin-r6-promptsuite-testlog.txt` | Raw log of `pytest prompt-suite/tests -q -o addopts=` on the final R6 tree. Summary: `651 passed in 257.97s (0:04:17)`, exit code 0. |
| `PHASE_3_POINT_IN_TIME_DATA_INTEGRITY_REPORT.md` | The R6-version governance report, extracted verbatim from commit `5100e51` (`git show 5100e51:docs/governance/PHASE_3_POINT_IN_TIME_DATA_INTEGRITY_REPORT.md`). |

## Files changed by R6 (6)

- `market-advisor/data.py`: requested/provider symbol identity check
  (`verify_symbol_identity`, `_canonical_symbol`) before any
  corporate-action extraction; DataRefused on mismatch/missing/blank/
  non-string symbols with both original values preserved in diagnostics.
- `market-advisor/corporate_actions.py`: `convention_scope_verified`
  initialized False on every normalization path; set explicitly on every
  extracted event; resolved/requires-verified consistency.
- `market-advisor/snapshot_store.py`: structural validation requires the
  boolean field and the consistency rules (0/1 rejected); capture refuses
  events claiming verified scope under an out-of-scope identity; envelope
  timestamps derived from provenance retrieval time (determinism fix).
- `market-advisor/tests/test_phase3_r6_identity_convention.py` (new): 21
  R6 tests.
- `market-advisor/tests/test_data_ingestion.py`: one Phase 1 fixture given
  matching provider metadata (the new gate correctly refuses symbol-less
  payloads); no assertion weakened.
- `docs/governance/PHASE_3_POINT_IN_TIME_DATA_INTEGRITY_REPORT.md`: R6
  findings, corrected fail-closed description, lineage.

## Test commands, exit codes, totals (as recorded in the original logs)

- `pytest market-advisor/tests -q -o addopts=` → **324 passed**, exit code 0.
- `pytest prompt-suite/tests -q -o addopts=` → **651 passed**, exit code 0.

The explicit `-o addopts=` override is required for both suites to retain
their summary lines (the prompt suite's own `pytest.ini` sets `-q`).
`git diff --check` on the R6 commit: clean (exit 0).

## Known limitations

- The verified timestamp convention remains AAPL / NMS / America/New_York
  only; no universal Yahoo convention is claimed.
- No schema version change was needed for R6; the mandatory field is
  additive within `neco-snapshot-3`. Older v1/v2 snapshots keep their
  existing honest classifications and are never reinterpreted as
  R6-compliant.
- Absent-versus-empty event-report semantics are unchanged; `fetch_daily`
  refuses datasets with unresolved events (pre-existing gate) but does not
  refuse merely for being outside the verified convention scope.
- Phase 3 acceptance is NOT claimed; nothing here implies calibrated
  forecasting or point-in-time vintage data.
- The implementation branch has NOT been pushed; no R4/R5/R6
  implementation commit, and no R6 artifact branch, exists on origin.

## Confirmation

The implementation branch `phase3/point-in-time-data-integrity` remains
local at R6 (`5100e51`, plus the documentation follow-up `ddbd34d`). No
push, merge, PR, amend, rebase, or force-push occurred. The published R3
tip and the R4/R5 review-artifact branches are untouched.