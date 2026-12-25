# NECOIN Phase 3 R7 Review Artifacts

**Purpose:** independent review of NECOIN Phase 3 corrective revision R7.
These are REVIEW ARTIFACTS, not an implementation deployment. The R7
implementation branch `phase3/point-in-time-data-integrity` remains LOCAL
and unpublished; this artifact branch is the only R7-related branch
published, per the owner's publication instruction.

## Provenance

| Field | Value |
|---|---|
| R7 implementation commit | `aaa81143ecc0da6e1c974a47fc7306637891790f` |
| R7 parent (R6 follow-up docs) | `ddbd34d206c577f8c02632d1ea3c466b7ef6632e` |
| R6 implementation commit | `5100e51f7a3cdd1091f55ac1389e3522b80e8c83` |
| R6 follow-up documentation commit | `ddbd34d206c577f8c02632d1ea3c466b7ef6632e` |
| R6 review-artifact publication commit | `dec19c1a9d5a520f5dc8c128395b5f1bf6cd352c` |
| R6 artifacts URL | https://github.com/Emne-Eiji/Necoin/tree/dec19c1a9d5a520f5dc8c128395b5f1bf6cd352c/docs/governance/review-artifacts/phase3-r6 |
| This artifact branch | `review/phase3-r7-artifacts` |
| This artifact branch base | `d718f65c719bcbe2a0ae378ba73114c9f1d43fef` (published R3, per the R4/R5/R6 convention) |

NOTE: the R6 artifact README stated its artifacts were "local and
unpublished". That claim was accurate when written but is now stale: the
R6 artifacts were subsequently published at `dec19c1` on
`review/phase3-r6-artifacts`. The published R6 artifacts are NOT altered;
this R7 README records the accurate provenance chain instead.

## Artifacts

| File | Description |
|---|---|
| `necoin-r7.patch` | `git format-patch -1 --stdout aaa81143ecc0da6e1c974a47fc7306637891790f`. Header: `From aaa81143ecc0da6e1c974a47fc7306637891790f`, subject `fix(integrity): Phase 3 corrective revision R7`. Exactly the R7 delta over its parent `ddbd34d` (which itself descends from R6 `5100e51`); NOT a cumulative R3-to-R7 patch. 77,736 bytes; SHA-256 `00a1715cfca63cb4c3506af1645060c1ca81692903df566622d687c8c1d990fe`. Original bytes preserved. |
| `necoin-r7-advisor-testlog.txt` | Raw log of `pytest market-advisor/tests -q -o addopts=` on the final R7 tree. Summary: `359 passed in 40.62s`, `exit: 0`. 439 bytes; SHA-256 `e69b4a770bb6d1b646e7bc996a327f3db3c6b53b4a1114ae14474839ee6116dd`. |
| `necoin-r7-promptsuite-testlog.txt` | Raw log of `pytest prompt-suite/tests -q -o addopts=` on the final R7 tree. Summary: `651 passed in 271.61s (0:04:31)`, `exit: 0`. 855 bytes; SHA-256 `2397343487583b1b53bb5878740ba87dc344ee3f98c81abe15a3c808ee2291b1`. |
| `PHASE_3_POINT_IN_TIME_DATA_INTEGRITY_REPORT.md` | The R7-version governance report, extracted verbatim from commit `aaa8114` (`git show aaa8114:docs/governance/PHASE_3_POINT_IN_TIME_DATA_INTEGRITY_REPORT.md`). |
| `README.md` | This manifest. |

## Patch scope (exact)

The patch is the single R7 commit: nine files, +1,016/-170:

- `market-advisor/corporate_actions.py`: scope evaluated from identity
  before timestamp processing (Finding 1); `extraction_identity` block
  added to every event report (Finding 3).
- `market-advisor/snapshot_store.py`: `neco-snapshot-4` /
  `neco-snapshot-store-4` with exact pairing; historical v3 validated
  under its own contract; identity binding enforced at capture and on
  load (Findings 2, 3).
- `market-advisor/tests/test_phase3_r7_scope_schema_binding.py` (new):
  34 tests covering all four findings.
- Four existing test files: stale expectations updated for intentional
  R7 behavior only (capture writes v4; the R6 conflation test corrected
  to R7 semantics; an R5 test no longer expects `original_timestamp_int`
  on out-of-scope events). No test weakened, skipped, or deleted.
- `docs/governance/PHASE_3_POINT_IN_TIME_DATA_INTEGRITY_REPORT.md`: R7
  section, corrected provenance chain, lineage.

## Test commands, exit codes, totals (as recorded in the original logs)

- `pytest market-advisor/tests -q -o addopts=` → **359 passed**, exit 0.
- `pytest prompt-suite/tests -q -o addopts=` → **651 passed**, exit 0.

Both runs were executed by the implementation agent on the final R7 tree
after the last code change; no reviewer execution is claimed. The
`-o addopts=` override is required for both suites to retain their summary
lines (the prompt suite's own `pytest.ini` sets `-q`). `git diff --check`
on the R7 commit: clean (exit 0). Secret scan of the staged diff: clean.

## Known limitations

- The verified timestamp convention remains AAPL / NMS / America/New_York
  only (probe evidence, 60/60 live events); no universal Yahoo convention
  is claimed.
- Historical v3 snapshots remain valid but are NOT R7-compliant: they lack
  the identity binding, and that is reported honestly rather than patched.
- Yahoo remains the sole data source; vintage, corporate-action timing,
  and universe integrity stay UNRESOLVED.
- No calibrated-forecasting or point-in-time vintage claim is made.
- The implementation branch was NOT pushed; origin's
  `phase3/point-in-time-data-integrity` remains at R3 (`d718f65`).

## Status

Phase 3 acceptance is NOT claimed. Phase 4 is NOT authorized or started.