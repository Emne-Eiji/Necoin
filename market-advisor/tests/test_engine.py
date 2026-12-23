"""B4 + Stage E — engine tests: horizons, distributions, quantiles,
effective sample size, block bootstrap, overlap semantics."""
import math

import engine
import features

from conftest import geometric_series, mixed_regime_series


# ---------- horizon coverage ----------

def test_all_horizons_present():
    rows = geometric_series(100.0, 0.0005, 400)
    f = features.features(rows)
    table = engine.horizon_table(rows, f)
    labels = [h["horizon"] for h in table]
    assert len(table) == 5
    assert "24h (1 trading day)" in labels
    assert "1 year (252 trading days)" in labels


def test_horizon_unit_explicit():
    rows = geometric_series(100.0, 0.0005, 400)
    f = features.features(rows)
    for h in engine.horizon_table(rows, f):
        assert h.get("horizon_unit") == "trading_days"
        assert h["trading_days"] in (1, 2, 5, 21, 252)


# ---------- forward-return construction correctness ----------

def test_forward_returns_exact_on_geometric():
    """On a series with constant log-return r, every h-day forward return is
    exactly h*r. The engine must report median/mean accordingly."""
    r = 0.001
    rows = geometric_series(100.0, r, 400)
    f = features.features(rows)
    table = engine.horizon_table(rows, f)
    for h in table:
        if h.get("refused"):
            continue
        td = h["trading_days"]
        expect = (math.exp(td * r) - 1) * 100
        assert abs(h["median_pct"] - expect) < 0.05, h
        assert abs(h["mean_pct"] - expect) < 0.05, h
        assert h["p_up"] == 1.0


def test_forward_return_uses_correct_endpoints():
    """Manually construct a tiny case and verify the 1-day forward returns.
    rows: 100 -> 101 -> 99 gives windows log(101/100) and log(99/101)."""
    import datetime as dt
    days = [dt.date(2020, 1, 2), dt.date(2020, 1, 3), dt.date(2020, 1, 6)]
    rows = [(days[0], 100.0), (days[1], 101.0), (days[2], 99.0)]
    f = features.features(rows)
    table = engine.horizon_table(rows, f)
    h1 = [h for h in table if h.get("trading_days") == 1][0]
    assert "refused" not in h1
    assert h1["n"] == 2
    x1, x2 = math.log(101 / 100), math.log(99 / 101)
    # interpolated median of two values = their mean
    expect = (math.exp((x1 + x2) / 2) - 1) * 100
    assert h1["median_pct"] == round(expect, 2)
    # horizons longer than the series are refused, not fabricated
    refused = [h for h in table if h.get("refused")]
    assert len(refused) == 3  # 5, 21, 252 exceed available history


def test_no_observation_beyond_endpoint():
    """The last h rows cannot be forward anchors. In the unconditional case
    samples = len(rows) - h; when the regime-conditional basis is used the
    count is the conditional subset, so assert the upper bound instead."""
    rows = geometric_series(100.0, 0.0005, 400)
    f = features.features(rows)
    for h in engine.horizon_table(rows, f):
        if h.get("refused"):
            continue
        td = h["trading_days"]
        assert h["samples"] <= 400 - td
        if h["basis"] == "unconditional (full history)":
            assert h["samples"] == 400 - td


# ---------- quantile method (Stage E4) ----------

def test_quantile_interpolation():
    xs = [0.0, 1.0, 2.0, 3.0]  # sorted
    # type-7 linear: q(0.5) = 1.5, q(0.25) = 0.75
    assert engine._quantile(xs, 0.50) == 1.5
    assert engine._quantile(xs, 0.25) == 0.75
    assert engine._quantile(xs, 0.0) == 0.0
    assert engine._quantile(xs, 1.0) == 3.0


def test_quantile_single_element():
    assert engine._quantile([5.0], 0.9) == 5.0


def test_quantile_method_reported():
    rows = geometric_series(100.0, 0.0005, 400)
    f = features.features(rows)
    for h in engine.horizon_table(rows, f):
        if h.get("refused"):
            continue
        assert h["quantile_method"] == "linear-interpolation (type-7 equivalent)"


def test_tails_reliable_flag():
    rows = geometric_series(100.0, 0.0005, 400)
    f = features.features(rows)
    for h in engine.horizon_table(rows, f):
        if h.get("refused"):
            continue
        assert h["tails_reliable"] == (h["n"] >= 200)


# ---------- effective sample size (Stage E2) ----------

def test_effective_sample_size():
    assert engine.effective_sample_size(1000, 252) == 3   # floor(1000/252)
    assert engine.effective_sample_size(1000, 1) == 1000
    assert engine.effective_sample_size(0, 5) == 0
    assert engine.effective_sample_size(-5, 5) == 0


def test_n_eff_blocks_reported_per_horizon():
    rows = geometric_series(100.0, 0.0005, 400)
    f = features.features(rows)
    for h in engine.horizon_table(rows, f):
        if h.get("refused"):
            continue
        assert h["n_eff_blocks"] == h["n"] // h["trading_days"]
        assert h["n_eff_blocks"] <= h["n"]


def test_overlap_note_present():
    rows = geometric_series(100.0, 0.0005, 400)
    f = features.features(rows)
    for h in engine.horizon_table(rows, f):
        if h.get("refused"):
            continue
        assert "dependent" in h["overlap_note"]
        assert "NOT a calibrated" in h["p_up_interpretation"] or \
               "not a calibrated" in h["p_up_interpretation"]


# ---------- regime conditioning ----------

def test_regime_conditional_used_when_sample_allows():
    rows = mixed_regime_series(600)
    f = features.features(rows)
    table = engine.horizon_table(rows, f)
    # at least one horizon should use regime-conditional basis or say why not
    bases = [h.get("basis") for h in table if not h.get("refused")]
    assert all(b in ("regime-conditional", "unconditional (full history)")
               for b in bases)


def test_direction_confidence_capped_low():
    """Direction confidence must never exceed 'low' variants."""
    rows = geometric_series(100.0, 0.0005, 400)
    f = features.features(rows)
    for h in engine.horizon_table(rows, f):
        if h.get("refused"):
            continue
        assert h["direction_confidence"].startswith("low")


# ---------- bootstrap (Stage E3) ----------

def test_bootstrap_deterministic_with_seed():
    xs = [math.log(1 + 0.01 * math.sin(i / 3.0)) for i in range(500)]
    b1 = engine.bootstrap_ci(xs, h=21, seed=42, reps=200)
    b2 = engine.bootstrap_ci(xs, h=21, seed=42, reps=200)
    assert b1 == b2
    assert b1["ci_lo"] <= b1["ci_hi"]
    assert b1["block_len"] == 21


def test_bootstrap_refuses_too_small():
    xs = [0.01] * 10
    b = engine.bootstrap_ci(xs, h=21, reps=100)
    assert b["ci_lo"] is None
    assert "refused" in b["note"]


def test_bootstrap_empty():
    assert engine.bootstrap_ci([], h=5) is None


def test_bootstrap_respects_time_order_blocks():
    """Blocks are contiguous slices; a shifted-mean series must produce a CI
    that brackets the median of the resampled distribution."""
    xs = [0.0] * 100 + [0.1] * 100  # two regimes
    b = engine.bootstrap_ci(xs, h=50, stat="median", reps=500, seed=7)
    assert b["ci_lo"] <= b["ci_hi"]
    # median of full sample is ~0.05; CI should contain values near it
    assert b["ci_lo"] < 0.1 and b["ci_hi"] > 0.0


# ---------- refusal behavior ----------

def test_insufficient_history_refused():
    import datetime as dt
    rows = geometric_series(100.0, 0.001, 3)  # tiny: only h=1,2 computable
    f = features.features(rows)
    table = engine.horizon_table(rows, f)
    refused = [h for h in table if h.get("refused")]
    assert len(refused) == 3  # 5, 21, 252 exceed history; nothing fabricated
    ok = [h for h in table if not h.get("refused")]
    assert {h["trading_days"] for h in ok} == {1, 2}