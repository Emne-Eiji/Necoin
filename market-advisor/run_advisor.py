#!/usr/bin/env python3
"""NECOIN market advisor — live run.

Usage:
    python run_advisor.py AAPL MSFT [--context live_context.json] [--out out]

Writes out/<TICKER>_advisory.md and out/advisory_bundle.json.
Exit code 2 if any ticker was refused (fail closed, never guess).
"""
import argparse
import datetime as dt
import json
import os
import sys

import advisory
import data
import engine
import features
import principles


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tickers", nargs="+")
    ap.add_argument("--context", default=None,
                    help="live_context.json with news/event bullets per ticker")
    ap.add_argument("--out", default="out")
    a = ap.parse_args()

    ctx = {}
    if a.context and os.path.exists(a.context):
        with open(a.context, encoding="utf-8") as f:
            ctx = json.load(f)

    os.makedirs(a.out, exist_ok=True)
    bundle = {
        "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "principles_used": [p["id"] for p in principles.PRINCIPLES],
        "tickers": [],
    }
    refused = False
    for t in a.tickers:
        try:
            d = data.fetch_daily(t)
        except Exception as e:  # noqa: BLE001 — refusal is a feature
            print(f"[REFUSED] {t}: {e}")
            bundle["tickers"].append({"symbol": t.upper(), "status": "refused",
                                      "reason": str(e)})
            refused = True
            continue
        f = features.features(d["rows"])
        horizons = engine.horizon_table(d["rows"], f)
        doc = advisory.render(t.upper(), d, f, horizons,
                              principles.PRINCIPLES, ctx.get(t.upper(), {}))
        md = os.path.join(a.out, f"{t.upper()}_advisory.md")
        with open(md, "w", encoding="utf-8") as fh:
            fh.write(doc)
        bundle["tickers"].append({
            "symbol": t.upper(), "status": "ok", "data_sha256": d["data_sha256"],
            "features": f, "horizons": horizons, "report": md,
        })
        print(f"[OK] {t.upper()}: as-of {f['last_date']} close {f['last_close']} "
              f"regime={f['vol_regime']} trend={f['trend_50_200']} -> {md}")
    with open(os.path.join(a.out, "advisory_bundle.json"), "w", encoding="utf-8") as fh:
        json.dump(bundle, fh, indent=2)
    sys.exit(2 if refused else 0)


if __name__ == "__main__":
    main()