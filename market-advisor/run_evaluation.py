"""Phase 2 evaluation run: fetch AAPL + MSFT snapshots and run the
walk-forward evaluation, writing the ledger DB and JSON results to
market-advisor/out/evaluation/.

This is a one-shot analysis runner, NOT a service. Deterministic given the
snapshot; the snapshot hash is recorded in the ledger.
"""
import datetime as dt
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import data as mkt_data
from evaluation import default_protocol, protocol_hash
from evaluation import ledger as L
from evaluation import walkforward as W

OUT_DIR = os.path.join(HERE, "out", "evaluation")


def fetch_snapshot(symbols, cache_path=None):
    """Fetch rows per symbol via the Phase 1 ingestion path (refusal-safe,
    validated, provenance-bearing). Caches to disk so retries never refetch
    and the run stays reproducible from the cached snapshot."""
    import pickle
    if cache_path and os.path.exists(cache_path):
        with open(cache_path, "rb") as f:
            cached = pickle.load(f)
        if list(cached.keys()) == list(symbols):
            return cached
    rows_by_symbol = {}
    for sym in symbols:
        fetched = mkt_data.fetch_daily(sym)
        rows_by_symbol[sym] = fetched["rows"]
    if cache_path:
        with open(cache_path, "wb") as f:
            pickle.dump(rows_by_symbol, f)
    return rows_by_symbol


def main():
    import sys as _sys
    os.makedirs(OUT_DIR, exist_ok=True)
    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"neco-eval-{stamp}"
    db_path = os.path.join(OUT_DIR, f"ledger_{run_id}.sqlite")
    results_path = os.path.join(OUT_DIR, f"evaluation_{run_id}.json")

    symbols = ["AAPL", "MSFT"]
    cache = os.path.join(OUT_DIR, f"snapshot_{stamp}.pkl")
    # reuse a prior cached snapshot when supplied (same provider, same
    # request parameters; the snapshot hash is recorded in the run anyway)
    for arg in _sys.argv[1:]:
        if arg.startswith("--snapshot="):
            cache = arg.split("=", 1)[1]
    print(f"snapshot cache: {cache}")
    rows_by_symbol = fetch_snapshot(symbols, cache_path=cache)
    for s, rows in rows_by_symbol.items():
        print(f"  {s}: {len(rows)} sessions, "
              f"{rows[0][0].isoformat()} .. {rows[-1][0].isoformat()}")

    protocol = default_protocol(instruments=tuple(symbols))
    conn = L.open_ledger(db_path)
    summary = W.run_walk_forward(
        conn, rows_by_symbol, run_id=run_id, protocol=protocol,
        min_rows=300,
        source_commit=None)
    print(json.dumps(summary, indent=2, default=str))

    # collect scores + evidence per instrument/horizon
    scores = {}
    cur = conn.execute(
        "SELECT s.metric_json, p.instrument, p.horizon, s.evidence_status "
        "FROM scores s JOIN predictions p "
        "ON p.prediction_id = s.prediction_id "
        "ORDER BY p.instrument, p.horizon")
    for mjson, inst, h, ev in cur.fetchall():
        scores.setdefault(inst, {})[str(h)] = {"metrics": json.loads(mjson),
                                               "evidence_status": ev}
    export = L.export_ledger(conn)
    out = {"run_id": run_id, "summary": summary,
           "scores_by_instrument_horizon": scores,
           "ledger_schema_version": export["ledger_schema_version"],
           "export_sha256": export["export_sha256"],
           "data_vintage": protocol["vintage_classification"],
           "terminology": ("historical walk-forward simulation using "
                           "retrospective adjusted data; NOT a genuine "
                           "point-in-time backtest")}
    with open(results_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, default=str)
    conn.close()
    print(f"\nledger:  {db_path}")
    print(f"results: {results_path}")
    print(f"export sha256: {export['export_sha256']}")


if __name__ == "__main__":
    main()