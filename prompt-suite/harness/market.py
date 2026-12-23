"""Toy synthetic market for the dry run (numpy only, deterministic given seeds).

Time model: row for day d is known at day_start(d+1). A decision at t_d = day_start(d+1) sees days <= d.
The position is filled at the next close (fill_offset 86400 s) and earns the return of day d+2.
Planted effect: R[t] = rho * mean(R[t-6..t-2]) + noise, so the 5-day momentum known at d predicts R[d+2].
Scenarios: clean | noise (rho=0 control) | declared_lookahead | stealth_lookahead | oos_fit_leak | survivor_only.
"""
import warnings
from dataclasses import dataclass

import numpy as np
from datetime import datetime, timedelta, timezone

from .common import canon, iso, parse_ts, sha256_bytes, sha256_text

DAY0 = datetime(2016, 1, 1, tzinfo=timezone.utc)


def day_start(d):
    return DAY0 + timedelta(days=int(d))


def day_ts(d):
    return iso(day_start(d))


@dataclass(frozen=True)
class Scenario:
    name: str
    rho: float = 0.25               # planted effect in the DATA (the world)
    peek: bool = False              # CODE reads future rows from raw data (centred window)
    leak_fit: bool = False          # CODE fits its centring parameter on the full sample
    survivors_only: bool = False    # CODE trades only instruments that never delisted
    declared_window_end_s: int = 0  # what the MANIFEST admits about feature-window ends


SCENARIOS = {s.name: s for s in [
    Scenario("clean"), Scenario("noise", rho=0.0),
    Scenario("declared_lookahead", peek=True, declared_window_end_s=172800),
    Scenario("stealth_lookahead", peek=True), Scenario("oos_fit_leak", leak_fit=True),
    Scenario("survivor_only", survivors_only=True)]}


def code_text(s):
    return f"momentum5_v1|peek={s.peek}|leak_fit={s.leak_fit}|survivors_only={s.survivors_only}"


def code_sha(s):
    return sha256_text(code_text(s))


# ------------------------------------------------------------------ data
@dataclass
class Market:
    R: np.ndarray
    delist: dict
    seed: int
    rho: float

    @property
    def T(self):
        return self.R.shape[0]

    @property
    def N(self):
        return self.R.shape[1]

    def ids(self):
        return [f"I{i:02d}" for i in range(self.N)]


def make_market(seed, rho, T=2400, N=10, sigma=0.01, delist=None):
    delist = {8: 1700, 9: 2100} if delist is None else delist
    rng = np.random.default_rng(seed)
    mult, t, hi = np.ones(T), 0, False
    while t < T:                                   # alternating volatility regimes of 100-250 days
        L = int(rng.integers(100, 251))
        mult[t:t + L] = 2.0 if hi else 1.0
        hi, t = not hi, t + L
    eps = rng.normal(0, 1, (T, N)) * (sigma * mult)[:, None]
    R = np.zeros((T, N))
    for t in range(T):
        R[t] = rho * R[t - 6:t - 1].mean(axis=0) + eps[t] if (rho and t >= 7) else eps[t]
    for i, last in delist.items():                 # delisting shock, then no more rows
        R[last, i] -= 0.30
        R[last + 1:, i] = np.nan
    return Market(R, delist, seed, rho)


class PitView:
    """Decision-time view: physically holds only rows with known_at <= as_of. Future rows do not exist here."""

    def __init__(self, mk, d):
        self.d, self.R = d, mk.R[:d + 1].copy()

    @property
    def alive(self):
        return ~np.isnan(self.R[-1])


def pit_query(mk, as_of_ts):
    d = int((parse_ts(as_of_ts) - DAY0).total_seconds() // 86400) - 1
    return PitView(mk, d)


def universe_hash(mk, start_day, end_day):
    """Hash of every instrument alive on any day in [start, end] (includes ones delisted later in the window)."""
    ids = [i for i, n in zip(mk.ids(), range(mk.N)) if not np.all(np.isnan(mk.R[start_day:end_day + 1, n]))]
    return sha256_bytes(canon(sorted(ids)))


def traded_mask(mk, scn):
    return np.array([(i not in mk.delist) if scn.survivors_only else True for i in range(mk.N)])


def traded_hash(mk, scn):
    return sha256_bytes(canon(sorted(i for i, u in zip(mk.ids(), traded_mask(mk, scn)) if u)))


# ------------------------------------------------------------------ signal
def _mom5(R):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return np.array([np.nanmean(R[max(0, t - 4):t + 1], axis=0) for t in range(len(R))])


class Signal:
    def __init__(self, mk, scn, fit_end_day):
        self.mk, self.scn, self.use = mk, scn, traded_mask(mk, scn)
        end = mk.T if scn.leak_fit else fit_end_day + 1     # leak_fit: parameter fitted on ALL rows
        self.mu = np.nanmean(_mom5(mk.R[:end]), axis=0)

    def params(self):
        return {"mu": [round(float(x), 12) for x in self.mu]}

    def __call__(self, view, d):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            m = np.nanmean(self.mk.R[d - 2:d + 3], axis=0) if self.scn.peek else np.nanmean(view.R[d - 4:d + 1], axis=0)
        return np.where(view.alive & self.use, np.sign(m - self.mu), 0.0)


# ------------------------------------------------------------------ backtest
def positions(mk, sig, days):
    P, ok = np.zeros((len(days), mk.N)), True
    for k, d in enumerate(days):
        view = pit_query(mk, day_ts(d + 1))
        ok &= view.d == d and view.R.shape[0] == d + 1
        P[k] = sig(view, d)
    return P, bool(ok)


def pnl(mk, P, days, cost, lag=0, cost_mult=1.0):
    ret = np.nan_to_num(mk.R[np.array(days) + 2 + lag], nan=0.0)
    gross = (P * ret).sum(axis=1) / mk.N
    prev = np.vstack([np.zeros((1, mk.N)), P[:-1]])
    turn = np.abs(P - prev).sum(axis=1) / mk.N
    net = gross - cost_mult * (cost["fee_bps"] + cost["slippage_bps"]) * 1e-4 * turn \
        - cost["financing_bps"] * 1e-4 * np.abs(P).sum(axis=1) / mk.N
    return gross, net


def metrics(gross, net, ann):
    sd = net.std(ddof=1) if len(net) > 2 else 0.0
    return {"net_return_bps_per_day": round(float(net.mean() * 1e4), 10),
            "gross_return_bps_per_day": round(float(gross.mean() * 1e4), 10),
            "net_sharpe": round(float(net.mean() / sd * np.sqrt(ann)) if sd > 0 else 0.0, 10)}


def placebo_p(mk, P, days, seed, n=400):
    rng = np.random.default_rng(seed)
    ret = np.nan_to_num(mk.R[np.array(days) + 2], nan=0.0)
    obs = ((P * ret).sum(axis=1) / mk.N).mean()
    hits = sum(((np.roll(P, int(rng.integers(20, len(days) - 20)), axis=0) * ret).sum(axis=1) / mk.N).mean() >= obs
               for _ in range(n))
    return round((1 + hits) / (1 + n), 10)


# ------------------------------------------------------------------ regimes (outcome-independent)
def vol_stat(mk, d):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return float(np.nanmean(mk.R[d - 19:d + 1], axis=1).std(ddof=1))


def regime_threshold(mk, train_end):
    return float(np.median([vol_stat(mk, d) for d in range(20, train_end + 1)]))


def regime_of(mk, d, thr):
    return "high_vol" if vol_stat(mk, d) > thr else "low_vol"


# ------------------------------------------------------------------ experiment (what S4 runs; what R3 replays)
def make_cfg(domain):
    return {"train": (20, 1199), "oos": (1300, 1999), "paper": (2000, 2290), "fit_end": 1199, "embargo_days": 10,
            "ann": 252 if domain == "traditional" else 365, "seed": 11 if domain == "traditional" else 17,
            "cost": ({"fee_bps": 0.5, "slippage_bps": 1.0, "financing_bps": 0.3} if domain == "traditional"
                     else {"fee_bps": 1.0, "slippage_bps": 1.5, "financing_bps": 0.8})}


def run_experiment(mk, scn, cfg, thr, seed=None):
    seed = cfg["seed"] if seed is None else seed
    sig, ann, cost = Signal(mk, scn, cfg["fit_end"]), cfg["ann"], cfg["cost"]
    tr, oo, pp = (list(range(a, b + 1)) for a, b in (cfg["train"], cfg["oos"], cfg["paper"]))
    (Ptr, ok1), (Poo, ok2), (Ppp, ok3) = (positions(mk, sig, d) for d in (tr, oo, pp))
    g_tr, n_tr = pnl(mk, Ptr, tr, cost)
    g_oo, n_oo = pnl(mk, Poo, oo, cost)
    res = [{"result_id": "RES-train", "split_type": "train", "split_name": "train", "n_obs": len(tr),
            "metrics": metrics(g_tr, n_tr, ann)},
           {"result_id": "RES-oos", "split_type": "oos", "split_name": "oos", "n_obs": len(oo),
            "metrics": {**metrics(g_oo, n_oo, ann), "placebo_p_value": placebo_p(mk, Poo, oo, seed)}}]
    lab = np.array([regime_of(mk, d, thr) for d in oo])
    for r in ("high_vol", "low_vol"):
        sel = lab == r
        res.append({"result_id": f"RES-{r}", "split_type": "regime", "split_name": f"regime:{r}",
                    "n_obs": int(sel.sum()), "metrics": metrics(g_oo[sel], n_oo[sel], ann)})
    g3, n3 = pnl(mk, Poo, oo, cost, cost_mult=3.0)
    gl, nl = pnl(mk, Poo, oo, cost, lag=1)
    stress = [{"scenario": "costs_x3", "metrics": metrics(g3, n3, ann), "passed": bool(n3.mean() > 0)},
              {"scenario": "execution_delay_1d", "metrics": metrics(gl, nl, ann), "passed": bool(nl.mean() > 0)}]
    g_pp, n_pp = pnl(mk, Ppp, pp, cost)
    return {"results": res, "stress_tests": stress, "paper_metrics": metrics(g_pp, n_pp, ann),
            "pit_ok": ok1 and ok2 and ok3, "sig": sig, "P_oos": Poo, "net_oos": n_oo}


def replay_fn(mk, scn_by_sha, cfg, thr):
    """Independent re-execution from the frozen manifest (R3's sandbox_run stand-in)."""
    def replay(manifest, result):
        scn = scn_by_sha[manifest["code_sha256"]]
        out = run_experiment(mk, scn, cfg, thr, seed=manifest["random_seed"])
        return {"results": {r["result_id"]: r["metrics"] for r in out["results"]}, "paper_trade": out["paper_metrics"]}
    return replay
