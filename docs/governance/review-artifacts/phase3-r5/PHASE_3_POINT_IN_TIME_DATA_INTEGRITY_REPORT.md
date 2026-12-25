# NECOIN Phase 3 — Point-in-Time Data Integrity and Snapshot Capture
## (Corrective Revision R5, 2026-12-25)

**Status: COMPLETE locally; publication of this revision pending owner
authorization. Published so far: R1 at `de0b757c2d3237f19c2fbfe5a627c53ed7c29021`,
R2 at `3f67954bd675b58b3a5fe527abd0ab6dea912477`, R3 at
`d718f65c719bcbe2a0ae378ba73114c9f1d43fef`. R4 (`b93d85d8a57059834c26fbd8e33961e0ba93e05c`)
is committed locally and NOT published; this R5 revision is a new commit on
top of R4 (R4 was not amended or rewritten). Phase 3 is NOT yet accepted.**

This report supersedes the R4 report body committed at `b93d85d` where the
two disagree. R1-R4 and all prior history are preserved unmodified; R5
adds commits on top.

---

## 0-pre. R5 findings (what this revision corrects)

The R4 review identified that the 09:30 exchange-local convention was
accepted whenever a timestamp corresponded to 09:30 in the SUPPLIED
timezone. That generalizes the convention to any exchange timezone, while
the evidence covers only AAPL / NasdaqGS / America/New_York. R5 makes
convention eligibility depend on the VERIFIED INSTRUMENT/EXCHANGE IDENTITY,
never on a timezone alone:

1. `VERIFIED_CONVENTION_SCOPE = {("AAPL", "NMS", "America/New_York")}` is
   the explicit evidence-backed scope set. Extending it is a deliberate,
   evidenced decision, not an accident of supplying a timezone string.
2. `_normalize_ts` now takes `symbol` and `exchange_code` and refuses any
   combination outside the verified scope BEFORE conversion: the event is
   left unresolved with a precise reason; no date is ever guessed.
3. `extract_events` threads `symbol`/`exchange_code` through; the
   production path (`data.fetch_daily`) supplies them from provider
   metadata only (`extract_exchange_identity`). A fetch of a symbol outside
   the verified scope now FAILS CLOSED (DataRefused) instead of dating
   events by borrowed evidence.
4. Each normalized event carries `convention_scope_verified`, so the
   evidence basis is auditable per record.
5. Original provider records and timestamps are preserved in every
   unresolved case (verified by tests and the corrected demonstration).

Regression coverage (`tests/test_phase3_r5_convention_scope.py`, 22 tests):
verified AAPL resolves in winter (14:30 UTC) and summer (13:30 UTC); a
different symbol on the same timezone does not inherit; a different exchange
at its own 09:30 stays unresolved; timezone alone never grants the
convention; nine missing/inconsistent identity combinations fail closed;
unusable timezone fails closed even inside the verified pairing; originals
preserved across all scope variants; report status and admissibility stay
honest under the gate.

The offline demonstration (`out/_demo_scope_safety.py`) was corrected: its
New York example previously used an off-by-one-hour timestamp that failed to
resolve; it now uses verified market-open instants (2024-01-16 09:30 EST =
14:30 UTC; 2024-07-16 09:30 EDT = 13:30 UTC) and demonstrates successful
resolution alongside the four fail-closed cases.

## 0a. R4 findings (what R4 corrected; retained for lineage)

1. **Seasonal UTC-offset reversal in R3 documentation.** R3 stated
   "13:30 UTC in winter (09:30 EST) and 14:30 UTC in summer (09:30 EDT)".
   That is backwards. The correct conversions for a 09:30
   America/New_York market-open instant are:
   - Winter EST (UTC-5): 09:30 EST = **14:30 UTC**
   - Summer EDT (UTC-4): 09:30 EDT = **13:30 UTC**
   The underlying conversion code was always correct (it converts to the
   exchange timezone, which handles both offsets via zoneinfo); the error
   was in the documented descriptions. R4 corrects every contradictory
   comment, the `EVENT_DATE_CONVENTION` constant, the test docstrings, and
   this report. The R3 test that asserted 13:30 UTC twice has been
   replaced with explicit winter (14:30 UTC) and summer (13:30 UTC)
   assertions on real market weekdays.
2. **Convention scope was overstated.** The probe evidence covers AAPL /
   NasdaqGS / America/New_York only. It is not extrapolated to other
   exchanges or tickers. The convention constant now states the scope.
3. **Fail-closed rule broadened.** R3 only refused midnight-UTC markers.
   R4 refuses ANY timestamp that is not an exchange-local 09:30 market-open
   instant, because the documented convention does not independently
   establish that an arbitrary local timestamp (e.g. 23:30) is a valid
   provider event timestamp. Such events are left unresolved with a
   precise reason; original timestamps and keys are preserved; the research
   window fails closed.
4. **Nested evidence validation was shallow.** R3 checked selected top-level
   fields and a few event attributes. R4 validates the complete nested
   contract: category-list string validity; every event's category,
   original record, original timestamp, timestamp key, normalized date,
   resolution flag, and date-convention identifier; resolved events must
   carry a valid ISO date, unresolved events must carry a precise reason
   and NO date; malformed records must be objects with meaningful reasons;
   status must agree with the presence/absence of records (absent must not
   claim present/empty; empty must contain no events; extracted must
   contain valid events; malformed reports must preserve malformed
   records); the exchange timezone must be a valid non-empty string or
   None only when the status permits it.
5. **Manifest triple consistency was incomplete.** R3 enforced snapshot→
   store pairing but not payload-vs-manifest snapshot_schema agreement or
   hash-field type/emptiness validation. R4 enforces the exact triple
   (payload snapshot_schema, manifest snapshot_schema, manifest
   manifest_schema), validates all hash fields as present, non-empty,
   64-char lowercase hex, and rejects every mismatch with a precise reason.
6. **Replayability was too permissive.** R3's `is_replayable()` accepted
   any loadable rows list. R4 requires the full documented structural
   contract: strictly ascending unique ISO dates, numeric finite positive
   prices, and consistent row metadata (n_rows/first/last agreement). An
   empty rows collection is no longer replayable.

### Reproducible probe evidence (sanitized, AAPL, 2026-12-24)

Probe script: `market-advisor/out/_probe_r4_evidence.py` (re-runnable;
live provider required for reproduction, not for automated tests).
Summary: 60 events total; 60/60 non-midnight-UTC; 60/60 at 13:30 or 14:30
UTC; 26 at 14:30 UTC (EST months), 34 at 13:30 UTC (EDT months); 0 events
outside 09:30 exchange-local after conversion.

| category | epoch | UTC datetime | exchange-local (ET) | normalized date |
|---|---|---|---|---|
| splits | 1402320600 | 2014-06-09 13:30:00 | 2014-06-09 09:30:00 EDT | 2014-06-09 |
| splits | 1598880600 | 2020-08-31 13:30:00 | 2020-08-31 09:30:00 EDT | 2020-08-31 |
| dividends | 1352298600 | 2012-11-07 14:30:00 | 2012-11-07 09:30:00 EST | 2012-11-07 |
| dividends | 1360247400 | 2013-02-07 14:30:00 | 2013-02-07 09:30:00 EST | 2013-02-07 |
| dividends | 1344519000 | 2012-08-09 13:30:00 | 2012-08-09 09:30:00 EDT | 2012-08-09 |
| dividends | 1368106200 | 2013-05-09 13:30:00 | 2013-05-09 09:30:00 EDT | 2013-05-09 |

All six round-trip through the project's normalizer to the correct
normalized date with `resolved: true`. Scope: AAPL / NasdaqGS /
America/New_York; NOT a universal convention for every exchange.

## 0b. R3 findings (what R3 corrected; retained for lineage)

1. **Event-date convention was unverified.** The R2 normalizer converted
   UTC event timestamps into the exchange timezone unconditionally. A live
   probe (2026-12-24, all 60 AAPL dividend/split events) established the
   actual convention: Yahoo event timestamps are **exchange-local market
   instants**; none is midnight UTC. [R3 stated the seasonal UTC offsets
   here as "13:30 UTC in winter / 14:30 UTC in summer", which was
   REVERSED; R4 corrects it to 14:30 UTC in winter EST and 13:30 UTC in
   summer EDT. See §0a.1.] The conversion code itself was always correct.
   R3 adds a convention guard: markers outside the evidenced convention are
   detected and left **unresolved** (fail closed), never silently shifted.
   The convention is an explicit documented constant
   (`EVENT_DATE_CONVENTION`) carried in every normalized event.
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

- R5 (current): `pytest market-advisor/tests -q` → **300 passed** (R4
  baseline 278 + 22 new R5 scope tests in
  `tests/test_phase3_r5_convention_scope.py`: scope-set exactness, verified
  AAPL resolution in winter (14:30 UTC) and summer (13:30 UTC),
  same-timezone non-inheritance for other symbols, other-exchange own-09:30
  unresolved, timezone-alone never granting the convention, nine
  missing/inconsistent identity combinations failing closed, unusable
  timezone failing closed inside the verified pairing, original-record
  preservation across all scope variants, UTC-equivalent recording, and
  report-status/admissibility honesty under the gate). Fixtures in the
  R2/R3/R4 suites were moved to the verified AAPL identity where they
  exercise the resolve path, and the `fetch_daily` end-to-end test now
  asserts both the verified resolve path and the unverified-symbol
  fail-closed path. No test weakened, skipped, or deleted.
- R5: `pytest prompt-suite/tests -q` → see the fresh log at the repo root
  (`necoin-r5-promptsuite-testlog.txt`; re-run on the R5 tree).
- R4 baseline (2026-12-24): `pytest market-advisor/tests -q` → 277 passed;
  `pytest prompt-suite/tests -q` → 651 passed, exit 0. R4 details: explicit
  winter 14:30-UTC and summer 13:30-UTC market-open assertions on real
  weekdays; convention-direction constant check; complete nested evidence
  validation (missing date-convention, missing original timestamp,
  resolved-without-ISO-date, unresolved-with-date, unresolved-without-
  reason, unresolved-events-preserved, malformed-record-without-reason,
  status-absent-with-events, status-extracted-with-no-events,
  status-empty-with-events, bad category strings, bad timezone, unknown
  category still blocking); manifest triple consistency (snapshot_schema
  disagreement, correct-manifest-schema-wrong-snapshot-schema, empty
  stored_payload hash, wrong hash type, non-hex hash, missing manifest
  field); replayability semantics (unsorted rows, duplicate dates,
  non-positive price, n_rows mismatch, replayability separate from
  research context, v1/v2 meanings unchanged). The R3 winter/summer test
  was corrected (it asserted 13:30 UTC twice) and the 23:30-local test was
  replaced with a fail-closed assertion; the R2 hostile-input test was fixed
  to capture its baseline once. No test weakened, skipped, or deleted.
- Live supplemental (2026-12-24): the R4 probe re-confirmed the convention
  on 60/60 live AAPL events with the corrected seasonal direction
  (26 EST at 14:30 UTC, 34 EDT at 13:30 UTC; 0 events outside 09:30
  exchange-local); see the sanitized evidence table in §0a. The probe is
  reproducible via `market-advisor/out/_probe_r4_evidence.py`.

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
- `d718f65` Phase 3 corrective R3: **PUBLISHED** to origin
- `b93d85d` Phase 3 corrective R4: committed locally, NOT published
- **R5**: new commit(s) on `phase3/point-in-time-data-integrity` stacked on
  `b93d85d` (R4 NOT amended or rewritten); publication status: locally
  committed, NOT pushed until separately authorized.

## 7. Confirmations

- No Phase 0/1/2 branch, ledger record, protocol, or result modified.
- No amended, reset, rebased, or rewritten commits; R1-R4 intact.
- No older snapshot silently upgraded; v1/v2 on disk keep their honest
  classifications.
- No Phase 4 work: no shadow forecasting, trading, surveillance, LLM
  integration, crypto, new dependencies (stdlib only), scheduler, or
  dashboard changes.
- No provenance classification upgraded; no total-return switch made.
- The R4 fix corrected documentation and tests; the underlying timezone
  conversion code was already correct and was NOT changed to make tests
  pass.
- R5 changed the CONVENTION GATE (identity-scoped eligibility), not the
  conversion arithmetic; the verified AAPL conversion behavior is unchanged
  and still tested for both seasonal offsets.
- Phase 3 acceptance is NOT claimed; this revision awaits owner review.

## 8. Phase 4 prerequisites

Unchanged, plus: any prospective capture program should reuse the v3
evidence-preservation and unknown-category policy rather than reinvent
