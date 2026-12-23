"""Render the advisory document. Deterministic; the live-context block is
injected verbatim from live_context.json (which itself cites its sources)."""


def _pct(v):
    return "n/a" if v is None else f"{v:+.2f}%"


def render(symbol, data, feats, horizons, principles, live):
    L = []
    A = L.append
    A(f"# {symbol} — NECOIN Market Advisory")
    A("")
    A(f"- As-of (last trading day with data): **{feats['last_date']}** "
      f"(fetched {data['fetched_at']}, {data['stale_days']}d stale)")
    A(f"- Last close: **{feats['last_close']}** | "
      f"ann. vol 21d: {feats['vol21_ann']}, 252d: {feats['vol252_ann']} | "
      f"vol regime: **{feats['vol_regime']}**")
    A(f"- Trend (50/200d): **{feats['trend_50_200']}** | "
      f"momentum 1m: {_pct(None if feats['mom21'] is None else feats['mom21']*100)}, "
      f"3m: {_pct(None if feats['mom63'] is None else feats['mom63']*100)}, "
      f"6m: {_pct(None if feats['mom126'] is None else feats['mom126']*100)}, "
      f"12m: {_pct(None if feats['mom252'] is None else feats['mom252']*100)} | "
      f"drawdown from 52w high: {feats['drawdown_from_52w_high']*100:+.1f}%")
    A(f"- Price-history fingerprint (sha256): `{data['data_sha256'][:32]}...` "
      f"source: {data['source']}")
    A(f"- History used: {feats['n_rows']} daily rows, observation-time filtered "
      f"(no rows after {data['as_of']}).")
    A(f"- Data vintage: **{data.get('vintage_classification', 'unclassified')}** "
      f"— retrospective provider pull. The date filter proves observation-time "
      f"integrity only; it does NOT prove historical data-vintage, "
      f"corporate-action, or universe integrity (see provenance limitations).")
    for w in data.get("calendar_warnings", []):
        A(f"- Calendar warning: {w}")
    A("")
    if data["stale"]:
        A("> **STALE-DATA WARNING:** price data is older than 7 days. Treat every "
          "below-horizon statement as degraded until refreshed.")
        A("")
    A("## Horizon read")
    A("")
    A("| Horizon | Central move (median) | 80% range | 95% range | P(up) | "
      "Direction conf. | Magnitude conf. | Evidence basis (n) |")
    A("|---|---|---|---|---|---|---|---|")
    for h in horizons:
        if h.get("refused"):
            A(f"| {h['horizon']} | REFUSED: {h['refused']} | - | - | - | - | - | - |")
            continue
        A(f"| {h['horizon']} | {h['median_pct']:+.2f}% | "
          f"[{h['p10_pct']:+.2f}%, {h['p90_pct']:+.2f}%] | "
          f"[{h['p02_pct']:+.2f}%, {h['p98_pct']:+.2f}%] | {h['p_up']*100:.0f}% | "
          f"{h['direction_confidence']} | {h['magnitude_confidence']} | "
          f"{h['basis']} ({h['samples']}) |")
    A("")
    A("Read the **ranges**, not just the central move. The 80%/95% ranges come from "
      "this ticker's own forward-return history (regime-conditioned where the sample "
      "allows), so they already contain crash and melt-up scenarios. Direction "
      "confidence is deliberately capped: 24h stock direction is close to a coin "
      "flip, and an advisor claiming more is fabricating precision.")
    A("")
    if live:
        A("## What is live right now (news / event context)")
        A("")
        for b in live.get("bullets", []):
            A(f"- {b}")
        if live.get("event_risk"):
            A(f"- **Event risk:** {live['event_risk']}")
        for s in live.get("sources", []):
            A(f"- Source: {s}")
        A(f"- Live context as-of: {live.get('as_of', 'unknown')}")
        A("")
    A("## Principles this advisory is allowed to lean on")
    A("")
    for p in principles:
        A(f"- **{p['id']} {p['name']}** — {p['claim']} "
          f"(Role: {p['role_in_engine']}) Sources: {'; '.join(p['sources'])}")
    A("")
    A("## Honest limits (non-negotiable)")
    A("")
    A("- Overlapping forward windows are autocorrelated: effective sample size is "
      "smaller than the raw counts shown (n_eff_blocks is the non-overlapping "
      "equivalent). Ranges are indicative, not exact.")
    A("- Historical distributions describe the past; they do not promise it. "
      "Regime breaks (crises, policy shocks) sit outside every band shown.")
    A("- P(up) is an empirical historical frequency on the selected sample, "
      "not a calibrated forward probability.")
    A("- This is research-grade evidence synthesis, not investment advice, and it "
      "authorizes no capital. Position sizing, risk limits and execution are the "
      "human's decision (KMH golden rule 7).")
    A("- Anything the engine could not verify is refused rather than estimated.")
    return "\n".join(L) + "\n"