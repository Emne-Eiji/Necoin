# NECOIN Phase 3 R4 Review Artifacts

**Purpose:** independent review of NECOIN Phase 3 corrective revision R4
without publishing the implementation commits. This branch contains review
artifacts ONLY: no implementation source, no R4/R5 implementation commits.

## Provenance

| Field | Value |
|---|---|
| Source implementation commit (R4) | `b93d85d8a57059834c26fbd8e33961e0ba93e05c` |
| Parent of R4 | `d718f65c719bcbe2a0ae378ba73114c9f1d43fef` (R3, published) |
| Implementation branch | `phase3/point-in-time-data-integrity` (local only; NOT published by this task) |
| This artifact branch base | `d718f65c719bcbe2a0ae378ba73114c9f1d43fef` (published R3) |
| Artifact branch | `review/phase3-r4-artifacts` |

R4 was committed locally on 2026-12-24 and has NOT been pushed. R5
(`191a0d2e643f929fcf6229682ee31db79287116c`) is stacked on R4 locally and is
reviewed separately on `review/phase3-r5-artifacts`.

## Artifacts

| File | Description |
|---|---|
| `necoin-r4.patch` | `git format-patch -1 --stdout b93d85d8a57059834c26fbd8e33961e0ba93e05c`, exported 2026-12-24. Header: `From b93d85d8a57059834c26fbd8e33961e0ba93e05c`. Original contents preserved (59,132 bytes). |
| `necoin-r4-advisor-testlog.txt` | Raw log of `pytest market-advisor/tests -q` on the R4 tree. Summary line: `277 passed in 37.64s`. Exit code 0. |
| `necoin-r4-promptsuite-testlog.txt` | Raw log of `pytest prompt-suite/tests -q` on the R4 tree (run with `-o addopts=` because the suite's own `pytest.ini` sets `-q` and suppresses the summary line). Summary: `651 passed in 254.12s (0:04:14)`. Exit code 0. |
| `PHASE_3_POINT_IN_TIME_DATA_INTEGRITY_REPORT.md` | The R4-version governance report, extracted verbatim from commit `b93d85d` (`git show b93d85d:docs/governance/PHASE_3_POINT_IN_TIME_DATA_INTEGRITY_REPORT.md`). It is the report as committed with R4; the R5 report supersedes it and lives on the R5 artifact branch. |

## Test commands, exit codes, totals (as recorded in the original logs)

- `pytest market-advisor/tests -q` → **277 passed**, exit code 0.
- `pytest prompt-suite/tests -q` → **651 passed**, exit code 0.

## Notes and limitations

- The R4 logs were captured with the plain `-q` invocation; the prompt-suite
  log's final summary line appears because that run used `-o addopts=` to
  override the suite's double-quiet `pytest.ini`. This is documented, not a
  content change.
- The R4 report states Phase 3 is NOT yet accepted. Nothing here grants or
  implies acceptance.
- Patch and log contents are preserved exactly as originally exported; no
  regeneration, editing, or truncation was performed.