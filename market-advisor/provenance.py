"""Typed data provenance for the NECOIN advisor (stdlib only).

Phase 1 (Stage C). A provenance record accompanies every fetched dataset and
travels with it into features/engine/report output. It makes the data's
VINTAGE explicit so a retrospective Yahoo pull can never be mistaken for a
genuine point-in-time archive.

The four integrity dimensions are kept distinct (assignment 6.C1):
  1. observation_time   : every row's date <= the anchor (as_of). TESTABLE and
                          enforced in data.fetch_daily.
  2. data_vintage       : whether the exact historical VALUE was available at
                          that time. Yahoo does NOT prove this. CANNOT be
                          established from a current pull.
  3. corporate_action   : whether adjusted/unadjusted handling uses only
                          info available at the time. Yahoo 'close' is
                          retroactively adjusted; NOT proven point-in-time.
  4. universe           : whether the instrument set reflects the historical
                          investable universe. Single-ticker pulls say nothing;
                          survivorship risk is UNRESOLVED.

Vintage classification (6.C3):
  - historical_retrospective_adjusted : current provider pull, no vintage proof
  - prospective_snapshot              : captured/stored by us at retrieval time
  - vintage_verified                  : only with independent as-of evidence
                                        (never assigned by this module)

This module is pure data + validation; it performs no I/O.
"""
import datetime as dt
import hashlib
import json

# Vintage classifications the system is allowed to assign.
VINTAGE_RETROSPECTIVE = "historical_retrospective_adjusted"
VINTAGE_PROSPECTIVE = "prospective_snapshot"
VINTAGE_VERIFIED = "vintage_verified"
VALID_VINTAGES = {VINTAGE_RETROSPECTIVE, VINTAGE_PROSPECTIVE, VINTAGE_VERIFIED}

# Adjustment policy values we can honestly report for Yahoo v8 chart 'close'.
ADJUSTMENT_RETROSPECTIVE = "retrospectively_adjusted"  # provider-adjusted
ADJUSTMENT_UNADJUSTED = "unadjusted"


def make_provenance(symbol: str, url: str, fetched_at: str,
                    requested_start: str | None, requested_end: str | None,
                    actual_first: str | None, actual_last: str | None,
                    n_rows: int, frequency: str,
                    price_field: str, adjustment_policy: str,
                    currency: str | None, payload_sha256: str,
                    vintage: str = VINTAGE_RETROSPECTIVE,
                    provider: str = "yahoo_finance_chart_v8",
                    limitations: list[str] | None = None,
                    vintage_evidence: str | None = None) -> dict:
    """Build a validated provenance record. Raises ValueError on bad input."""
    if vintage not in VALID_VINTAGES:
        raise ValueError(f"invalid vintage classification: {vintage}")
    if n_rows < 0:
        raise ValueError("n_rows must be >= 0")
    if vintage == VINTAGE_VERIFIED and not vintage_evidence:
        raise ValueError("vintage_verified requires explicit vintage_evidence "
                         "(independent as-of proof); refusing an unevidenced claim")
    rec = {
        "provider": provider,
        "source_url": url,
        "symbol": symbol,
        "fetched_at_utc": fetched_at,
        "requested_start": requested_start,
        "requested_end": requested_end,
        "actual_first_date": actual_first,
        "actual_last_date": actual_last,
        "n_rows": n_rows,
        "frequency": frequency,
        "price_field": price_field,
        "adjustment_policy": adjustment_policy,
        "currency": currency,
        "payload_sha256": payload_sha256,
        "vintage_classification": vintage,
        "vintage_evidence": vintage_evidence,
        "schema_version": "neco-prov-1",
        "known_limitations": list(limitations or []),
    }
    validate_provenance(rec)
    return rec


# Standing limitations that ALWAYS apply to a Yahoo retrospective pull.
YAHOO_RETROSPECTIVE_LIMITATIONS = [
    "data_vintage NOT established: a current pull cannot prove what the "
    "provider showed on each historical date",
    "corporate_action integrity NOT established: 'close' is the provider's "
    "SPLIT-adjusted, DIVIDEND-EXCLUSIVE series, retroactively back-factored "
    "for later splits; total-return outcomes would require indicators."
    "adjclose, which this project does not consume",
    "universe integrity NOT established: single-ticker history says nothing "
    "about the historical investable universe (survivorship risk)",
    "provider may revise historical values without notice",
]


def validate_provenance(rec: dict) -> None:
    """Structural + semantic validation. Raises ValueError on any problem."""
    required = ["provider", "symbol", "fetched_at_utc", "n_rows", "frequency",
                "price_field", "adjustment_policy", "vintage_classification",
                "schema_version"]
    for k in required:
        if k not in rec:
            raise ValueError(f"provenance missing required field: {k}")
    if rec["vintage_classification"] not in VALID_VINTAGES:
        raise ValueError(f"invalid vintage: {rec['vintage_classification']}")
    if not isinstance(rec["n_rows"], int) or rec["n_rows"] < 0:
        raise ValueError("n_rows must be a non-negative int")
    # vintage_verified must not be asserted without evidence fields.
    if rec["vintage_classification"] == VINTAGE_VERIFIED and \
            not rec.get("known_limitations") == []:
        # vintage_verified requires positive as-of evidence, not just a label.
        raise ValueError("vintage_verified requires independent as-of evidence; "
                         "refusing an unevidenced verified claim")


def snapshot_record(provenance: dict, rows: list[tuple]) -> dict:
    """Build an immutable prospective snapshot envelope (6.C5).

    Deterministic: given the same provenance + rows it produces byte-identical
    output, so a stored snapshot can be re-hashed and compared. The content
    hash covers the row data and provenance so any later change is detectable.
    """
    row_payload = json.dumps([[d.isoformat(), c] for d, c in rows],
                             sort_keys=True, separators=(",", ":"))
    prov_payload = json.dumps(provenance, sort_keys=True, separators=(",", ":"))
    content_hash = hashlib.sha256(
        (prov_payload + "|" + row_payload).encode("utf-8")).hexdigest()
    return {
        "snapshot_schema": "neco-snapshot-1",
        "recorded_at_utc": provenance["fetched_at_utc"],
        "provider": provenance["provider"],
        "symbol": provenance["symbol"],
        "vintage_classification": VINTAGE_PROSPECTIVE,
        "adjustment_policy": provenance["adjustment_policy"],
        "provenance": provenance,
        "n_rows": len(rows),
        "first_date": rows[0][0].isoformat() if rows else None,
        "last_date": rows[-1][0].isoformat() if rows else None,
        "content_sha256": content_hash,
        "immutable": True,
    }