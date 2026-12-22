# NECOIN audit & roadmap — review branch

**Branch:** `review/necoin-audit-roadmap` · **Date:** 2026-12-22
**Purpose:** documentation-only publication of NECOIN's independent architecture and
implementation audit (Assignment 001) so it can be reviewed, referenced, and analyzed
without touching source code.

## Documents

| File | Contents |
|---|---|
| `NECOIN_AUDIT_REPORT.md` | Full audit: repository integrity, prompt-suite architecture, market-advisor engine analysis, quantitative validity, AI/model separation, missing capabilities. Carries a Rev. 2 revision note and marked inline corrections. |
| `NECOIN_GAP_REGISTER.md` | 20 findings (G-01…G-20) with evidence, impact, and proposed fixes. Severity labels corrected in place per the agreed addendum; original labels preserved in git history. |
| `NECOIN_RECOMMENDED_ROADMAP.md` | Phased remediation plan (Phase 0–4) with exit gates and dependencies. Withdrawn items (blanket git-init, numeral matching) marked superseded with pointers to the Rev. 2 corrections. |
| `NECOIN_SEVERITY_ADDENDUM.md` | Reviewer-agreed severity table, escalation triggers, dependency map, implementation boundaries. |
| `NECOIN_METHODOLOGICAL_ADDENDUM_REV2.md` | **New (Rev. 2):** owner-review corrections C-1…C-9 — severity reconciliation, Sandy-closure correction, point-in-time integrity distinctions, horizon-aware evaluation, LLM numerical-output boundary, safe git baseline, hash-manifest correction, dependency updates, classification key. |
| `market-advisor/.audit_baseline_hashes.txt` | Rev. 2 integrity manifest: full SHA-256 digests for all 14 market-advisor files, with algorithm, coverage, exclusions, and verification procedure documented in-file. The original 16-char-prefix manifest remains in git history at 310e9a7. |

## Revision history

- **Rev. 2 (2026-12-22):** documentation-only corrections from the independent owner review of commit `310e9a7`. See `NECOIN_METHODOLOGICAL_ADDENDUM_REV2.md`. No application, prompt-suite, configuration, dependency, dataset, or runtime file changed; no implementation started.
- **Rev. 1 (2026-12-22, commit `310e9a7`):** original publication of the Assignment 001 audit deliverables.

## Status

- **Implementation has NOT been authorized.** No Layer 0/1/2 remediation work has begun.
- The local NECOIN workspace remains under version control **only after** this publication;
  the audited tree itself was not committed to any branch other than this documentation branch.
- No source code, configuration, credentials, or datasets are published here.

Published from the audited working tree on 2026-12-22.