# NECOIN Market Advisor — Phase 1 Integrity Foundations

This document describes the advisor's integrity layer added in Phase 1:
data provenance, vintage classification, calendar validation, overlap-aware
statistics, and the test suite that protects all of it.

## Running the tests

From the repository root, with the supported interpreter (Python 3.12):

    python -m pytest market-advisor/tests -q

Requirements: none beyond the standard library plus pytest. The suite is
fully offline: no network, no credentials, no live Yahoo Finance, no system
date. All market data is deterministic synthetic fixtures
(`tests/conftest.py`).

Test modules:

| Module | Covers |
|---|---|
| `test_data_ingestion.py` | ingestion, malformed payloads, NaN/inf/non-positive values, duplicates, ordering, as_of filtering, provenance attachment, calendar report on fetch |
| `test_calendar.py` | NYSE calendar rules, holidays, Hurricane Sandy 2012 regression, missing/duplicate/non-session classification, edge vs mid-series gaps |
| `test_features.py` | std/log-returns primitives, exact momentum/volatility values on hand-verifiable series, regime classification, insufficient-history behavior, no-future-leakage truncation consistency |
| `test_engine.py` | all five horizons, forward-return endpoint correctness, quantile method, effective sample size, block bootstrap determinism, overlap notes, refusal behavior |
| `test_provenance.py` | typed provenance records, vintage validation, vintage_verified evidence requirement, deterministic prospective snapshots |
| `test_advisory_api.py` | principle schema, advisory rendering (vintage label, overlap language, stale/calendar warnings), evidence serialization finiteness, no credentials in status, LLM numerical boundary |

## Data provenance and vintage classification (`provenance.py`)

Every fetch returns a typed provenance record (`neco-prov-1`) containing
provider, symbol, retrieval timestamp, requested/actual date range, row
count, frequency, price field, adjustment policy, currency, payload SHA-256,
and vintage classification.

Vintage classifications:

- `historical_retrospective_adjusted` — a current provider pull with no
  proof of historical vintage. **This is what Yahoo Finance data is.**
- `prospective_snapshot` — data captured and stored by the system at
  retrieval time (see snapshots below).
- `vintage_verified` — only with explicit independent as-of evidence; the
  module refuses the label without a `vintage_evidence` field. Yahoo data
  is never classified this way.

### The four integrity dimensions (kept distinct)

1. **Observation-time integrity** — every row's date <= the anchor.
   Enforced and tested in `data.fetch_daily`.
2. **Data-vintage integrity** — whether the exact historical value was
   available at that time. **NOT established** by a current Yahoo pull.
   Yahoo may revise history; retroactively adjusted closes embed later
   corporate actions.
3. **Corporate-action integrity** — **NOT established.** The `close` field
   consumed by this project is Yahoo's split-adjusted, **dividend-EXCLUSIVE**
   series (`indicators.quote[0].close`; the dividend-adjusted total-return
   series is `indicators.adjclose[0].adjclose`, deliberately not consumed).
   Split back-factoring reflects all splits known to the provider today,
   including those after the observation date. Realized simple returns on
   this basis are price returns and omit reinvested dividends; event records
   (dividends, splits, capital gains) are preserved and normalized by
   `corporate_actions.py`, but their presence does not make the underlying
   historical data point-in-time.
4. **Universe integrity** — **NOT established.** Single-ticker history says
   nothing about the historical investable universe; survivorship risk is
   unresolved.

The `date <= as_of` filter proves dimension 1 only. Dimensions 2–4 travel
in `provenance["known_limitations"]` and are surfaced in every advisory
document. A date-filtered retrospective dataset must never be described as
a point-in-time dataset, and retrospective simulations must be labelled as
retrospective adjusted-vintage simulations.

### Prospective snapshots

`provenance.snapshot_record(provenance, rows)` produces a deterministic,
content-hashed envelope (`neco-snapshot-1`) suitable for storing future
retrievals immutably. Same input yields byte-identical output; any change
to rows or provenance changes `content_sha256`. Phase 1 provided the
envelope mechanism only. The Phase 3 corrective revision implements the
actual capture pipeline (`snapshot_store.py`, schema `neco-snapshot-2`):
replayable persistence of the canonical rows, transaction-safe writes,
hash-recomputation verification, and offline reload without network
access. Summary-only `neco-snapshot-1` artifacts are identified as
non-replayable and are never presented as replayable.
Snapshots do not retroactively repair historical vintage limitations.

## Market calendar (`calendar_us.py`, `calendar_validate.py`)

Scope: the NYSE regular-session calendar, which is the calendar for the
US-listed equities the advisor supports. `calendar_for(market)` returns
`None` for unsupported markets so callers fail closed rather than silently
substituting the wrong calendar.

Encoded rules: weekends; New Year's Day; MLK; Presidents' Day; Memorial
(last Monday); Independence Day (observed); Labor Day; Thanksgiving;
Christmas (observed); the day after Thanksgiving when it falls on Nov 27;
and extraordinary closures with provenance, including the official NYSE
Hurricane Sandy closure of 2012-10-29 and 2012-10-30 (NYSE notice of
2012-10-26) and the September 11, 2001 closures. Good Friday is a trading
day, correctly.

`classify_sessions(dates)` returns a machine-readable report separating:

- `expected_closure` — a date that is not a session; its absence is correct
- `missing_session` — a scheduled session with no observation (`edge=true`
  for range-boundary partial periods, `false` for real mid-series gaps)
- `non_session_observation` — data present on a non-session date
- `duplicate_session` — the same session observed twice
- `unsorted` — input not in ascending order

Gap policy: missing sessions are never forward-filled. Legitimate closures
are recognized, never reported as missing data (the Sandy regression test
enforces this). Unexpected mid-series gaps produce explicit warnings in the
fetch result; the advisor continues with a machine-readable warning rather
than failing closed, because a single missing session does not invalidate
the distribution estimates — but it is always visible.

## Forecast horizon semantics

All horizons are expressed in **trading days** (1, 2, 5, 21, 252), stated
explicitly in each horizon record as `horizon_unit: "trading_days"`.
Feature windows likewise count trading sessions, not calendar days. "1m"
means 21 trading sessions; "1y" means 252 trading sessions.

## Overlapping observations and effective sample size

Forward-return windows of h trading days taken at consecutive anchor days
share h−1 of every h underlying daily returns. They are dependent; the raw
sample count is not the number of independent observations.

The engine reports, per horizon:

- `samples` — raw count of forward windows
- `n_eff_blocks = samples // h` — the non-overlapping-equivalent count:
  how many statistically independent h-length windows the sample is worth.
  This is an order-of-magnitude statement, not an exact effective sample
  size; volatility clustering makes true dependence at least this strong.
- `overlap_note` — states the dependence explicitly
- `p_up_interpretation` — P(up) is an empirical historical frequency on
  the selected sample, **not** a calibrated forecast probability

`engine.bootstrap_ci(xs, h, ...)` implements a moving-block bootstrap
(Politis & Romano 1994) that resamples contiguous blocks of h observations,
preserving within-block dependence. It is seed-controlled and deterministic.
It quantifies sampling uncertainty of the statistic only; it does not repair
data vintage, survivorship, or regime selection. Samples shorter than two
blocks get a refusal instead of an interval.

## Quantile method

Quantiles use linear interpolation between order statistics (the type-7
equivalent, matching NumPy's default). Each distribution reports
`quantile_method` and `tails_reliable` (true only when n >= 200, i.e. enough
mass in the tails for P2/P98 to mean anything). Interpolated quantiles are
smoother for small samples than the previous single-observation index
method; they do not make tail estimates robust. No minimum sample threshold
beyond `tails_reliable` is invented in Phase 1.

## What Phase 1 does NOT establish

- Genuine historical point-in-time data (vintage, corporate-action, and
  universe integrity remain open).
- Independent samples where windows overlap.
- Forecast calibration (no matured-outcome evaluation exists yet; no
  arbitrary thresholds were introduced).
- Trading profitability or predictive superiority.
- Robust tail estimation without evidence.
- Any LLM capability: no live model was integrated, and the LLM cannot
  produce, modify, or influence any numerical output. The deterministic
  engine owns all numbers; the model's text is quarantined in the
  `synthesis` field and protected by boundary tests.