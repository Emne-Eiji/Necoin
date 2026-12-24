# NECOIN Phase 3 — Point-in-Time Data Integrity and Snapshot Capture
## (Corrective Revision R3, 2026-12-24)

**Status: COMPLETE locally; publication of this revision pending owner
authorization. The R2 revision was published at
`3f67954bd675b58b3a5fe527abd0ab6dea912477`. R1 was published at
`de0b757c2d3237f19c2fbfe5a627c53ed7c29021`. Phase 3 is NOT yet accepted.**

This report supersedes the R2 report body committed at `3f67954` where the
two disagree. R1, R2, and all prior history are preserved unmodified; R3
adds commits on top.

---

## 0a. R3 findings (what this revision corrects)

1. **Event-date convention was unverified.** The R2 normalizer converted
   UTC event timestamps into the exchange timezone unconditionally. A live
   probe (2026-12-24, all 60 AAPL dividend/split events) established the
   actual convention: Yahoo event timestamps are **exchange-local market
   instants** — 13:30 UTC in winter (09:30 EST) and 14:30 UTC in summer
   (09:30 EDT); none is midnight UTC. The conversion is therefore correct
   for the real convention, but a timestamp that IS a midnight-UTC calendar
   marker would be shifted backwards a day by it. R3 adds a convention
   guard: such markers are detected and left **unresolved** (fail closed),
   never silently shifted. The convention is now an explicit documented
   constant (`EVENT_DATE_CONVENTION`) carried in every normalized event.
2. **Schema/manifest pairing was loose.** The verifier accepted any known
   manifest version for any snapshot version. R3 enforces exact pairings:
   neco-snapshot-1→store-1, -2→store-2, -3→store-3; all six cross-version
   combinations are rejected with a precise reason. Properties
   (replayable, research_context_complete) are derived from the actual
   payload, never inferred from a mismatched manifest.
3. **Structural validation was incomplete.** R3 adds: n_rows must be a
   non-negative integer (bool rejected), equal to the stored rows count;
   first_date/last_date required and exactly matching the canonical rows;
   empty row collections rejected (an empty dataset is not a valid market
   snapshot); nested corporate-action evidence validated field-by-field
   (required types, event record shape, unknown-category classification);
   instrument_identity/calendar_identity/return_basis/quality_report shape
   checks; manifest fields duplicated from the payload must agree.
4. **Synthetic evidence could masquerade as real.** R2's capture substituted
   a synthetic default events report when the ingestion produced none,
   which could yield `research_context_complete: true` from a capture that
   never saw an events payload. R3 refuses the v3 capture outright in that
   case: a genuine "absent" report from the provider is real evidence and
   is accepted; a missing report is not. `research_context_complete` now
   requires BOTH structurally complete evidence AND a matching
   `research_context_sha256`: a matching hash over an incomplete object is
   not proof of complete research context.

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

- `pytest market-advisor/tests -q` → **245 passed** (R2 baseline 210 + 35
  new R3 tests in `tests/test_phase3_r3_semantics_validation.py`:
  event-date convention constant, midnight-UTC markers left unresolved for
  both dividends and splits, winter/summer market-open instants resolving
  to the correct calendar dates, near-midnight and DST-transition stability,
  holiday-dated events resolving honestly, convention carried on every
  event, unresolved events blocking windows, all three valid schema
  pairings, all six invalid cross-version pairings rejected, mismatched
  manifests not inventing properties, n_rows bool/negative/mismatch
  rejection, missing first/last date, empty rows rejected, incomplete
  evidence not claiming complete research context even with a matching
  hash, capture refusing a synthetic default report while accepting a real
  "absent" report, identity/calendar/return-basis/quality shape validation,
  manifest/payload disagreement detection, and a hostile-input sweep proving
  the verifier still never raises). Three existing R2 fixture tests were
  updated to the verified market-open timestamp form (fixture data only;
  no assertion weakened, skipped, or deleted).
- `pytest prompt-suite/tests -q` → **651 passed, exit 0** (background run
  `bg-1798133026634-09bd93`, completed 2026-12-24; baseline unchanged; no
  prompt-suite file touched by R3).
- Live supplemental (2026-12-24): the event-date probe confirmed the
  convention on 60/60 live AAPL events; the project's daily price dates
  (UTC date of the session timestamp) coincide with the exchange-local
  event dates for morning market instants, keeping one calendar-date
  representation.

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
- `3f67954` Phase 3 corrective R2: **PUBLISHED** to origin
- **R3**: new commit(s) on `phase3/point-in-time-data-integrity` stacked on
  `3f67954`; publication status: locally committed, NOT pushed until
  separately authorized.

## 7. Confirmations

- No Phase 0/1/2 branch, ledger record, protocol, or result modified.
- No amended, reset, rebased, or rewritten commits; R1 and R2 intact.
- No older snapshot silently upgraded; v1/v2 on disk keep their honest
  classifications.
- No Phase 4 work: no shadow forecasting, trading, surveillance, LLM
  integration, crypto, new dependencies (stdlib only), scheduler, or
  dashboard changes.
- No provenance classification upgraded; no total-return switch made.
- Phase 3 acceptance is NOT claimed; this revision awaits owner review.

## 8. Phase 4 prerequisites

Unchanged, plus: any prospective capture program should reuse the v3
evidence-preservation and unknown-category policy rather than reinvent
