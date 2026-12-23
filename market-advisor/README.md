# NECOIN Market Advisor (traditional domain consumer)

A read-only consumer of market truth: it fetches point-in-time price history,
computes each ticker's own empirical forward-return distribution per horizon
(24h / 2d / 1w / 1m / 1y), conditions it on the current volatility regime, and
reports calibrated ranges with honest confidence labels. It refuses rather
than guesses.

Relationship to `../prompt-suite`: the advisor is deliberately OUTSIDE the
suite. It never writes artifacts into the suite store, never authorizes
capital (golden rule 7), and consumes only public price data plus cited live
context. A future live P0-P6 run of the suite would feed released
`principle_record`s into this advisor as additional principle cards.

## Run

```
python run_advisor.py AAPL MSFT [--context live_context.json]
```

- `data.py` — Stooq fetch, PIT filter, staleness gate, sha256 fingerprint.
- `features.py` — vol, momentum, trend, drawdown.
- `engine.py` — empirical forward-return distributions, regime conditioning.
- `principles.py` — the only principles the advisor may cite (each has a
  real citation and a bounded role in the engine).
- `advisory.py` — renders `out/<TICKER>_advisory.md`.
- `live_context.json` — optional news/event bullets per ticker; every bullet
  must carry a source URL.

Exit code 2 means at least one ticker was refused. Fail closed.