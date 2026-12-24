"""Phase 3 CLI: capture and verify immutable market-data snapshots.

One-shot command-line tool, NOT a service or scheduler:

  capture:  python snapshot_cli.py capture AAPL MSFT [--store-dir=DIR]
            Fetches each symbol through the refusal-safe data.fetch_daily
            path and persists the exact response as an immutable snapshot
            (payload.json + manifest.json, atomic writes, deterministic
            content identity, secrets refused). Repeated capture of
            identical content is a no-op ('duplicate'); conflicting content
            under the same identity fails loudly.

  verify:   python snapshot_cli.py verify <snapshot_dir>
            Re-reads a stored snapshot, recomputes hashes, and reports
            corruption or tampering. Exit code 1 on failure.

Snapshots live under out/snapshots/ (git-ignored). Nothing here schedules,
polls, or runs continuously.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import data as mkt_data
import snapshot_store as SS


def cmd_capture(args) -> int:
    store_dir = args.store_dir or SS.default_store_dir()
    os.makedirs(store_dir, exist_ok=True)
    results = []
    for sym in args.symbols:
        fetched = mkt_data.fetch_daily(sym)
        try:
            rec = SS.capture_and_store(fetched, store_dir)
        except SS.SnapshotError as e:
            print(f"{sym}: REFUSED - {e}")
            return 2
        results.append({
            "symbol": sym,
            "status": rec["status"],
            "snapshot_dir": rec["snapshot_dir"],
            "content_sha256": rec["content_sha256"],
            "manifest_sha256": rec["manifest_sha256"],
            "vintage_classification":
                fetched["vintage_classification"],
            "n_rows": len(fetched["rows"]),
            "quality_warnings": fetched.get("calendar_warnings", []),
        })
        print(f"{sym}: {rec['status']}  {rec['snapshot_dir']}")
    print(json.dumps(results, indent=2))
    return 0


def cmd_verify(args) -> int:
    report = SS.verify_snapshot(args.snapshot_dir)
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_cap = sub.add_parser("capture", help="fetch and store snapshots")
    p_cap.add_argument("symbols", nargs="+")
    p_cap.add_argument("--store-dir", default=None)
    p_cap.set_defaults(fn=cmd_capture)
    p_ver = sub.add_parser("verify", help="verify a stored snapshot")
    p_ver.add_argument("snapshot_dir")
    p_ver.set_defaults(fn=cmd_verify)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())