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
    """Linear-interpolation quantile (the 'linear' method, matching
    statistics.quantiles default and NumPy's default).

    Phase 1 (E4): the previous implementation selected a single sorted
    observation via integer index int(p*n). That is unbiased but coarse:
    for n=30 it can only return one of the 30 observed values, so P2/P98
    tails were effectively order statistics with large sampling error, and
    for small n the reported extreme quantiles jumped discretely. Interpolated
    quantiles are smoother for small samples; they do NOT make tail estimates
    robust — see quantile_method / tails_reliable below.
    """
    n = len(sorted_xs)
    if n == 1:
        return sorted_xs[0]
    h = p * (n - 1)
    lo = int(h)
    hi = min(lo + 1, n - 1)
    frac = h - lo
    return sorted_xs[lo] * (1 - frac) + sorted_xs[hi] * frac


# Phase 1 (E2): non-overlapping-block effective sample size.
#
# Consecutive forward returns of length h share h-1 of every h underlying
# daily returns, so they are strongly dependent. For a moving average of h
# consecutive daily log-returns, the variance of the mean is inflated by the
# factor (2h-1)/(2h-1)... more precisely for iid daily returns Var(mean_h)
# = sigma^2/h (vs sigma^2 for a single independent observation is wrong; an
# independent single-day observation has variance sigma^2 and the mean of h
# days has sigma^2/h). The honest dependence-aware statement is:
#   the information content of N overlapping h-length samples is comparable
#   to N/h NON-OVERLAPPING h-length samples.
# n_eff = floor(n / h) is therefore reported as the non-overlapping block
# count: the number of statistically independent windows you would need for
# the same total daily-return coverage. Assumptions and limits:
#   - valid as an ORDER OF MAGNITUDE only; daily returns are not iid,
#   - volatility clustering makes true dependence at least this strong,
#   - it is not a bootstrap; interval estimates still require block methods
#     (see bootstrap_ci below).
def effective_sample_size(n: int, h: int) -> int:
    """Non-overlapping-block effective count: how many independent h-length
    windows the sample is worth. floor(n/h); 0 for an empty sample."""
    if n <= 0 or h <= 0:
        return 0
    return n // h


def bootstrap_ci(xs, h: int, stat: str = "median", stat_fn=None,
                 reps: int = 2000, seed: int = 20261222,
                 alpha: float = 0.05):
    """Moving-block bootstrap CI that RESPECTS overlap in the forward windows.

    The sample is a sequence of forward returns taken at consecutive anchor
    days; dependence extends roughly h anchor days. We therefore resample
    contiguous BLOCKS of h consecutive observations (moving-block bootstrap,
    Politis & Romano 1994), which preserves within-block dependence, and
    recompute the statistic on each resample.

    Returns {"method", "block_len", "reps", "seed", "stat",
             "ci_lo", "ci_hi"} in the same units as the input xs (log returns
    unless stat_fn says otherwise), or None when the sample is too small to
    block (len < 2*block_len).

    Deliberate limits (do not over-read this):
      - it quantifies sampling uncertainty of the statistic ONLY;
      - it does not repair data vintage, survivorship or regime selection;
      - it assumes the block captures the dependence; longer-range dependence
        (regime persistence) is not modelled.
    """
    import random
    n = len(xs)
    if n == 0:
        return None
    block = max(1, int(h))
    if stat_fn is None:
        if stat == "median":
            def stat_fn(v):
                s = sorted(v)
                return _quantile(s, 0.50)
        else:
            def stat_fn(v):
                return sum(v) / len(v)
    if n < 2 * block:
        return {
            "method": "moving-block bootstrap",
            "block_len": block, "reps": 0, "seed": seed, "stat": stat,
            "ci_lo": None, "ci_hi": None,
            "note": f"sample n={n} < 2 blocks ({2*block}): CI refused, "
                    f"dependence too strong to estimate at this length",
        }
    rng = random.Random(seed)
    n_blocks = n // block  # blocks that fit without wrap; conservative
    stats = []
    for _ in range(reps):
        sample = []
        for _b in range(n_blocks):
            start = rng.randrange(0, n - block + 1)
            sample.extend(xs[start:start + block])
        stats.append(stat_fn(sample))
    stats.sort()
    lo_i = max(0, int((alpha / 2) * len(stats)))
    hi_i = min(len(stats) - 1, int((1 - alpha / 2) * len(stats)))
    return {
        "method": "moving-block bootstrap",
        "block_len": block, "reps": reps, "seed": seed, "stat": stat,
        "ci_lo": round(stats[lo_i], 6), "ci_hi": round(stats[hi_i], 6),
    }


def _dist(xs, h: int):
    if not xs:
        return None
    s = sorted(xs)
    n = len(s)
    return {
        "n": n,
        "n_eff_blocks": effective_sample_size(n, h),
        "median_pct": round((math.exp(_quantile(s, 0.50)) - 1) * 100, 2),
        "mean_pct": round((math.exp(sum(xs) / n) - 1) * 100, 2),
        "p10_pct": round((math.exp(_quantile(s, 0.10)) - 1) * 100, 2),
        "p90_pct": round((math.exp(_quantile(s, 0.90)) - 1) * 100, 2),
        "p02_pct": round((math.exp(_quantile(s, 0.02)) - 1) * 100, 2),
        "p98_pct": round((math.exp(_quantile(s, 0.98)) - 1) * 100, 2),
        "p_up": round(sum(1 for x in xs if x > 0) / n, 3),
        # Phase 1 (E4/E5): honest quantile semantics.
        "quantile_method": "linear-interpolation (type-7 equivalent)",
        "tails_reliable": n >= 200,  # P2/P98 need mass in the tails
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
            d, basis, samples = _dist(cond, h), "regime-conditional", len(cond)
        else:
            d, basis, samples = _dist(base, h), "unconditional (full history)", len(base)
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
            "horizon_unit": "trading_days",  # Phase 1 (D5): explicit semantics
            "trading_days": h,
            **d,
            "basis": basis,
            "samples": samples,
            "vol_implied_1sd_pct": vol_imp,
            "direction_confidence": _direction_confidence(h, d, feats),
            "magnitude_confidence": _magnitude_confidence(d, feats),
            # Phase 1 (E1): dependence structure, stated not implied.
            "overlap_note": (
                f"{samples} forward windows of {h} trading days share most of "
                f"their daily returns with neighbours; they are dependent. "
                f"n_eff_blocks={d['n_eff_blocks']} is the non-overlapping "
                f"equivalent (order-of-magnitude, not exact)."
            ),
            # Phase 1 (F/E5): P(up) is a historical frequency on the selected
            # sample, not a calibrated forward probability.
            "p_up_interpretation": (
                "empirical historical frequency on the selected sample; "
                "NOT a calibrated forecast probability"
            ),
        })
    return out