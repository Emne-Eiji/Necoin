"""Evidence engine: empirical forward-return distributions per horizon.

Instead of textbook constants, every horizon gets the ticker's OWN historical
distribution of forward returns over its full history, optionally conditioned
on the current volatility regime (walk-forward, point-in-time labels). When
the conditional sample is too thin the engine falls back to the unconditional
distribution and says so: fail closed, never invent precision.

Caveat carried honestly into the report: overlapping forward windows are
autocorrelated, so effective sample size is smaller than the raw count.
"""
import math

from features import std

HORIZONS = [
    ("24h (1 trading day)", 1),
    ("2 days", 2),
    ("1 week (5 trading days)", 5),
    ("1 month (21 trading days)", 21),
    ("1 year (252 trading days)", 252),
]
MIN_COND_SAMPLES = 30


def regime_series(rows):
    """Per-day volatility-regime label using ONLY data up to that day."""
    closes = [c for _, c in rows]
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))]
    labels = [None] * len(closes)
    for i in range(252, len(closes)):
        long_vol = std(rets[i - 251: i + 1])   # 252 returns ending today
        short_vol = std(rets[max(1, i - 20): i + 1])  # 21 returns ending today
        if long_vol > 0:
            r = short_vol / long_vol
            labels[i] = "high" if r > 1.25 else ("low" if r < 0.80 else "normal")
    return labels


def _quantile(sorted_xs, p):
    n = len(sorted_xs)
    k = min(n - 1, max(0, int(p * n)))
    return sorted_xs[k]


def _dist(xs):
    if not xs:
        return None
    s = sorted(xs)
    n = len(s)
    return {
        "n": n,
        "median_pct": round((math.exp(_quantile(s, 0.50)) - 1) * 100, 2),
        "mean_pct": round((math.exp(sum(xs) / n) - 1) * 100, 2),
        "p10_pct": round((math.exp(_quantile(s, 0.10)) - 1) * 100, 2),
        "p90_pct": round((math.exp(_quantile(s, 0.90)) - 1) * 100, 2),
        "p02_pct": round((math.exp(_quantile(s, 0.02)) - 1) * 100, 2),
        "p98_pct": round((math.exp(_quantile(s, 0.98)) - 1) * 100, 2),
        "p_up": round(sum(1 for x in xs if x > 0) / n, 3),
    }


def _direction_confidence(h, d, feats):
    """Honest caps. Magnitude confidence can be high; direction never is."""
    base = {1: "low", 2: "low", 5: "low", 21: "low", 252: "low"}[h]
    if h >= 21 and d and abs(d["p_up"] - 0.5) > 0.05:
        agree = (feats["trend_50_200"] == "uptrend" and d["median_pct"] > 0) or \
                (feats["trend_50_200"] == "downtrend" and d["median_pct"] < 0)
        if agree and d["n"] >= 60:
            base = "low-moderate"
    return base


def _magnitude_confidence(d, feats):
    if not d:
        return "refused"
    if d["n"] >= 200 and feats["vol21_ann"]:
        return "high"
    if d["n"] >= 100:
        return "moderate"
    return "low"


def horizon_table(rows, feats):
    closes = [c for _, c in rows]
    labels = regime_series(rows)
    out = []
    for label, h in HORIZONS:
        fwds = [(i, math.log(closes[i + h] / closes[i]))
                for i in range(len(closes) - h)]
        base = [x for _, x in fwds]
        cond = [x for i, x in fwds if labels[i] == feats["vol_regime"]]
        if len(cond) >= MIN_COND_SAMPLES and len(cond) < 0.9 * len(base):
            d, basis, samples = _dist(cond), "regime-conditional", len(cond)
        else:
            d, basis, samples = _dist(base), "unconditional (full history)", len(base)
        if d is None:
            out.append({"horizon": label, "refused": "insufficient history"})
            continue
        # Volatility-implied cross-check (what PR-VC-01 would give alone)
        vol_imp = None
        if feats["vol21_ann"]:
            sig = feats["vol21_ann"] * math.sqrt(h / 252)
            vol_imp = round(sig * 100, 2)
        out.append({
            "horizon": label,
            "trading_days": h,
            **d,
            "basis": basis,
            "samples": samples,
            "vol_implied_1sd_pct": vol_imp,
            "direction_confidence": _direction_confidence(h, d, feats),
            "magnitude_confidence": _magnitude_confidence(d, feats),
        })
    return out