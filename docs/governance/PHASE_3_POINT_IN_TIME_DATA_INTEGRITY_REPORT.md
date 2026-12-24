# NECOIN Phase 3 — Point-in-Time Data Integrity and Snapshot Capture

**Date:** 2026-12-24 · **Status: COMPLETE (local; publication pending owner authorization at the gate in §12)**

## 1. Executive result

Phase 3 is implemented, tested, and committed locally on
`phase3/point-in-time-data-integrity`. The deferred snapshot-capture wiring
(Phase 1 §C5) is now complete: captures are persistent, immutable,
content-hashed, atomically written, secrets-refused, and verifiable.
Corporate-action handling is explicit and fail-closed on ambiguity.
Instrument identity and universe provenance are explicit, with honest
limits. No provenance classification was upgraded; no Phase 2 record or
result was altered.

## 2. Baseline

- Source branch: `phase2/prediction-ledger-walk-forward`
- Source commit: `1058ec1cfa7bb1a95670c32ca2ca32c56c8ecc62` (verified
  present; `git merge-base --is-ancestor` confirms it is an ancestor of the
  working branch HEAD)
- Parent commit of Phase 3 work: `1058ec1` (Phase 3 commits stack on it;
  no rewrite, no amend of any prior commit)

## 3. Implementation summary

New modules:
- `market-advisor/snapshot_store.py` — immutable snapshot persistence:
  deterministic content identity, atomic writes (temp + `os.replace`),
  duplicate detection (no-op), conflict refusal (`SnapshotConflict`),
  manifest with self-hash, secrets scan (refusal before any write),
  instrument-identity metadata, calendar identity, vintage honesty note.
- `market-advisor/snapshot_cli.py` — one-shot CLI: `capture SYM…` and
  `verify <dir>`. Not a service, not a scheduler.
- `market-advisor/corporate_actions.py` — return-basis declaration,
  field-discipline guard, event preservation, outcome admissibility
  (fail-closed on undated/ambiguous events).
- `market-advisor/tests/test_phase3_snapshot_integrity.py` — 20 offline,
  deterministic tests.

Modified:
- `market-advisor/data.py` — fetch now extracts and preserves provider
  corporate-action events, runs the admissibility check (refuses the fetch
  on undated-event ambiguity), and returns a `corporate_actions` block
  (events, return basis, fields consumed, admissibility).
- `market-advisor/run_evaluation.py` — fresh fetches now flow through
  `fetch_snapshot`, which captures each fetched response into the
  snapshot store (best-effort: store I/O failure warns, never corrupts the
  run). Cached (pkl) rows are not re-captured; the runner says so.
- `market-advisor/calendar_us.py` — added `CALENDAR_VERSION = "neco-cal-1"`
  identity constant (no rule changes).

## 4. Snapshot architecture and storage behavior

- Location: `market-advisor/out/snapshots/<SYMBOL>_<fetched_at>_<hash12>/`
  under the git-ignored `out/` tree. Snapshots never enter Git.
- Each snapshot directory holds `payload.json` (the `neco-snapshot-1`
  envelope, extended additively with `as_of_cutoff`, `calendar_identity`,
  `instrument_identity`, `provider_request`, `quality_report`,
  `vintage_note`) and `manifest.json` (`neco-snapshot-store-1`: content
  hash, stored-payload hash, self-hashed manifest hash, secrets-scan
  result, calendar and instrument identity, Git policy).
- Determinism: identical provenance+rows produce byte-identical envelopes
  and identical content hashes. Two live captures six seconds apart
  produced different hashes solely because `fetched_at_utc` and the
  provider's live `meta` differ — expected provider behavior, not a
  determinism defect (verified by field-level diff: only those two
  provenance fields changed).
- Immutability: existing identity + identical content = `duplicate`
  no-op; existing identity + different content = `SnapshotConflict`,
  never overwrite. Writes are atomic; a crash leaves a temp file, never a
  partial target.
- Verification: `verify_snapshot` re-reads payload and manifest,
  recomputes the stored-payload hash, checks the manifest self-hash, the
  schema, and vintage consistency; reports precise reasons.
- Secrets: a scan of the serialized provenance for credential-like keys
  runs BEFORE any write; a hit raises and stores nothing (tested).

## 5. Provenance classifications and their precise meaning

Unchanged vocabulary (`neco-prov-1`): `historical_retrospective_adjusted`,
`prospective_snapshot`, `vintage_verified` (evidence-required; still never
assigned in this codebase).

Phase 3 correction: the Phase 1 envelope hard-coded
`vintage_classification = prospective_snapshot` at capture time, which
conflated capture time with data vintage. `snapshot_store.capture_and_store`
now preserves the provenance's own classification and adds an explicit
`vintage_note`: storing a retrospective pull prospectively does NOT make
it point-in-time for its historical dates. This was caught by a new test
(`test_vintage_never_upgraded_by_storage`) during implementation.

What a stored snapshot establishes: exactly what NECOIN received at the
capture timestamp, verifiable by hash. What it does NOT establish: that
the provider showed those values on those historical dates. A hash is
evidence of content integrity, not historical correctness.

## 6. Corporate-action and return methodology

Verified against the Yahoo v8 chart payload structure actually consumed:
- Only `indicators.quote[].close` is consumed (provider-retroactively-
  adjusted). `adjclose` is never mixed in; `PRICE_FIELDS_CONSUMED = {"close"}`
  is a single-field discipline with a mixing guard.
- Declared return basis: `simple_return_on_provider_adjusted_close_
  dividend_inclusive_by_construction`. Yahoo's adjustment folds both
  splits and cash dividends into the adjusted series, so realized simple
  returns on it are dividend-inclusive by construction — explicit, not
  assumed.
- Split guarantee: because the series is back-factored, a split inside the
  history does not appear as a market loss (synthetic 4:1 test). The flip
  side is disclosed: the back-factoring embeds corporate-action knowledge
  from AFTER the observation date (the data-vintage limitation, restated).
- Events: `payload.chart.result[0].events` are extracted and preserved
  with dates and amounts. Absent events yield an empty list — never
  claimed as "no events existed".
- Fail-closed: an outcome window whose payload contains undated
  corporate-action events is inadmissible; `fetch_daily` refuses the
  dataset with a precise reason. Dated events inside a window are
  preserved for classification (the adjusted series absorbs them).
- Unresolved: we cannot know WHEN Yahoo last re-adjusted a value, nor
  reconstruct past adjustment knowledge. Stated, not fixed.

## 7. Instrument identity and universe provenance

`instrument_identity()` records, per capture: symbol; `stable_identifier:
null` with an explicit note that Yahoo's chart API exposes no stable
instrument ID and a ticker is a mutable label, not a permanent identity;
exchange (NYSE), currency (from provider meta), asset class (equity);
status scope `observed_at_capture_only`; membership source
`necoin_fixed_symbol_list` with the note that the universe is a fixed
hand-curated list and survivorship is UNRESOLVED. Nothing historical or
fabricated is claimed (no ISIN/CUSIP/permaid invention, no constituent
reconstruction). This is a foundation for a future defensible universe,
not a universe.

## 8. Data-quality and fail-closed behavior

Carried forward unchanged: duplicate-date dedupe (first kept), non-finite
and non-positive close rejection, `as_of` cutoff, MIN_ROWS refusal, stale
flagging, calendar classification (duplicates / non-session observations /
mid-series missing, Sandy recognized as closure), no forward-fill. New:
corporate-action admissibility refusal (undated events), secrets refusal
before storage, snapshot conflict refusal, store I/O failure warns without
corrupting a run. Capture integrity and analytical admissibility are kept
distinct: a verified snapshot may still contain quality warnings (the live
AAPL capture carried a non-session-observation warning through to its
quality_report).

## 9. Files changed and reasons

See §3. All changes are additive or disclosure-level; no engine, scoring,
knowledge, or advisory behavior changed.

## 10. Tests executed and exact results

- `pytest market-advisor/tests -q` → **156 passed** (Phase 2 baseline 136
  + 20 new Phase 3 tests; no test weakened, skipped, or removed; the
  delta is exactly the new file).
- `pytest prompt-suite/tests -q` → **651 passed** (exit 0; unchanged from
  Phase 2 baseline).
- Live end-to-end: `snapshot_cli.py capture AAPL` stored 3,770 rows
  (`content_sha256 e73d1cd7…`); `snapshot_cli.py verify` → `ok: true`;
  envelope fields confirmed (retrospective vintage preserved, vintage_note
  present, calendar `neco-cal-1`, 4 standing limitations).

## 11. Regressions

None. All Phase 1 and Phase 2 tests pass unchanged.

## 12. Publication gate

Not yet pushed. The owner authorizes this implementation assignment but
the prompt does not independently grant push permission. Awaiting explicit
authorization to push `phase3/point-in-time-data-integrity` to origin
(no force, no PR, no protected-ref changes).

## 13. Known limitations and provider constraints

- Yahoo remains the only source; historical vintage, corporate-action
  timing, and universe integrity remain UNRESOLVED and are labeled as such
  everywhere they surface.
- The pkl evaluation cache carries no retrieval-time provenance; fresh
  fetches capture fully, cached-row runs announce that no capture occurs.
- Snapshot storage is local-disk only; no offsite/immutable media, no
  WORM guarantees. Content hashing detects corruption, not adversarial
  recomputation of the whole directory (an attacker with write access can
  re-hash; that is a deployment-security concern, out of scope here).
- `vintage_verified` remains unreachable without an independent as-of
  evidence source; none exists for Yahoo.

## 14. Confirmations

- Phase 0/1/2 history, branches, ledger records, protocol definitions,
  and evaluation results: NOT modified, NOT rewritten, NOT re-run.
- No prospective shadow forecasting, no live trading, no brokerage, no
  market-wide discovery or surveillance, no news ingestion, no LLM or
  model integration, no crypto, no dashboard redesign, no new dependencies
  (stdlib only), no scheduler or background service.
- No provenance classification was upgraded anywhere.

## 15. Phase 4 prerequisites and remaining blockers

- A point-in-time data source or a long-running prospective capture
  program would be needed before any genuine vintage claim; until then,
  every simulation remains retrospective-vintage by definition.
- Prospective shadow prediction (Phase 4) can now build on captured
  snapshots with verified provenance; it must not treat stored
  retrospective captures as historical point-in-time evidence.
- Corporate-action event dating: Yahoo's `events.startDate` is an epoch
  integer while project dates are ISO strings; a normalization step is
  needed before event-vs-window comparisons in future phases (current
  Phase 3 code preserves raw values and fails closed on ambiguity).