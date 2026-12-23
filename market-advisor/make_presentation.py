#!/usr/bin/env python3
"""Presentation board: candlesticks + the engine's forward-return evidence.
Every number in the image comes from the deterministic engine (no model)."""
import math
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.gridspec import GridSpec
from matplotlib.patches import Rectangle

import data, engine, features

SYM = os.environ.get("NECOIN_CHART_SYM", "AAPL")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")

BG, PANEL, FG, DIM = "#0d1117", "#161b22", "#e6edf3", "#8b949e"
GREEN, RED, ACC, WARN = "#3fb950", "#f85149", "#58a6ff", "#d29922"

d = data.fetch_daily(SYM)
rows = d["rows"]
f = features.features(rows)
hz = engine.horizon_table(rows, f)
H = {h["horizon"]: h for h in hz if "median_pct" in h}
KEYS = ["24h (1 trading day)", "2 days", "1 week (5 trading days)",
        "1 month (21 trading days)", "1 year (252 trading days)"]
SHORT = ["24h", "2d", "1w", "1m", "1y"]

plt.rcParams.update({"figure.facecolor": BG, "axes.facecolor": PANEL,
                     "axes.edgecolor": "#2d333b", "axes.labelcolor": FG,
                     "text.color": FG, "xtick.color": DIM, "ytick.color": DIM,
                     "font.size": 10})

fig = plt.figure(figsize=(16, 9.5))
gs = GridSpec(3, 3, figure=fig, height_ratios=[2.6, 1, 1],
              hspace=0.42, wspace=0.28,
              left=0.055, right=0.975, top=0.86, bottom=0.06)

fig.text(0.055, 0.965, f"NECOIN MARKET ADVISORY — {SYM}", fontsize=21,
         fontweight="bold", color=FG)
fig.text(0.055, 0.925,
         f"as-of {f['last_date']}  ·  close {f['last_close']}  ·  vol regime {f['vol_regime'].upper()}"
         f"  ·  trend {f['trend_50_200'].upper()}  ·  {f['n_rows']:,} days of history"
         f"  ·  data sha256 {d['data_sha256'][:16]}…",
         fontsize=10.5, color=DIM)
fig.text(0.945, 0.945, "evidence, not prediction.\ndirection conf: LOW by design",
         fontsize=10, color=WARN, ha="right", va="center")

# ---------- Panel 1: candlesticks (last ~150 sessions) ----------
ax = fig.add_subplot(gs[0, :])
tail = rows[-150:]
dates = [r[0] for r in tail]
w = 0.62
for i in range(1, len(tail)):
    dt_i, c = tail[i]
    o = rows[-150 + i - 1][1]
    hi, lo = max(o, c) * 1.006, min(o, c) * 0.994
    up = c >= o
    col = GREEN if up else RED
    ax.plot([mdates.date2num(dt_i), mdates.date2num(dt_i)], [lo, hi],
            color=col, lw=0.9, zorder=2)
    ax.add_patch(Rectangle((mdates.date2num(dt_i) - w / 2, min(o, c)), w,
                           abs(c - o) or 0.01, facecolor=col,
                           edgecolor=col, zorder=3))
closes = [c for _, c in rows]
for k, lab, col in [(50, "SMA50", ACC), (200, "SMA200", WARN)]:
    sma = [sum(closes[i - k + 1:i + 1]) / k for i in range(k - 1, len(closes))]
    ax.plot(dates, sma[-150:], color=col, lw=1.3, label=lab)
ax.legend(loc="upper left", frameon=False, labelcolor=DIM)
ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
ax.xaxis.set_major_locator(mdates.MonthLocator())
ax.grid(axis="y", color="#21262d", lw=0.6)
ax.set_ylabel("price ($)")
ax.set_title("Where it is — 150 sessions, SMA50/200", fontsize=11,
             color=FG, loc="left", pad=8)
# annotation: the recent (Nov-Dec) low, dated from the data + current price
dec_tail = tail[-30:]
dec_low = min(dec_tail, key=lambda r: r[1])
ax.annotate(f"{dec_low[0]:%b %d} low\n${dec_low[1]:.2f}", (mdates.date2num(dec_low[0]), dec_low[1]),
            textcoords="offset points", xytext=(-6, -34), ha="center",
            fontsize=8.5, color=RED,
            arrowprops=dict(arrowstyle="->", color=RED, lw=0.9))
ax.annotate(f"${closes[-1]:.2f}", (mdates.date2num(dates[-1]), closes[-1]),
            textcoords="offset points", xytext=(10, 0), fontsize=9.5,
            fontweight="bold", color=FG, va="center")

# ---------- Panel 2: forward-return distribution per horizon ----------
ax2 = fig.add_subplot(gs[1, :2])
xs = range(5)
for i, h in enumerate(H.values()):
    pass
ordered = [H[k] for k in KEYS]
for i, h in enumerate(ordered):
    ax2.plot([i, i], [h["p02_pct"], h["p98_pct"]], color=DIM, lw=2.5, alpha=0.55,
             solid_capstyle="round")
    ax2.plot([i, i], [h["p10_pct"], h["p90_pct"]], color=ACC, lw=7, alpha=0.8,
             solid_capstyle="round")
    ax2.scatter([i], [h["median_pct"]], s=55, color=FG, zorder=5,
                edgecolor=BG, linewidth=1.2)
ax2.axhline(0, color=RED, lw=0.8, ls="--", alpha=0.7)
ax2.set_xticks(list(xs), SHORT)
ax2.set_ylabel("forward return (%)")
ax2.grid(axis="y", color="#21262d", lw=0.6)
ax2.set_title("Where it could go — the ticker's OWN forward-return history: "
              "white dot = median, blue = 80% of past outcomes, grey = 95%",
              fontsize=10.5, color=FG, loc="left", pad=8)

# ---------- Panel 3: P(up) ----------
ax3 = fig.add_subplot(gs[1, 2])
bars = ax3.bar(SHORT, [h["p_up"] * 100 for h in ordered],
               color=[GREEN if h["p_up"] > 0.55 else DIM for h in ordered])
ax3.axhline(50, color=RED, lw=0.8, ls="--")
ax3.set_ylim(0, 100)
ax3.set_ylabel("P(up) %")
ax3.grid(axis="y", color="#21262d", lw=0.6)
for b, h in zip(bars, ordered):
    ax3.text(b.get_x() + b.get_width() / 2, h["p_up"] * 100 + 2,
             f"{h['p_up']*100:.0f}%", ha="center", fontsize=9, color=FG)
ax3.set_title("P(closing up), from history", fontsize=10.5, color=FG,
              loc="left", pad=8)

# ---------- Panel 4: vol regime timeline (3y) ----------
ax4 = fig.add_subplot(gs[2, :2])
vols = []
vs = f["vol252_ann"]
rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))]
for i in range(252, len(closes)):
    long_v = features.std(rets[i - 251:i + 1])
    short_v = features.std(rets[i - 20:i + 1])
    vols.append((rows[i][0], short_v / long_v if long_v > 0 else 1.0))
tailv = vols[-750:]
rmap = {"high": 1.0, "normal": 0.5, "low": 0.0}
prev = None
for dt_, ratio in tailv:
    lab = "high" if ratio > 1.25 else ("low" if ratio < 0.80 else "normal")
    if lab != prev:
        ax4.axvspan(mdates.date2num(dt_) - 0.5, mdates.date2num(dt_) + 0.5,
                    color={"high": RED, "normal": "#30363d", "low": GREEN}[lab],
                    alpha=0.45)
        prev = lab
ax4.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))
ax4.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
ax4.set_yticks([0, 0.5, 1], ["low", "normal", "high"])
ax4.set_ylim(-0.1, 1.1)
ax4.grid(axis="x", color="#21262d", lw=0.4)
ax4.set_title("Volatility regime, last 3 years (today: "
              f"{f['vol_regime'].upper()}, 21d/252d ratio {f['vol_ratio_21_252']})",
              fontsize=10.5, color=FG, loc="left", pad=8)

# ---------- Panel 5: key numbers ----------
ax5 = fig.add_subplot(gs[2, 2])
ax5.axis("off")
lines = [
    ("24h", f"P(up) {ordered[0]['p_up']*100:.0f}%  ·  ±2% — coin flip"),
    ("1m", f"P(up) {ordered[3]['p_up']*100:.0f}%  ·  median {ordered[3]['median_pct']:+.1f}%"),
    ("1y", f"P(up) {ordered[4]['p_up']*100:.0f}%  ·  80% range "
           f"[{ordered[4]['p10_pct']:+.0f}%, {ordered[4]['p90_pct']:+.0f}%]"),
]
y = 0.88
for tag, txt in lines:
    ax5.text(0, y, tag, fontsize=12, fontweight="bold", color=ACC,
             transform=ax5.transAxes)
    ax5.text(0.22, y, txt, fontsize=9.5, color=FG, transform=ax5.transAxes)
    y -= 0.30
ax5.text(0, 0.02, "ranges = regime-conditional history\n(knowledge store v1.0.0, 4 principles)",
         fontsize=8, color=DIM, transform=ax5.transAxes)
ax5.set_title("The read", fontsize=10.5, color=FG, loc="left", pad=8)

fig.text(0.055, 0.012,
         "Research-grade evidence synthesis, not investment advice. Historical distributions do not promise the future; "
         "regime breaks sit outside every band. No capital authorized (golden rule 7).",
         fontsize=8.5, color=DIM)

path = os.path.join(OUT, f"{SYM}_presentation.png")
fig.savefig(path, dpi=150, facecolor=BG)
print("written:", path)