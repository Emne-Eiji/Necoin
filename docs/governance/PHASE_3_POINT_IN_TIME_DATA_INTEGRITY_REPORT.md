# NECOIN Phase 3 — Point-in-Time Data Integrity and Snapshot Capture
## (Corrective Revision R1, 2026-12-24)

**Status: COMPLETE locally; publication of this revision pending owner
authorization at the gate in §12.**

This report supersedes the original Phase 3 report body committed at
`009c6a1` where the two disagree. The original commit and all prior history
are preserved unmodified; this revision adds commits on top.

---

## 1. What was wrong in the original implementation (found in review)

1. **Snapshots were not replayable.** The original envelope hashed the rows
   but never stored them: the actual (date, close) series lived only in a
   separate pickle cache. A snapshot could be hash-verified but not reloaded,
   and the manifest's implication that it preserved market data was untrue.
2. **Return basis misdeclared.** The code declared the consumed
   `indicators.quote[0].close` field "dividend-inclusive by construction".
   A live probe (2026-12-24) showed `close` differs from
   `indicators.adjclose[0].adjclose` on 3,741 of 3,770 AAPL rows — the
   signature of dividend adjustment. `close` is split-adjusted but
   **dividend-exclusive**; the declared basis was wrong, and the error
   affected the interpretation of every historical forecast evaluation.
3. **Corporate-action parser targeted a structure the provider does not
   return.** The parser expected `events` as a list of records with
   `startDate`. The real response is a dict of dicts keyed by category,
   each keyed by epoch-string timestamp
   (`events.dividends["1344519000"] = {amount, date}`,
   `events.splits["1598880600"] = {date, numerator, denominator,
   splitRatio}`). The old parser silently returned `[]` for every real
   payload — event preservation was claimed but not functioning.
4. **Exchange identity hard-coded.** AAPL and MSFT were labelled NYSE.
   Provider metadata says `exchangeName: NMS`, `fullExchangeName:
   NasdaqGS`, `exchangeTimezoneName: America/New_York`. Both are
   Nasdaq-listed.
5. **Snapshot writes were not transaction-safe.** Payload and manifest were
   written as two separate operations; a failure between them could leave a
   directory that a later capture might treat as a duplicate.

## 2. What changed in the corrective revision

### 2.1 Replayable snapshots (`snapshot_store.py`, schema `neco-snapshot-2`)

- The envelope now persists the **exact canonical rows** the research
  pipeline consumes: `[ISO date, float value]` pairs, deterministic,
  unrounded, non-finite values refused at canonicalization.
- New versioned schema `neco-snapshot-2` (store `neco-snapshot-store-2`).
  The old summary-only `neco-snapshot-1` is **identified, never silently
  upgraded**: `is_replayable()` returns false for it, `load_rows()` raises,
  and verification reports it as not replayable. Existing old snapshots on
  disk are not reinterpreted.
- `load_rows()` reloads `(dt.date, float)` rows with **no network access**.
- Verification recomputes integrity **from stored data alone**:
  `content_hash()` from stored provenance + stored rows, plus a rows-only
  hash; both are checked against the recorded hashes and the manifest.
- Verification separates three axes: **structural validity**, **content
  integrity**, and **analytical admissibility**. A retro-vintage snapshot
  with calendar warnings is structurally valid and content-intact while
  `admissible: false` (with notes). Integrity is not permission to analyze.
- `provider_payload_sha256` is preserved with an explicit note that it
  identifies the raw HTTP payload and does **not** substitute for the stored
  canonical rows.
- Secrets gate runs over the fully serialized payload (rows included)
  **before any persistent write**: key-context patterns (suspicious JSON key
  names) plus value-shaped token patterns (sk-/AKIA/PEM/ghp_/xox-/JWT).
  Prose containing the word "credentials" does not trigger it; a suspicious
  key name does, even with a harmless value.

### 2.2 Transaction-safe capture

Capture now: build envelope → secrets-scan → write payload+manifest into a
temporary sibling directory → fsync → **verify the complete temp snapshot**
→ atomic `os.rename` to the final identity. Any failure before the rename
leaves **no** final directory, and temp state is cleaned up. If the final
identity already exists: a complete+valid+identical snapshot returns
`duplicate`; different content raises `SnapshotConflict`; an incomplete or
invalid directory raises `SnapshotIncomplete` — never silently accepted.

### 2.3 Return basis corrected

`RETURN_BASIS = simple_return_on_split_adjusted_dividend_exclusive_close_
(yahoo_indicators_quote_close)`, with a note naming `adjclose` as the
dividend-adjusted series this project deliberately does not consume.
Corrected everywhere: `corporate_actions.py`, `data.py` output block,
`provenance.py` standing Yahoo limitations, `PHASE_1_INTEGRITY.md`,
`PHASE_2_EVALUATION.md`, tests. **Phase 2 results keep their original
price-return interpretation and are not reinterpreted as total return.**
A total-return basis (switching to `adjclose`) is documented as a separate
future, versioned methodology decision; it was not made.

### 2.4 Corporate-action parsing against the real structure

`extract_events(payload, exchange_tz)` parses the real dict-of-dicts shape:
- Categories handled: `dividends`, `splits`, `capitalGains` (the URL now
  requests `events=div,split,capitalGain` — verified: without the parameter
  the response carries no `events` key at all).
- Each event preserves: category, original provider record, original
  timestamp, timestamp key, normalized session date, amount / split ratio /
  numerator / denominator, currency where provided.
- Timestamp normalization uses `zoneinfo` with the **provider's own**
  exchange timezone (`America/New_York` from meta). No timezone available →
  event `resolved: false` with a reason; nothing is guessed.
- Four states distinguished honestly: field **absent** (proves nothing),
  **present but empty**, **extracted**, **malformed/partial** (flagged,
  never ignored). Requested-but-missing categories (e.g. `capitalGains`,
  which Yahoo often omits) are listed as absent, not denied.
- Window comparisons operate on ISO date strings only; epoch ints are never
  compared against date strings. Events inside a window are disclosed;
  unresolved events or malformed data make the window **unclassifiable**
  and the dataset fails closed (`fetch_daily` refuses).

### 2.5 Exchange identity from provider metadata

`data.extract_exchange_identity(meta)` reads `exchangeName`,
`fullExchangeName`, `exchangeTimezoneName`, `currency`, `instrumentType`,
`symbol` from chart meta. Nothing is inferred from a symbol; absent fields
become explicit nulls with explanations and `identity_complete: false`.
Listing exchange, trading-calendar implementation, and calendar version are
separate fields — a Nasdaq-listed equity may still be analyzed with the
project's NYSE-session calendar implementation, and the snapshot says so.
Snapshot envelopes now carry `NMS / NasdaqGS / America/New_York` for
AAPL/MSFT; no `"NYSE"` listing assertion remains anywhere.

### 2.6 Documentation consistency

- `PHASE_1_INTEGRITY.md`: corporate-action dimension corrected (split-
  adjusted, dividend-exclusive close; events preserved but not
  point-in-time); snapshot section now states capture is **implemented**
  (schema v2), with v1 identified as summary-only.
- `PHASE_2_EVALUATION.md`: status updated (three runs recorded, final
  `neco-eval-20261224T045526Z`); protocol section notes the `market: "NYSE"`
  field names the calendar implementation, not the listing exchange;
  outcome definition explicitly retains the price-return interpretation;
  an explicit instruction that Phase 2 results must not be silently
  reinterpreted as total return.
- `provenance.py`: standing Yahoo limitation corrected.

## 3. Snapshot architecture (current)

`out/snapshots/<SYMBOL>_<fetched_at>_<content_hash_12>/` (git-ignored):
`payload.json` (neco-snapshot-2: replayable rows, provenance, request,
as-of cutoff, calendar + instrument identity, quality report including the
events summary, vintage note, three hashes) and `manifest.json`
(self-hashed, secrets-scan result, Git policy). CLI: `snapshot_cli.py
capture SYM…` / `verify <dir>`; one-shot, no service or scheduler.

## 4. Live end-to-end verification (supplemental, 2026-12-24)

- `capture AAPL MSFT` → both stored as `neco-snapshot-2`
  (AAPL `content_sha256 f62ab6a3f169…`, 3,770 rows 2011-12-27..2026-12-23;
  MSFT `60de2438a7aa…`).
- `verify` → `ok: true`, `structural_valid: true`, `content_intact: true`,
  `replayable: true`, `admissible: false` with correct retro-vintage and
  calendar-warning notes.
- Reload offline → 3,770 rows identical to canonical; events: 60 extracted
  (58 dividends + 2 splits), `capitalGains` reported absent; exchange
  `NMS / NasdaqGS / America/New_York`.
- The two original summary-only `neco-snapshot-1` captures remain on disk,
  correctly identified as non-replayable, untouched.

## 5. Tests and results

- `pytest market-advisor/tests -q` → **176 passed** (Phase 3 original: 156;
  corrective revision rewrote the 20 Phase 3 tests into 40: replayability
  round-trip, hash recomputation, row/provenance tamper detection, offline
  reload, legacy non-replayable identification, integrity-vs-admissibility
  separation, secret key/value scans, transaction failure-injection and
  incomplete-directory refusal, dividend-exclusivity, close-vs-adjclose
  divergence, real-shaped dividend/split/capitalGains fixtures, timezone
  normalization, absent-vs-empty-vs-malformed events, window
  classification, Nasdaq metadata, missing-metadata unknowns).
  No existing test weakened, skipped, or deleted; Phase 1 and Phase 2
  tests unchanged.
- `pytest prompt-suite/tests -q` → **651 passed, exit 0** (background run
  `bg-1798121553941-f13817`, finished 2026-12-24; unchanged from the Phase
  2 baseline; no prompt-suite file was touched by this revision).
- Failure-injection specifics: monkeypatched second write raising
  `OSError` → no published directory, no temp residue; a deleted manifest
  under an existing identity → `SnapshotIncomplete` on retry, never a
  duplicate.

## 6. Remaining limitations (unchanged and unchanged-again)

- Yahoo remains the sole source: vintage, corporate-action timing, and
  universe integrity stay UNRESOLVED and labelled everywhere.
- `capitalGains` is requested but Yahoo does not always return it; absence
  is reported, never denied.
- The evaluation pkl cache carries no retrieval-time provenance; fresh
  fetches capture fully, cached-row runs announce no capture.
- Storage is local disk; no WORM/offsite guarantees. Hashes detect
  corruption, not an adversary who can re-hash everything.
- `vintage_verified` remains unreachable without independent as-of evidence.
- Event-date normalization depends on the provider supplying a timezone;
  without it events stay unresolved (fail closed).

## 7. Commit lineage and publication status

- `02df035` Phase 0 baseline (`baseline/local-project`)
- `c0b0826` audit documentation (`review/necoin-audit-roadmap`)
- `8460b2d`, `492be05` Phase 1 (`phase1/advisor-integrity`)
- `c210d23`, `1058ec1` Phase 2 + reconciliation
  (`phase2/prediction-ledger-walk-forward`)
- `009c6a1` Phase 3 original (published to origin)
- **this revision**: new commit(s) on `phase3/point-in-time-data-integrity`,
  stacked on `009c6a1`, not yet pushed (gate in §12).

Protected refs at last verification: `baseline/local-project` `02df035`,
`phase1/advisor-integrity` `492be05`, `phase2/prediction-ledger-walk-forward`
`1058ec1`, `review/necoin-audit-roadmap` `c0b0826` — all unchanged.

## 8. Confirmations

- No Phase 0/1/2 branch, ledger record, protocol, or result modified.
- No amended or rewritten commits; the published Phase 3 commit is intact.
- No shadow forecasting, trading, surveillance, LLM integration, crypto,
  new dependencies (stdlib only), scheduler, or Phase 4 work.
- No provenance classification upgraded; no total-return switch made.

## 9. Phase 4 prerequisites

Unchanged from the original report, plus: a versioned, preregistered
methodology decision if a total-return basis is ever adopted; normalization
of Yahoo `events.startDate` epoch values into the session-date pipeline is
now implemented for the capture path and should be reused (not reinvented)
by any prospective capture program.