#!/usr/bin/env python3
"""Export the platform's trading knowledge as a versioned, hash-checked store.

knowledge/knowledge.json is the ONLY source of principles the platform may
use. It is deliberately independent of any AI model: swap the model by
editing config.json, never by touching this file.
"""
import datetime as dt
import hashlib
import json
import os

import principles

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "knowledge")


def main():
    os.makedirs(OUT, exist_ok=True)
    body = {
        "store": "necoin-knowledge",
        "version": "1.0.0",
        "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "domain": "traditional",
        "principles": principles.PRINCIPLES,
        "rules": [
            "An advisory may cite only principles listed in this store.",
            "Magnitude ranges come from the deterministic engine, never from the model.",
            "Direction confidence caps are fixed by the engine, never raised by the model.",
            "The model interprets evidence; it does not create numbers.",
            "No synthesis in this store authorizes capital (golden rule 7).",
        ],
    }
    raw = json.dumps(body["principles"], sort_keys=True, indent=2)
    body["principles_sha256"] = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    path = os.path.join(OUT, "knowledge.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(body, f, indent=2)
    print("knowledge store written:", path)
    print("principles_sha256:", body["principles_sha256"][:32], "...")


if __name__ == "__main__":
    main()