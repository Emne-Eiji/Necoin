# NECOIN Phase 2 — Prediction Ledger & Historical Walk-Forward Evaluation

Status: implementation complete; three evaluation runs recorded (final:
`neco-eval-20261224T045526Z`); see the Phase 2 report and its reconciliation
addendum under `docs/governance/`.

## 1. Storage design

**SQLite via stdlib `sqlite3`** — chosen after inspecting the repository:
the project is stdlib-only, single-machine, and needs uniqueness
constraints, transactions, and queryable joins between predictions,
outcomes, scores, and events. No database server, no new dependency.

Schema (version `neco-ledger-1`), tables:

- `runs` — one row per evaluation run: run_id (unique), protocol JSON +
  protocol_hash, source commit, engine/feature/scoring versions, data
  snapshot SHA-256, creation timestamp, ledger schema version.
- `predictions` — INSERT-only (UPDATE/DELETE blocked by trigger).
  prediction_id is deterministic: SHA-256 over
  `run|instrument|market|origin_date|horizon|methodology`, so reruns of
  the same protocol produce the same identities (duplicate insert is
  rejected, not duplicated).
- `outcomes` — separate table, INSERT-only trigger. Linked to a
  prediction by prediction_id. Never replaces the forecast.
- `scores` — separate table, INSERT-only trigger, UNIQUE(prediction_id).
  Holds the metric payload and evidence_status.
- `events` — append-only log: `prediction_created`, `state_change`,
  `outcome_available`, `score_completed`, `score_failed`, `correction`.
  The authoritative lifecycle state is derived from this log
  (`current_state`), not from a mutable column.

## 2. Lifecycle

States: `generated`, `pending_maturity`, `matured`, `scored`,
`unscorable`, `invalidated`.

Permitted transitions are enforced in `record_transition` against a fixed
map; every move is recorded as an append-only event. A prediction cannot
move to `matured` without an outcome record, and cannot be scored unless
its current state is `matured` (`record_score` enforces this; scoring a
`generated` record raises). Refusals (insufficient training samples,
engine refusal) are inserted directly as `unscorable` with a preserved
reason string — never omitted, never fabricated as predictions.

Corrections are `correction` events; the original forecast contents are
physically immutable (trigger-tested).

## 3. Forecast contents and provenance

Stored forecast fields (typed, finite-checked, JSON): central median,
mean, p02/p10/p50/p90/p98-equivalent quantiles, `p_up`, sample count `n`,
`n_eff_blocks`, basis (conditional/unconditional), volatility regime,
volatility-implied 1-sigma cross-check, quantile method, tail reliability
flag, and the explicit `p_up_interpretation` string: *historical
frequency on the training sample; NOT a calibrated forecast probability*.

Validation rejects: non-finite values anywhere in the payload, `p_up`
outside [0,1] (a fabricated probability cannot be stored), horizon units
other than `trading_sessions`, `prospective_shadow` records built on
`historical_retrospective_adjusted` vintage, and any
`vintage_classification` outside the Phase 1 set — `vintage_verified`
requires explicit evidence.

Provenance per record: provider, symbol, market, vintage classification,
adjustment policy, price field, frequency, observation range, provenance
schema, and the run-level snapshot SHA-256.

## 4. Evaluation protocol (frozen before results)

Versioned protocol (`neco-eval-1`) fixing, before any result was examined:

- instruments: AAPL, MSFT. NOTE (Phase 3 correction): the protocol's
  `market: "NYSE"` names the trading-calendar implementation used for
  session checks; it is not an assertion about listing exchange. Yahoo
  metadata shows both symbols are Nasdaq-listed (NMS / NasdaqGS). The
  Phase 2 protocol hash and records are frozen and unchanged.
- horizons: 1, 2, 5, 21, 252 trading sessions
- origin frequency: every 5th observed NYSE-calendar session (ascending)
- training-window policy: expanding window, minimum 300 eligible
  forward-return examples per horizon
- outcome: simple return between closes at origin and origin+h sessions,
  computed on Yahoo `indicators.quote[0].close` — the provider's
  split-adjusted, DIVIDEND-EXCLUSIVE series. Phase 2 results retain this
  original price-return interpretation; they are NOT total-return
  performance and must not be reinterpreted as such.
- benchmarks (fixed): zero return; historical base rate; block-bootstrap
  CI on mean error
- dependence treatment: overlap flagged per group; `n_eff_blocks`
  reported as order-of-magnitude only; moving-block bootstrap (Phase 1
  engine, seed 20261223) refused below 2 non-overlapping blocks
- vintage: `historical_retrospective_adjusted` throughout
- terminology: *historical walk-forward simulation using retrospective
  adjusted data* — not a genuine point-in-time backtest

`protocol_hash` is SHA-256 over the canonical protocol JSON and is stored
with the run.

## 5. Leakage control

At origin t the runner loads only `rows[:i+1]` (dates ≤ t). Features are
computed from that slice only. The engine's empirical forward-return
distributions are built from pairs whose endpoint is at or before the last
loaded row — so a training example that would end after t cannot exist.
Origins are processed in strictly ascending session order; the test suite
asserts both the ordering and that every record's observation range ends
at or before its origin date.

## 6. Maturity and scoring

Maturity requires the target session's close to be present in the data
AND to match the NYSE calendar's expected session for origin+h. A
mismatch (data gap landing on the target) produces an `unscorable` record
with the reason preserved — no forward-fill, no silent substitution.

Metrics (hand-tested): MAE, RMSE, bias, directional accuracy (descriptive),
pinball loss at p10/p90, 80% interval coverage. Brier is **not** computed:
the engine emits no genuine probabilistic forecast, and scoring a
historical frequency as one is prohibited — the metric payload carries an
explicit `brier_note` saying so.

Evidence classification is structural, not threshold-invented:
`insufficient_evidence` (<10 paired samples), `descriptive_only` (<3
non-overlapping blocks), otherwise `evaluated_not_calibrated`. Nothing in
Phase 2 can emit a claim of predictive superiority or calibration.

## 7. What this does not establish

- Genuine historical data-vintage integrity (retrospective adjusted data).
- Historical corporate-action or universe integrity.
- Calibration, predictive superiority, or economic/trading value.
- Any claim for horizons whose blocks are too few for dependence-aware
  uncertainty; those are reported as insufficient.