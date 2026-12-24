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


def fetch_snapshot(symbols, cache_path=None, store_captured: bool = True):
    """Fetch rows per symbol via the Phase 1 ingestion path (refusal-safe,
    validated, provenance-bearing). Caches to disk so retries never refetch
    and the run stays reproducible from the cached snapshot.

    Returns (rows_by_symbol, fetched_by_symbol). fetched_by_symbol carries
    the full fetch_daily result (provenance, calendar report) for fresh
    fetches; it is None for symbols loaded from a pre-existing cache."""
    import pickle
    if cache_path and os.path.exists(cache_path):
        with open(cache_path, "rb") as f:
            cached = pickle.load(f)
        if list(cached.keys()) == list(symbols):
            return cached, {s: None for s in symbols}
    rows_by_symbol = {}
    fetched_by_symbol = {}
    for sym in symbols:
        fetched = mkt_data.fetch_daily(sym)
        rows_by_symbol[sym] = fetched["rows"]
        fetched_by_symbol[sym] = fetched
    if cache_path:
        with open(cache_path, "wb") as f:
            pickle.dump(rows_by_symbol, f)
    if store_captured:
        try:
            import snapshot_store as SS
            store_dir = SS.default_store_dir()
            for sym in symbols:
                rec = SS.capture_and_store(fetched_by_symbol[sym], store_dir)
                print(f"snapshot store: {sym} {rec['status']} "
                      f"{rec['content_sha256'][:12]}")
        except Exception as e:  # warn, never fail the run on store I/O
            print(f"WARNING: snapshot store capture failed: {e}")
    else:
        print("snapshot store: skipped (--no-snapshot-store)")
    return rows_by_symbol, fetched_by_symbol


def _cached_provenance(sym: str, cache_path: str) -> dict:
    """Provenance for rows loaded from a pre-existing pkl cache. The cache
    carries no retrieval-time metadata, so identity is the cache file's own
    content hash and the vintage limitation is stated explicitly."""
    import hashlib
    with open(cache_path, "rb") as f:
        file_sha = hashlib.sha256(f.read()).hexdigest()
    return {
        "provider": "yahoo_finance_chart_v8 (local pkl cache)",
        "source_url": None,
        "symbol": sym,
        "fetched_at_utc": None,  # unknown: the pkl stores no retrieval time
        "requested_start": None,
        "requested_end": None,
        "actual_first": None,
        "actual_last": None,
        "n_rows": -1,
        "frequency": "1_day",
        "price_field": "close",
        "adjustment_policy": "retrospectively_adjusted",
        "currency": None,
        "payload_sha256": file_sha,
        "vintage_classification": "historical_retrospective_adjusted",
        "vintage_evidence": None,
        "schema_version": "neco-prov-1",
        "known_limitations": [
            "rows loaded from a local pkl cache with no retrieval-time "
            "provenance; the cache file hash is the only identity available",
        ],
    }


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
    no_store = "--no-snapshot-store" in _sys.argv[1:]
    rows_by_symbol, fetched_by_symbol = fetch_snapshot(
        symbols, cache_path=cache, store_captured=not no_store)
    if fetched_by_symbol.get("AAPL") is None:
        print("note: rows loaded from a supplied pkl cache; the snapshot "
              "store captures on fresh fetches, not on cached rows")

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