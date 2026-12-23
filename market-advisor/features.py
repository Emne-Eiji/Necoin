"""Deterministic features from a price history. Stdlib only, no lookahead."""
import math


def log_returns(rows):
    closes = [c for _, c in rows]
    return [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))]


def std(xs):
    n = len(xs)
    if n < 2:
        return 0.0
    m = sum(xs) / n
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))


def features(rows):
    dates = [d for d, _ in rows]
    closes = [c for _, c in rows]
    rets = log_returns(rows)
    n = len(closes)
    vol21 = std(rets[-21:]) * math.sqrt(252) if n >= 22 else None
    vol63 = std(rets[-63:]) * math.sqrt(252) if n >= 64 else None
    vol252 = std(rets[-252:]) * math.sqrt(252) if n >= 253 else None

    def mom(k):
        return closes[-1] / closes[-1 - k] - 1 if n > k else None

    if vol21 and vol252 and vol252 > 0:
        ratio = vol21 / vol252
        regime = "high" if ratio > 1.25 else ("low" if ratio < 0.80 else "normal")
    else:
        ratio, regime = None, "unknown"

    sma50 = sum(closes[-50:]) / 50
    sma200 = sum(closes[-200:]) / 200
    px = closes[-1]
    if px > sma50 > sma200:
        trend = "uptrend"
    elif px < sma50 < sma200:
        trend = "downtrend"
    else:
        trend = "mixed"

    return {
        "last_date": dates[-1].isoformat(),
        "last_close": round(px, 2),
        "n_rows": n,
        "vol21_ann": round(vol21, 4) if vol21 else None,
        "vol63_ann": round(vol63, 4) if vol63 else None,
        "vol252_ann": round(vol252, 4) if vol252 else None,
        "vol_ratio_21_252": round(ratio, 3) if ratio else None,
        "vol_regime": regime,
        "mom5": round(mom(5), 4) if mom(5) is not None else None,
        "mom21": round(mom(21), 4) if mom(21) is not None else None,
        "mom63": round(mom(63), 4) if mom(63) is not None else None,
        "mom126": round(mom(126), 4) if mom(126) is not None else None,
        "mom252": round(mom(252), 4) if mom(252) is not None else None,
        "trend_50_200": trend,
        "drawdown_from_52w_high": round(px / max(closes[-252:]) - 1, 4),
    }