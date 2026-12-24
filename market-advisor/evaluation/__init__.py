"""Versioned evaluation protocol for historical walk-forward simulation.

Phase 2. The protocol is frozen BEFORE any results are examined: it fixes
instruments, horizons, origin frequency, training-window policy, eligibility
rules, outcome definitions, metrics, benchmarks, and dependence treatment.
The JSON form is hashed and stored with every evaluation run, so a run can
be audited against the exact configuration that produced it.

Deliberate choices (documented, preregistered):
  - Training window: EXPANDING (all eligible history up to the origin).
    Rationale: the Phase 1 engine estimates empirical forward-return
    distributions that benefit from all available history, and a rolling
    window would silently discard information without any preregistered
    statistical justification. The alternative (rolling) is NOT evaluated
    in Phase 2 to avoid result-shopping between window policies.
  - Origins: every Nth trading session (stride), ascending order only.
  - No parameter tuning of any kind against evaluation outcomes.
"""
import hashlib
import json

PROTOCOL_VERSION = "neco-eval-1"

HORIZONS = [1, 2, 5, 21, 252]          # trading sessions
HORIZON_UNIT = "trading_sessions"
RETURN_DEFINITION = "simple_return"    # outcome: p_target/p_origin - 1
MIN_TRAIN_SAMPLES = 30                 # matches engine MIN_COND_SAMPLES
ORIGIN_STRIDE = 5                      # every 5th trading session
EVIDENCE_VERSION = "neco-evidence-1"


def default_protocol(instruments=("AAPL", "MSFT"), market="NYSE") -> dict:
    return {
        "protocol_version": PROTOCOL_VERSION,
        "instruments": list(instruments),
        "market": market,
        "horizons_trading_sessions": HORIZONS,
        "horizon_unit": HORIZON_UNIT,
        "return_definition": RETURN_DEFINITION,
        "origin_stride_sessions": ORIGIN_STRIDE,
        "training_window_policy": "expanding",
        "training_start_rule": "first session with at least MIN_TRAIN_SAMPLES "
                                "fully-matured forward-return examples",
        "min_train_samples": MIN_TRAIN_SAMPLES,
        "regime_conditioning": "as in engine.horizon_table (vol regime of the "
                                "origin), fallback to unconditional",
        "provider": "yahoo_finance_chart_v8",
        "vintage_classification": "historical_retrospective_adjusted",
        "price_field": "close",
        "adjustment_policy": "retrospectively_adjusted",
        "outcome_definition": "simple return between close at origin session "
                               "and close h trading sessions later; the "
                               "outcome is mature only when the target "
                               "session's close is observed in the snapshot",
        "metrics": ["mae", "rmse", "bias", "directional_accuracy",
                    "quantile_loss_p10_p90", "pinball_p50", "interval_coverage_80",
                    "brier_vs_base_rate_flagged_nonprobabilistic"],
        "benchmarks": {
            "zero_return": "point forecast of 0 for every origin",
            "expanding_base_rate": "empirical P(up) over fully-matured "
                                    "training forward returns at the origin "
                                    "(descriptive comparison only; flagged "
                                    "non-probabilistic)",
            "vol_scaled": "vol21_ann * sqrt(h/252) as a 1-sigma magnitude "
                          "reference",
        },
        "dependence_treatment": "moving-block bootstrap on non-overlapping "
                                 "block count floor(n/matured_h); reported as "
                                 "order-of-magnitude, never as exact n_eff",
        "exclusion_rules": [
            "origins with fewer than MIN_TRAIN_SAMPLES fully-matured forward "
            "examples for the horizon are refused and recorded",
            "origins whose h-session target close is absent from the data are "
            "recorded unscorable, never forward-filled",
            "observations on non-NYSE sessions invalidate maturity (calendar "
            "check at scoring time)",
        ],
        "evidence_status_vocabulary": [
            "descriptive_only", "insufficient_evidence", "exploratory",
            "evaluated_not_calibrated", "calibration_evidence_available",
            "evaluation_invalid",
        ],
        "no_retrospective_optimization": True,
    }


def protocol_hash(protocol: dict) -> str:
    raw = json.dumps(protocol, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def validate_protocol(protocol: dict) -> None:
    """Reject protocols that violate preregistration invariants."""
    if protocol.get("protocol_version") != PROTOCOL_VERSION:
        raise ValueError("unknown protocol_version")
    if protocol.get("horizon_unit") != HORIZON_UNIT:
        raise ValueError("horizons must use trading-session semantics")
    if protocol.get("training_window_policy") not in ("expanding", "rolling"):
        raise ValueError("unknown training_window_policy")
    if not protocol.get("instruments"):
        raise ValueError("protocol must name instruments")
    if protocol.get("min_train_samples", 0) < 1:
        raise ValueError("min_train_samples must be >= 1")
    for k in ("metrics", "benchmarks", "dependence_treatment"):
        if not protocol.get(k):
            raise ValueError(f"protocol must define {k}")