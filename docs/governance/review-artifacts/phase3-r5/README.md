# NECOIN Phase 3 R5 Review Artifacts

**Purpose:** independent review of NECOIN Phase 3 corrective revision R5
without publishing the implementation commits. This branch contains review
artifacts ONLY: no implementation source, no R4/R5 implementation commits.

## Provenance

| Field | Value |
|---|---|
| Source implementation commit (R5) | `191a0d2e643f929fcf6229682ee31db79287116c` |
| Parent of R5 | `b93d85d8a57059834c26fbd8e33961e0ba93e05c` (R4, local only, unpublished) |
| Implementation branch | `phase3/point-in-time-data-integrity` (local only; NOT published by this task) |
| This artifact branch base | `d718f65c719bcbe2a0ae378ba73114c9f1d43fef` (published R3) |
| Artifact branch | `review/phase3-r5-artifacts` |

R5 was committed locally on 2026-12-25 and has NOT been pushed. The R5
patch is a single-commit `git format-patch -1` export: it represents ONLY
the R5 delta over R4. The R4-to-R5 history lives on the unpublished
implementation branch; the R4 patch is published separately on
`review/phase3-r4-artifacts`.

## Artifacts

| File | Description |
|---|---|
| `necoin-r5.patch` | `git format-patch -1 --stdout 191a0d2e643f929fcf6229682ee31db79287116c`, exported 2026-12-25. Header: `From 191a0d2e643f929fcf6229682ee31db79287116c`. Original contents preserved (58,112 bytes). |
| `necoin-r5-advisor-testlog.txt` | Raw log of `pytest market-advisor/tests -q` on the R5 tree. Summary line: `300 passed in 41.16s`. Exit code 0. |
| `necoin-r5-promptsuite-testlog.txt` | Raw log of `pytest prompt-suite/tests -q` on the R5 tree (run with `-o addopts=` because the suite's own `pytest.ini` sets `-q` and suppresses the summary line). Summary: `651 passed in 300.38s (0:05:00)`. Exit code 0. |
| `PHASE_3_POINT_IN_TIME_DATA_INTEGRITY_REPORT.md` | The R5-version governance report, extracted verbatim from commit `191a0d2` (`git show 191a0d2:docs/governance/PHASE_3_POINT_IN_TIME_DATA_INTEGRITY_REPORT.md`). |

## Test commands, exit codes, totals (as recorded in the original logs)

- `pytest market-advisor/tests -q` → **300 passed**, exit code 0.
- `pytest prompt-suite/tests -q` → **651 passed**, exit code 0.

## Notes and limitations

- The R5 advisor log (430 bytes) is a `-q` tail capture; the prompt-suite
  log used `-o addopts=` to restore the summary line suppressed by the
  suite's double-quiet `pytest.ini`. Both were run on the R5 tree; neither
  log was edited or truncated after capture.
- The R5 report states Phase 3 is NOT yet accepted. Nothing here grants or
  implies acceptance.
- Patch and log contents are preserved exactly as originally exported; no
  regeneration, editing, or truncation was performed.
- The R5 patch covers only the R5 delta (its parent is R4). To review R5 in
  full context, apply it on top of the R4 patch published on
  `review/phase3-r4-artifacts`.