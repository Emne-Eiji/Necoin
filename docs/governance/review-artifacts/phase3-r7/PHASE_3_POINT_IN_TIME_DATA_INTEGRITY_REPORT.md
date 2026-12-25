# NECOIN Phase 3 — Point-in-Time Data Integrity and Snapshot Capture
## (Corrective Revision R7, 2026-12-25)

**Status: COMPLETE locally; implementation publication pending owner
authorization. Published so far: R1 at `de0b757c2d3237f19c2fbfe5a627c53ed7c29021`,
R2 at `3f67954bd675b58b3a5fe527abd0ab6dea912477`, R3 at
`d718f65c719bcbe2a0ae378ba73114c9f1d43fef`. R4 (`b93d85d8a57059834c26fbd8e33961e0ba93e05c`)
and R5 (`191a0d2e643f929fcf6229682ee31db79287116c`) are committed locally and
NOT published as implementation. R6 implementation is `5100e51f7a3cdd1091f55ac1389e3522b80e8c83`
with follow-up documentation commit `ddbd34d206c577f8c02632d1ea3c466b7ef6632e`;
the R6 REVIEW ARTIFACTS were published on branch `review/phase3-r6-artifacts`
at `dec19c1a9d5a520f5dc8c128395b5f1bf6cd352c`
(https://github.com/Emne-Eiji/Necoin/tree/dec19c1a9d5a520f5dc8c128395b5f1bf6cd352c/docs/governance/review-artifacts/phase3-r6).
This R7 revision is a new commit on top of the established R6 history (no
prior commit amended or rewritten). Phase 3 is NOT yet accepted; Phase 4 is
NOT authorized or started.**

This report supersedes the R6 report body committed at `5100e51` where the
two disagree. R1-R6 and all prior history are preserved unmodified; R7
adds commits on top.

---

## 0-pre-pre-pre. R7 findings (what this revision corrects)

### Finding 1 (HIGH) — convention scope conflated with timestamp resolution

R6 initialized `convention_scope_verified = False` and returned early for
null or non-numeric timestamps BEFORE evaluating the instrument scope, so
an AAPL event with a bad timestamp reported the instrument as outside the
verified scope. That conflated two distinct controls. R7 evaluates the
exact instrument scope FIRST, from identity alone:

- `convention_scope_verified`: whether the instrument identity is inside
  the verified evidence scope. Current and only verified tuple:
  ("AAPL", "NMS", "America/New_York"). True even when the timestamp is
  null, non-numeric, or otherwise unnormalizable.
- `resolved`: whether THIS event's timestamp was successfully normalized
  under the verified convention (an exchange-local 09:30 market-open
  instant within a verified scope).

Rules: `resolved=True` requires `convention_scope_verified=True`; a
verified scope does NOT force resolution; an unverified scope is never
resolved regardless of timestamp shape; scope eligibility is never
inferred from a timezone alone; original timestamps and malformed evidence
are always preserved. The verified tuple was NOT expanded and no broader
Yahoo timestamp-convention claim is made.

### Finding 2 (HIGH) — historical v3 snapshot compatibility

R6 made `convention_scope_verified` mandatory inside snapshot validation
while keeping the schema name `neco-snapshot-3`, which silently broke
previously valid R3/R4/R5 v3 snapshots. R7 introduces an explicitly
versioned pair:

- `neco-snapshot-4` / `neco-snapshot-store-4`: new captures. Requires the
  strict-boolean `convention_scope_verified` on every event, enforces
  `resolved=True => convention_scope_verified=True`, and requires the
  event-report extraction-identity binding (Finding 3).
- `neco-snapshot-3` / `neco-snapshot-store-3`: historical snapshots keep
  their ORIGINAL contract. A pre-R6 v3 snapshot without any R7-only field
  remains valid under v3 validation and is never invalidated, migrated,
  rewritten, or reinterpreted as R7-compliant.
- Exact pairing is enforced for all four versions; every cross-version
  combination is rejected.
- v1 (summary-only) and v2 (rows, no evidence) keep their existing honest
  classifications.

No schema migration was performed and none is needed: old snapshots are
read under their own contract.

### Finding 3 (MEDIUM) — event-report identity not bound to snapshot identity

R6 checked that events claiming verified scope sat inside the verified
tuple, but did not bind the report's identity to the snapshot's instrument
identity. R7 adds an `extraction_identity` block to every event report at
extraction time (symbol, provider exchange code, exchange timezone),
bound to the provider metadata actually used. Symbols use the existing
narrow canonicalization only (trim + upper; no aliases). Snapshot capture
compares report identity against instrument identity and refuses on any
mismatch or missing field; structural validation re-verifies the stored
relationship on load. Missing identity is never treated as a match, and
the snapshot identity is never substituted for a missing report identity.
Absent-versus-empty corporate-action report semantics are unchanged.

### Finding 4 — determinism regression test

R6's wall-clock determinism fix was verified only by a one-off 1.1-second
experiment. R7 adds a permanent automated regression test
(`test_build_envelope_deterministic_under_changing_clock`) using a
controlled fake clock: identical provenance and rows captured at different
wall-clock times produce identical canonical envelope content and content
hash, the second capture is recognized as a `duplicate`, and genuine
conflict detection remains intact. No real-time sleep is used.

### R7 tests

`tests/test_phase3_r7_scope_schema_binding.py` (34 tests): the
scope/resolution matrix (valid, null, non-numeric, malformed in verified
scope; valid outside scope; same-timezone different symbol; same-symbol
different exchange; strict boolean typing); v4 capture and exact pairing;
historical v3 validity without silent migration; v4 field requirement,
integer-substitute rejection, resolved-without-verified rejection,
verified-with-unresolved acceptance; six cross-version pairings rejected;
v1/v2 unaffected; identity match/mismatch (symbol, exchange code,
timezone), missing identity, wrong types, canonicalization, verified-claim
under unsupported identity, stored-identity tampering caught on reload,
absent-vs-empty unchanged; and the controlled-clock determinism tests.

Fixture changes required by stricter validation: three existing tests were
updated for intentional R7 behavior (capture writes v4, not v3; the R6
test that encoded the conflated scope semantics now asserts the corrected
R7 semantics; an R5 test no longer expects `original_timestamp_int` on
out-of-scope events because numeric parsing now follows the scope check).
No test was weakened, skipped, or deleted.

## 0-pre-pre. R6 findings (what R6 corrected; retained for lineage)

Three findings from the R5 technical review:

### Finding 1 (HIGH) — requested/provider symbol mismatch not verified

R5 obtained instrument identity from provider metadata but never compared
it against the symbol the caller requested. A response requested for MSFT
could carry AAPL's metadata, and the AAPL/NMS/America/New_York tuple would
pass the convention gate because the tuple itself was verified.

R6 adds an explicit identity check in `data.fetch_daily` BEFORE any
corporate-action extraction and before any data is accepted:

- `verify_symbol_identity(requested, provider_symbol)` compares the
  canonicalized requested symbol against the canonicalized provider
  metadata symbol.
- Canonicalization is deliberately narrow: strip surrounding whitespace,
  uppercase, reject blank and non-string values. No alias mechanism:
  differing symbols are never assumed equivalent, even when both share an
  exchange and timezone.
- Missing provider symbol, blank provider symbol, non-string provider
  symbol, missing/blank/non-string requested symbol, and any mismatch all
  raise `DataRefused`. The diagnostic preserves BOTH original
  un-canonicalized values.
- The provider symbol is never silently substituted for the requested
  symbol; the dataset, provenance, and exchange identity all refer to the
  same instrument.

### Finding 2 (MEDIUM) — convention_scope_verified not mandatory

R5 introduced `convention_scope_verified` as an audit field, but early-return
paths omitted it, extraction did not guarantee it, and snapshot validation
did not require it. R6 makes it mandatory and internally consistent:

- `_normalize_ts` initializes `convention_scope_verified = False` on EVERY
  path (null timestamp, non-numeric timestamp, unverified scope, verified
  scope). It becomes True only after the exact verified scope check passes.
- `extract_events` sets the field explicitly on every event record,
  defaulting to False; it never depends on the normalizer having set it.
- Consistency rules enforced: `resolved=True` requires
  `convention_scope_verified=True`; an unverified event can never claim
  resolution; a verified scope does NOT force resolution (an invalid or
  missing timestamp stays unresolved even for a verified instrument).
- Instrument convention eligibility and individual event timestamp validity
  remain separate controls, not one overloaded boolean.
- Snapshot structural validation (`is_complete_events_report`) now requires
  the field on every event, requires a real boolean (integers 0/1 are not
  substitutes), and enforces the resolved/requires-verified relationship.
- Capture additionally refuses when events claim verified scope while the
  snapshot's instrument identity sits outside the verified scope.
- Schema compatibility: no schema version change was needed. The field is
  additive within `neco-snapshot-3` evidence; older v1/v2 snapshots keep
  their existing honest classifications (`replayable` per rows,
  `research_context_complete` False) and are never reinterpreted as
  R6-compliant.

### Finding 3 — documentation overstated fail-closed behavior

The R5 report said a fetch of a symbol outside the verified scope "FAILS
CLOSED (DataRefused)". The actual behavior is narrower, and this report
now states it precisely:

- The verified convention scope remains exactly AAPL / NMS /
  America/New_York. It must not be generalized to other instruments or
  exchanges without evidence.
- Provider/requested symbol mismatches are rejected (Finding 1).
- Events requiring normalization outside the verified convention scope
  remain UNRESOLVED. Their presence makes the relevant research window
  INADMISSIBLE; `outcome_admissibility` fails closed on them.
- `fetch_daily` refuses a dataset containing unresolved events (the
  pre-existing admissibility gate). It does NOT refuse merely because an
  instrument sits outside the verified timestamp convention: a consistent
  MSFT fetch with no events succeeds.
- Absent-versus-empty event-report semantics are UNCHANGED: an absent
  events field reports `status: absent` with its existing caveat behavior;
  an explicitly empty field reports `status: empty`. An unsupported
  convention never silently becomes an empty report, and an absent report
  never becomes an extracted empty report.
- Instrument identity validation (Finding 1) and event-date convention
  eligibility (R5) are separate controls with separate failure modes.

### R6 tests

`tests/test_phase3_r6_identity_convention.py` (21 tests): the critical
MSFT-request/AAPL-response production-path refusal (exercising
`fetch_daily`, not a helper); AAPL-request/MSFT-response refusal;
MSFT/MSFT and AAPL/AAPL identity-consistent behavior; missing/empty/
invalid-type provider symbol refusals; missing requested symbol refusal;
whitespace/case canonicalization and the no-alias boundary; identity check
ordering (extraction never runs on a mismatched identity); diagnostic
original-value preservation; mandatory field on null/non-numeric/valid
timestamp paths; verified-scope-does-not-force-resolution; unverified-scope-
never-resolves; snapshot field requirement, integer-substitute rejection,
resolved-without-verification rejection, identity/evidence inconsistency
refusal; absent-vs-empty preservation; out-of-scope-fetch boundary; and old
snapshot non-reinterpretation. One Phase 1 fixture (`test_nan_inf_nonpositive_dropped`)
was given matching provider metadata because the new identity gate
correctly refuses payloads with no provider symbol; no assertion was
weakened, skipped, or deleted.

## 0-pre. R5 findings (what R5 corrected; retained for lineage)

The R4 review identified that the 09:30 exchange-local convention was
accepted whenever a timestamp corresponded to 09:30 in the SUPPLIED
timezone. That generalizes the convention to any exchange timezone, while
the evidence covers only AAPL / NasdaqGS / America/New_York. R5 makes
convention eligibility depend on the VERIFIED INSTRUMENT/EXCHANGE IDENTITY,
never on a timezone alone:

1. `VERIFIED_CONVENTION_SCOPE = {("AAPL", "NMS", "America/New_York")}` is
   the explicit evidence-backed scope set. Extending it is a deliberate,
   evidenced decision, not an accident of supplying a timezone string.
2. `_normalize_ts` takes `symbol` and `exchange_code` and refuses any
   combination outside the verified scope BEFORE conversion: the event is
   left unresolved with a precise reason; no date is ever guessed.
3. `extract_events` threads `symbol`/`exchange_code` through; the
   production path (`data.fetch_daily`) supplies them from provider
   metadata only (`extract_exchange_identity`).
4. Each normalized event carries `convention_scope_verified`, so the
   evidence basis is auditable per record. R6 made this field mandatory
   (see Finding 2 above).
5. Original provider records and timestamps are preserved in every
   unresolved case (verified by tests and the corrected demonstration).

NOTE (R6 correction): the R5 wording here said an out-of-scope fetch "FAILS
CLOSED (DataRefused)". Precisely: out-of-scope EVENTS stay unresolved and
make the research window inadmissible; `fetch_daily` refuses datasets
containing such unresolved events, but a consistent out-of-scope fetch
without events succeeds. Identity mismatch (Finding 1) is the separate
control that refuses regardless.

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

- R7 (current): `pytest market-advisor/tests -q -o addopts=` → see the
  fresh log at the repo root (`necoin-r7-advisor-testlog.txt`; run on the
  final R7 tree). Baseline before R7: 325 advisor tests; R7 adds 34 tests
  in `tests/test_phase3_r7_scope_schema_binding.py` plus the corrected
  stale-expectation updates documented in §0-pre-pre-pre.
- R7: `pytest prompt-suite/tests -q -o addopts=` → see
  `necoin-r7-promptsuite-testlog.txt` (baseline 651; no prompt-suite file
  touched by R7).
- R6 (2026-12-25): advisor **324 passed**, prompt suite **651 passed**,
  both exit 0 (`necoin-r6-*-testlog.txt`, published in the R6 review
  artifacts). R6 details: requested/provider symbol identity check before
  event extraction; mandatory `convention_scope_verified`; snapshot
  consistency refusal; capture-clock determinism fix.
- R5 (2026-12-25): advisor **300 passed**, prompt suite **651 passed**,
  both exit 0. R5 details: verified convention scope
  {(AAPL, NMS, America/New_York)}; same-timezone non-inheritance;
  other-exchange own-09:30 unresolved; timezone-alone never granting the
  convention; nine missing/inconsistent identity combinations failing
  closed; original-record preservation across all scope variants.
- R4 baseline (2026-12-24): advisor 277 passed; prompt suite 651 passed,
  exit 0.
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
- `191a0d2` Phase 3 corrective R5: committed locally, NOT published
  (parent `b93d85d`; R4 NOT amended or rewritten)
- `5100e51f7a3cdd1091f55ac1389e3522b80e8c83` Phase 3 corrective R6:
  committed locally, implementation NOT pushed; follow-up documentation
  commit `ddbd34d206c577f8c02632d1ea3c466b7ef6632e` (parent `5100e51`)
- R6 REVIEW ARTIFACTS: **PUBLISHED** on `review/phase3-r6-artifacts` at
  `dec19c1a9d5a520f5dc8c128395b5f1bf6cd352c` (patch, test logs, report,
  README; base `d718f65` = R3). The implementation commit itself remains
  unpublished.
- **R7**: new commit on `phase3/point-in-time-data-integrity`, a normal
  descendant of the R6 history (`ddbd34d` → R7); R6 and all earlier commits
  NOT amended or rewritten. Implementation publication: NOT pushed until
  separately authorized. R7 review artifacts are prepared for a separate
  `review/phase3-r7-artifacts` branch per the owner's publication
  instruction.

## 7. Confirmations

- No Phase 0/1/2 branch, ledger record, protocol, or result modified.
- No amended, reset, rebased, or rewritten commits; R1-R6 intact.
- No older snapshot silently upgraded or migrated; v1/v2/v3 on disk keep
  their original contract classifications and are never reinterpreted as
  R7-compliant.
- No Phase 4 work: no shadow forecasting, trading, surveillance, LLM
  integration, crypto, new dependencies (stdlib only), scheduler, or
  dashboard changes. Phase 4 is NOT authorized or started.
- No provenance classification upgraded; no total-return switch made.
- The R4 fix corrected documentation and tests; the underlying timezone
  conversion code was already correct and was NOT changed to make tests
  pass.
- R5 changed the CONVENTION GATE (identity-scoped eligibility), not the
  conversion arithmetic; the verified AAPL conversion behavior is unchanged
  and still tested for both seasonal offsets.
- R6 added the requested/provider symbol identity check and made
  `convention_scope_verified` mandatory; it did not change the conversion
  arithmetic, the absent-versus-empty event-report semantics, or the
  admissibility policy.
- R7 separated convention-scope eligibility from timestamp resolution,
  introduced neco-snapshot-4 with exact pairing while preserving the
  historical v3 contract, bound event-report identity to snapshot identity,
  and replaced the one-off determinism experiment with a permanent
  controlled-clock regression test.
- No revision (R4 through R7) claims a universal Yahoo event timestamp
  convention: the evidence remains AAPL / NMS / America/New_York only.
- No revision claims calibrated forecasting or point-in-time vintage data.
- Phase 3 acceptance is NOT claimed; this revision awaits owner review.

## 8. Phase 4 prerequisites

Unchanged, plus: any prospective capture program should reuse the v3
evidence-preservation and unknown-category policy rather than reinvent
