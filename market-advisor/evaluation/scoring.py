"""Hand-verifiable forecast scoring metrics (stdlib only).

Conventions (fixed in the evaluation protocol):
  - outcomes and forecasts are SIMPLE returns (p_target/p_origin - 1)
  - quantile loss (pinball): for quantile level p and error e = y - q,
      loss = max(p*e, (p-1)*e)
  - Brier is computed ONLY for genuine probabilistic forecasts. A historical
    frequency labeled `p_up` is flagged NON-PROBABILISTIC and reported as a
    descriptive base-rate comparison, never scored as a calibrated
    probability forecast.
"""
import math

QUANTILE_LEVELS = {
    "p10": 0.10, "p50": 0.50, "p90": 0.90,
    "p02": 0.02, "p98": 0.98,
}


def _require_finite(pairs):
    for name, xs in pairs:
        for x in xs:
            if x is None or not math.isfinite(x):
                raise ValueError(f"metric input contains missing/non-finite: {name}")


def mae(forecasts, outcomes):
    _require_finite([("f", forecasts), ("y", outcomes)])
    if len(forecasts) != len(outcomes) or not forecasts:
        raise ValueError("paired samples required")
    return sum(abs(f - y) for f, y in zip(forecasts, outcomes)) / len(forecasts)


def rmse(forecasts, outcomes):
    _require_finite([("f", forecasts), ("y", outcomes)])
    if len(forecasts) != len(outcomes) or not forecasts:
        raise ValueError("paired samples required")
    return math.sqrt(sum((f - y) ** 2 for f, y in zip(forecasts, outcomes))
                     / len(forecasts))


def bias(forecasts, outcomes):
    """Mean forecast error (positive = over-forecast)."""
    _require_finite([("f", forecasts), ("y", outcomes)])
    if len(forecasts) != len(outcomes) or not forecasts:
        raise ValueError("paired samples required")
    return sum(f - y for f, y in zip(forecasts, outcomes)) / len(forecasts)


def directional_accuracy(forecasts, outcomes):
    """Share of origins where sign(forecast central move) == sign(outcome).

    Descriptive only: the engine's central move is an empirical median, not
    a directional probability forecast.
    """
    _require_finite([("f", forecasts), ("y", outcomes)])
    if len(forecasts) != len(outcomes) or not forecasts:
        raise ValueError("paired samples required")
    hits = sum(1 for f, y in zip(forecasts, outcomes)
               if (f > 0 and y > 0) or (f < 0 and y < 0)
               or (f == 0 and y == 0))
    return hits / len(forecasts)


def pinball(forecast_q, outcome):
    """Single pinball loss for one quantile level."""
    p = forecast_q["level"]
    e = outcome - forecast_q["value"]
    return max(p * e, (p - 1) * e)


def quantile_loss(quantile_forecasts, outcomes):
    """quantile_forecasts: list of dicts {level, value}; outcomes: parallel."""
    _require_finite([("y", outcomes)])
    if len(quantile_forecasts) != len(outcomes):
        raise ValueError("paired samples required")
    for qf in quantile_forecasts:
        if not math.isfinite(qf["value"]):
            raise ValueError("quantile value must be finite")
        if not (0 < qf["level"] < 1):
            raise ValueError("quantile level must be in (0,1)")
    total = 0.0
    for qf, y in zip(quantile_forecasts, outcomes):
        p = qf["level"]
        e = y - qf["value"]
        total += max(p * e, (p - 1) * e)
    return total / len(outcomes)


def interval_coverage_80(lower, upper, outcomes):
    """Share of outcomes inside the [p10, p90] interval."""
    _require_finite([("lo", lower), ("hi", upper), ("y", outcomes)])
    if not (len(lower) == len(upper) == len(outcomes)):
        raise ValueError("paired samples required")
    inside = sum(1 for lo, hi, y in zip(lower, upper, outcomes) if lo <= y <= hi)
    return inside / len(outcomes)


def brier(probability_forecast, outcome_binary):
    """ONLY for genuine probabilistic forecasts (p in [0,1], finite)."""
    _require_finite([("p", probability_forecast), ("y", outcome_binary)])
    if len(probability_forecast) != len(outcome_binary) or not probability_forecast:
        raise ValueError("paired samples required")
    for p in probability_forecast:
        if not (0.0 <= p <= 1.0):
            raise ValueError("probability outside [0,1]")
    for y in outcome_binary:
        if y not in (0, 1):
            raise ValueError("binary outcome must be 0/1")
    return sum((p - y) ** 2
               for p, y in zip(probability_forecast, outcome_binary)) \
        / len(probability_forecast)


def base_rate_brier_reference(binary_outcomes):
    """Constant-forecast Brier at the sample base rate.

    Returned WITH an explicit note: comparing a model's Brier to the
    in-sample base rate does NOT establish skill or a tradable edge.
    """
    if not binary_outcomes:
        raise ValueError("empty sample")
    for y in binary_outcomes:
        if y not in (0, 1):
            raise ValueError("binary outcome must be 0/1")
    rate = sum(binary_outcomes) / len(binary_outcomes)
    return {
        "base_rate": rate,
        "brier_at_base_rate": rate * (1 - rate) + (rate - rate) ** 2 * 0,
        "note": "in-sample base-rate reference; NOT evidence of skill or edge",
    }


def score_horizon(preds, outcomes, quantile_maps=None):
    """Score one horizon's paired (forecast central, outcome) samples.

    preds: list of dicts with keys: central (float or None), p10/p90 (float
    or None), p_up (float, flagged non-probabilistic).
    outcomes: parallel list of realized simple returns.
    Returns a metrics dict; anything not computable is None with a reason,
    never fabricated.
    """
    n = len(preds)
    out = {"n": n}
    centrals, ys = [], []
    for p, y in zip(preds, outcomes):
        if p.get("central") is None or y is None or not math.isfinite(y):
            continue
        centrals.append(p["central"])
        ys.append(y)
    if len(centrals) >= 2:
        out["mae"] = mae(centrals, ys)
        out["rmse"] = rmse(centrals, ys)
        out["bias"] = bias(centrals, ys)
        out["directional_accuracy"] = directional_accuracy(centrals, ys)
    else:
        out["point_metrics"] = "insufficient paired samples"
    los, his = [], []
    los_y, lo_q, hi_q = [], [], []
    for p, y in zip(preds, outcomes):
        if p.get("p10") is None or p.get("p90") is None or y is None:
            continue
        lo_q.append({"level": 0.10, "value": p["p10"]})
        hi_q.append({"level": 0.90, "value": p["p90"]})
        los_y.append(y)
    if len(los_y) >= 2:
        ql = (quantile_loss(lo_q, los_y) + quantile_loss(hi_q, los_y)) / 2
        out["quantile_loss_mean_p10_p90"] = ql
        out["interval_coverage_80"] = interval_coverage_80(
            [q["value"] for q in lo_q], [q["value"] for q in hi_q], los_y)
    else:
        out["distribution_metrics"] = "insufficient paired samples"
    # p_up: descriptive base-rate comparison ONLY
    p_ups = [p["p_up"] for p in preds if p.get("p_up") is not None]
    if p_ups:
        out["p_up_descriptive_mean"] = sum(p_ups) / len(p_ups)
        out["p_up_note"] = ("historical frequency on the training sample; "
                            "NOT a calibrated probability; no Brier score is "
                            "computed from it")
    out["brier"] = None
    out["brier_note"] = ("not computed: the engine emits no genuine "
                         "probabilistic forecast; fabricating one from a "
                         "historical frequency is prohibited")
    return out