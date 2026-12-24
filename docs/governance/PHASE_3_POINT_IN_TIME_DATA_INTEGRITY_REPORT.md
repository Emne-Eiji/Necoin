# NECOIN Phase 3 — Point-in-Time Data Integrity and Snapshot Capture
## (Corrective Revision R2, 2026-12-24)

**Status: COMPLETE locally; publication of this revision pending owner
authorization at the gate in §12. The R1 revision was published at
`de0b757c2d3237f19c2fbfe5a627c53ed7c29021`.**

This report supersedes the R1 report body committed at `de0b757` where the
two disagree. R1 and all prior history are preserved unmodified; R2 adds
commits on top.

---

## 0. R2 findings (what the review identified)

1. **Corporate-action evidence was summarized, not preserved.** The R1
   snapshot persisted only a summary (status, field presence, absent
   categories, event COUNT, admissibility flag). The complete normalized
   report: every extracted event with its original provider record, original
   timestamp, normalized session date, resolution status, malformed entries
   with reasons, and unreviewed categories with raw records: was NOT stored.
2. **Unknown event categories were surfaced but did not affect
   admissibility.** R1 listed unexpected categories without letting them
   block a research window, which could declare a window admissible while an
   unreviewed event type sat unexamined.
3. **Structural validation was shallow.** R1 checked file presence, JSON
   parseability, schema identity, and hashes, but not the row structure,
   date validity/ordering, price positivity, count consistency, or
   first/last-date agreement. A malformed rows collection could pass
   structural checks.

## 1. What R2 changed

### 1.1 Schema evolution (coexisting; never silently upgraded)

| Schema | Price rows | CA evidence | Notes |
|---|---|---|---|
| `neco-snapshot-1` | no | no | summary-only legacy |
| `neco-snapshot-2` | yes (replayable) | summary only | price-replayable, research context NOT complete |
| `neco-snapshot-3` | yes | **complete** | current writes; store `neco-snapshot-store-3` |

Five DISTINCT properties are reported separately by the verifier:
`structural_valid`, `content_intact`, `replayable` (price rows),
`research_context_complete` (CA evidence intact), and `admissible`.

### 1.2 Complete evidence persisted (`neco-snapshot-3`)

`corporate_action_evidence` stores the exact normalized report produced by
the ingestion/admissibility logic: events field presence/status, requested
categories, categories absent from the response, every extracted event
(category, original provider record, original timestamp + timestamp key,
normalized exchange-session date, resolution status and reason, dividend
amount/currency, split ratio/numerator/denominator, capital-gain
amount/currency), malformed entries with reasons, and unreviewed/unknown
categories WITH their raw records. No count-only summary is stored as a
substitute.

### 1.3 Hash coverage (precise)

- `rows_payload_sha256`: canonical JSON of the stored rows.
- `content_sha256`: canonical(provenance) + "|" + canonical(rows): covers
  price rows and provenance only.
- `research_context_sha256` (v3): canonical JSON of
  {corporate_action_evidence, instrument_identity (including exchange
  timezone), calendar_identity}.
- `stored_payload_sha256`: payload bytes, recorded in the manifest.
- `manifest_sha256`: manifest with the self-hash field removed.

The verifier recomputes each from stored data and detects alteration of
event records, original timestamps, normalized dates, event categories,
malformed records, and exchange timezone. These detect corruption; they do
NOT protect against an attacker who rewrites and recomputes every hash
(standing local-disk threat-model limitation).

### 1.4 Unknown-category policy

`UNDERSTOOD_EVENT_CATEGORIES = {dividends, splits, capitalGains}` is the
documented allowlist. Any other category: preserved with raw records,
classified `unreviewed_unknown`, and treated as potentially material:
`events_in_window` and `outcome_admissibility` fail closed whenever an
unknown category is present, regardless of its position in the window.
A category is never marked understood merely because it was absent from one
live response. Known-category behavior, missing-vs-empty distinction, and
malformed fail-closed behavior are unchanged.

### 1.5 Hardened structural validation

For v3 the verifier additionally validates: required payload and manifest
fields; schema/store-schema version pairing; rows as two-element records;
ISO 8601 dates, strictly ascending and unique; numeric, finite, positive
prices; `n_rows` agreement; first/last-date agreement with the stored rows;
CA evidence presence and type. A malformed snapshot never crashes
verification: the verifier returns `ok: false` with precise reasons,
`structural_valid: false` / `content_intact: false` as appropriate,
`replayable: false` when rows cannot safely load, and
`research_context_complete: false` when evidence is incomplete. (One real
crash found and fixed by the hostile-input test: a non-dict
`corporate_action_evidence` raised `AttributeError` in the admissibility
pass.)

## 2. R1 corrections restated (unchanged from R1)

- Snapshots are replayable (v2+) and, since R2, research-context complete
  (v3): rows and full CA evidence reload offline.
- Return basis: split-adjusted price return, **dividend-exclusive**
  (`indicators.quote[0].close`); `adjclose` deliberately not consumed.
  Phase 2 results keep their original price-return interpretation and are
  NOT total return.
- Real Yahoo events structure parsed (dict-of-dicts keyed by epoch-string
  timestamps); dates normalized via the provider's exchange timezone;
  fail-closed on unresolved/malformed events.
- Exchange identity from provider metadata only: AAPL/MSFT are
  NMS / NasdaqGS / America/New_York; never hard-coded NYSE; absent
  metadata becomes explicit unknowns.
- Transaction-safe capture: temp sibling -> verify -> atomic rename; an
  incomplete directory is never accepted as a duplicate.

## 3. Data vintage (unchanged)

All data remain `historical_retrospective_adjusted`. Storing does not make
a retrospective pull point-in-time. Vintage stays a separate, honestly
reported property in every verification report.

## 4. Tests and exact results

- `pytest market-advisor/tests -q` → **210 passed** (R1 baseline 176 + 34
  new R2 tests in `tests/test_phase3_r2_evidence_integrity.py`: evidence
  round-trip, original records/timestamps/normalized dates preserved,
  malformed preservation, unknown-category preservation and fail-closed
  admissibility, allowlist explicitness, missing-vs-empty distinction,
  research-context hash detection of dividend/split-ratio/unknown-category/
  timezone alterations, v1/v2 honest classification, backward-compatible v2
  row loading, and structural validation: missing fields, wrong row types,
  invalid/duplicate/unsorted dates, zero/negative prices, count
  inconsistency, incorrect first/last date, corrupt JSON, missing manifest,
  manifest schema mismatch, and a hostile-input sweep proving the verifier
  never raises). Two existing R1 tests were updated where R2 intentionally
  changes behavior (schema version now v3; legacy admissibility wording);
  no test was weakened, skipped, or deleted.
- `pytest prompt-suite/tests -q` → 651 passed, exit 0 (baseline unchanged; no prompt-suite file touched by R2).
- Live supplemental (2026-12-24): AAPL captured as `neco-snapshot-3`
  (`content_sha256 845f1fd62dd1…`), verify → `ok: true`,
  `research_context_complete: true`, 60 events preserved (58 dividends +
  2 splits, `capitalGains` reported absent, no unexpected categories),
  offline evidence reload confirmed; the earlier v2 snapshot on disk still
  verifies as `replayable: true, research_context_complete: false` and was
  not upgraded.

## 5. Known remaining limitations

- Yahoo remains the sole source; vintage, corporate-action timing, and
  universe integrity stay UNRESOLVED and labelled.
- `capitalGains` is requested but Yahoo does not always return it; absence
  is reported, never denied.
- The allowlist covers only the three known categories; a future category
  must be explicitly reviewed before it can be understood.
- Event-date normalization depends on the provider supplying a timezone;
  without it events stay unresolved (fail closed).
- The evaluation pkl cache carries no retrieval-time provenance.
- Storage is local disk; hashes detect corruption, not a rewriting attacker.
- `vintage_verified` remains unreachable without independent as-of evidence.

## 6. Commit lineage

- `02df035` Phase 0 baseline (`baseline/local-project`)
- `c0b0826` audit documentation (`review/necoin-audit-roadmap`)
- `8460b2d`, `492be05` Phase 1 (`phase1/advisor-integrity`)
- `c210d23`, `1058ec1` Phase 2 + reconciliation
  (`phase2/prediction-ledger-walk-forward`)
- `009c6a1` Phase 3 original
- `de0b757` Phase 3 corrective R1: **PUBLISHED** to origin
- **R2**: new commit(s) on `phase3/point-in-time-data-integrity` stacked on
  `de0b757`; publication status: pending owner authorization (§12). Not
  pushed until separately authorized.

## 7. Confirmations

- No Phase 0/1/2 branch, ledger record, protocol, or result modified.
- No amended, reset, rebased, or rewritten commits; R1 intact.
- No older snapshot silently upgraded; v1/v2 on disk keep their honest
  classifications.
- No Phase 4 work: no shadow forecasting, trading, surveillance, LLM
  integration, crypto, new dependencies (stdlib only), scheduler, or
  dashboard changes.
- No provenance classification upgraded; no total-return switch made.

## 8. Phase 4 prerequisites

Unchanged, plus: any prospective capture program should reuse the v3
evidence-preservation and unknown-category policy rather than reinvent
