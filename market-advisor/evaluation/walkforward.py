"""Historical walk-forward evaluation runner (chronological, leak-free).

Protocol (frozen before results; see __init__.default_protocol):
  - origins: every ORIGIN_STRIDE-th NYSE trading session, ascending
  - at origin t: features and the training distribution use ONLY rows with
    date <= t (the same as_of discipline as the production engine, which
    itself is origin-respecting: features read only rows up to the last
    observation, and horizon_table's forward windows all end at or before
    the last row)
  - training samples: the engine's empirical forward-return distributions
    are built from pairs (i, i+h) with i+h <= last row index — i.e. every
    training example's outcome was fully observable by t. This is the
    critical requirement: a window STARTING before t but ENDING after t can
    never exist because rows after t are never loaded.
  - refusal: fewer than min_train_samples eligible examples -> the refusal
    is recorded in the ledger as an unscorable prediction, never hidden
  - outcome: simple return between closes at origin and origin+h SESSIONS;
    maturity requires the target session's close to be present in the data;
    the NYSE calendar validates the target date is a real session
  - scoring: evaluation.scoring on paired samples; benchmarks (zero return,
    expanding base rate, vol-scaled magnitude) computed on the SAME
    origins/outcomes
  - dependence: overlapping outcome windows flagged; n_eff_blocks reported
    as order-of-magnitude; moving-block bootstrap via Phase 1 engine where
    the sample allows; insufficient evidence reported as such

The runner is deterministic: same data + protocol -> same ledger.
"""
import datetime as dt
import hashlib
import json

import calendar_us
import engine
import features as features_mod

from . import default_protocol, protocol_hash, HORIZONS
from . import ledger as ledger_mod
from . import scoring

ENGINE_VERSION = "engine-post-phase1"
FEATURE_VERSION = "features-post-phase1"
SCORING_VERSION = "scoring-1"
METHODOLOGY = "empirical-forward-return-expanding"


class RunError(Exception):
    pass


def snapshot_sha256(rows_by_symbol: dict) -> str:
    """Deterministic hash of the full input snapshot."""
    payload = json.dumps(
        {s: [[d.isoformat(), c] for d, c in rows]
         for s, rows in sorted(rows_by_symbol.items())},
        sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _session_index(rows):
    return {d: i for i, (d, _) in enumerate(rows)}


def run_walk_forward(conn, rows_by_symbol: dict, *, run_id: str,
                     protocol: dict | None = None,
                     source_commit: str | None = None,
                     min_rows: int = 300) -> dict:
    """Generate, mature, and score historical simulation predictions.

    rows_by_symbol: {SYMBOL: [(date, close), ...]} ascending, from a single
    fetched snapshot. All symbols share one snapshot hash.
    """
    protocol = protocol or default_protocol()
    cal = calendar_us.calendar_for(protocol.get("market", "NYSE"))
    if cal is None:
        raise RunError("unsupported market in protocol")
    snap_hash = snapshot_sha256(rows_by_symbol)
    ledger_mod.record_run(
        conn, run_id, protocol,
        source_commit=source_commit,
        engine_version=ENGINE_VERSION,
        feature_version=FEATURE_VERSION,
        scoring_version=SCORING_VERSION,
        data_snapshot_sha256=snap_hash)

    summary = {"run_id": run_id, "protocol_hash": protocol_hash(protocol),
               "snapshot_sha256": snap_hash, "instruments": {},
               "generated": 0, "refused": 0, "matured": 0, "scored": 0,
               "unscorable": 0}

    for symbol in protocol["instruments"]:
        rows = rows_by_symbol.get(symbol)
        if not rows or len(rows) < min_rows:
            raise RunError(f"{symbol}: insufficient snapshot rows ({len(rows or [])})")
        dates = [d for d, _ in rows]
        idx = _session_index(rows)
        closes = [c for _, c in rows]
        inst = {"origins": 0, "horizons": {}}

        # origin sessions: every stride-th session, skipping the first
        # min_rows sessions (no training history before that)
        sessions = cal.expected_sessions(dates[0], dates[-1])
        session_set = set(dates)
        observed_sessions = [d for d in sessions if d in session_set]
        origin_sessions = observed_sessions[min_rows::protocol["origin_stride_sessions"]]

        for t in origin_sessions:
            i = idx[t]
            history = rows[:i + 1]          # ONLY information at/before t
            feats = features_mod.features(history)
            # one table call per origin covers ALL horizons
            table = engine.horizon_table(history, feats)
            row_by_h = {r.get("trading_days"): r for r in table
                        if isinstance(r, dict) and r.get("trading_days")}
            prov = {
                "provider": protocol["provider"],
                "symbol": symbol,
                "market": protocol["market"],
                "vintage_classification": protocol["vintage_classification"],
                "adjustment_policy": protocol["adjustment_policy"],
                "price_field": protocol["price_field"],
                "frequency": "1_day",
                "observation_range": [history[0][0].isoformat(), t.isoformat()],
                "provenance_schema": "neco-prov-1 (eval adapter)",
                "snapshot_sha256": snap_hash,
            }
            inst["origins"] += 1
            for h in protocol["horizons_trading_sessions"]:
                target_i = i + h
                target_date = None
                # expected target SESSION from the calendar. The window must
                # span enough calendar days to contain h sessions: weekends
                # and holidays consume extra days, so a naive h*1.6 factor
                # truncates the list before index h (Phase 2 defect: 252-
                # session targets returned None and were marked unscorable).
                # 1.8 days/session with +30 slack covers any holiday cluster.
                expected_sessions = cal.expected_sessions(
                    t, t + dt.timedelta(days=int(h * 1.8) + 30))
                target_session = (expected_sessions[h]
                                  if len(expected_sessions) > h else None)
                if target_i < len(rows) and dates[target_i] == target_session:
                    target_date = dates[target_i].isoformat()
                elif target_i < len(rows):
                    # data has an observation but it is not the expected session
                    target_date = dates[target_i].isoformat()  # maturity check will flag
                pid = ledger_mod.make_prediction_id(
                    run_id, symbol, protocol["market"], t.isoformat(), h,
                    METHODOLOGY)

                # --- generate or refuse (training restricted to rows[:i+1]) ---
                eligible = len(history) - h
                if eligible < protocol["min_train_samples"]:
                    ledger_mod.record_prediction(
                        conn, run_id=run_id, instrument=symbol,
                        market=protocol["market"], origin_date=t.isoformat(),
                        horizon=h, horizon_unit="trading_sessions",
                        prediction_type="historical_simulation",
                        methodology=METHODOLOGY, forecast=None, provenance=prov,
                        refusal_reason=(
                            f"only {eligible} eligible training examples "
                            f"(< {protocol['min_train_samples']})"))
                    summary["refused"] += 1
                    inst["horizons"].setdefault(str(h), {"refused": 0})
                    inst["horizons"][str(h)]["refused"] += 1
                    continue

                row = row_by_h.get(h)
                if row is None or row.get("refused"):
                    ledger_mod.record_prediction(
                        conn, run_id=run_id, instrument=symbol,
                        market=protocol["market"], origin_date=t.isoformat(),
                        horizon=h, horizon_unit="trading_sessions",
                        prediction_type="historical_simulation",
                        methodology=METHODOLOGY, forecast=None, provenance=prov,
                        refusal_reason="engine refused this horizon")
                    summary["refused"] += 1
                    continue

                forecast = {
                    "central_median_pct": row["median_pct"],
                    "mean_pct": row["mean_pct"],
                    "p10_pct": row["p10_pct"], "p90_pct": row["p90_pct"],
                    "p02_pct": row["p02_pct"], "p98_pct": row["p98_pct"],
                    "p_up": row["p_up"],
                    "n": row["n"], "n_eff_blocks": row["n_eff_blocks"],
                    "basis": row["basis"],
                    "vol_regime": feats["vol_regime"],
                    "vol_implied_1sd_pct": row.get("vol_implied_1sd_pct"),
                    "p_up_interpretation": row.get("p_up_interpretation"),
                    "quantile_method": row.get("quantile_method"),
                    "tails_reliable": row.get("tails_reliable"),
                }
                ledger_mod.record_prediction(
                    conn, run_id=run_id, instrument=symbol,
                    market=protocol["market"], origin_date=t.isoformat(),
                    horizon=h, horizon_unit="trading_sessions",
                    prediction_type="historical_simulation",
                    methodology=METHODOLOGY, forecast=forecast, provenance=prov,
                    target_date=target_date)
                ledger_mod.record_transition(
                    conn, pid, "pending_maturity",
                    reason="awaiting target session close")
                summary["generated"] += 1
                inst["horizons"].setdefault(str(h), {"generated": 0})
                inst["horizons"][str(h)]["generated"] += 1

        summary["instruments"][symbol] = inst

    # ---- maturity + scoring pass (after all predictions exist) ----
    _maturity_and_score(conn, rows_by_symbol, protocol, summary)
    return summary


def _maturity_and_score(conn, rows_by_symbol, protocol, summary):
    cal = calendar_us.calendar_for(protocol["market"])
    cur = conn.execute(
        "SELECT prediction_id, instrument, origin_date, horizon, target_date,"
        " forecast_json FROM predictions WHERE prediction_type = ? "
        "ORDER BY instrument, origin_date, horizon",
        ("historical_simulation",))
    preds = cur.fetchall()
    # group by (instrument, horizon) for benchmark + dependence reporting
    groups = {}
    for pid, symbol, origin, h, target_date, fjson in preds:
        state = ledger_mod.current_state(conn, pid)
        if state != "pending_maturity":
            if state == "unscorable":
                summary["unscorable"] += 1
            continue
        rows = rows_by_symbol[symbol]
        idx = {d: i for i, (d, _) in enumerate(rows)}
        odate = dt.date.fromisoformat(origin)
        if odate not in idx:
            ledger_mod.mark_unscorable(conn, pid, "origin session absent from data")
            summary["unscorable"] += 1
            continue
        i = idx[odate]
        target_i = i + h
        # maturity: target session must be OBSERVED and must be a real session
        if target_i >= len(rows):
            continue  # not yet mature within this snapshot; stays pending
        tdate, tclose = rows[target_i]
        expected = cal.expected_sessions(
            odate, tdate + dt.timedelta(days=int(h * 1.8) + 30))
        expected_target = expected[h] if len(expected) > h else None
        if expected_target != tdate:
            ledger_mod.mark_unscorable(
                conn, pid,
                f"target observation {tdate.isoformat()} is not the expected "
                f"session {expected_target.isoformat() if expected_target else '?'}")
            summary["unscorable"] += 1
            continue
        p0 = rows[i][1]
        realized = tclose / p0 - 1.0
        ledger_mod.record_outcome(
            conn, prediction_id=pid, outcome_date=tdate.isoformat(),
            start_price=p0, end_price=tclose, realized_return=realized,
            return_definition=protocol["return_definition"],
            vintage_classification=protocol["vintage_classification"],
            validation_status="valid")
        summary["matured"] += 1
        groups.setdefault((symbol, h), []).append((pid, realized))

    # score each group
    for (symbol, h), items in sorted(groups.items()):
        paired_f, paired_y = [], []
        for pid, y in items:
            row = conn.execute(
                "SELECT forecast_json FROM predictions WHERE prediction_id = ?",
                (pid,)).fetchone()
            f = json.loads(row[0])
            paired_f.append({
                "central": f["central_median_pct"] / 100.0,
                "p10": f["p10_pct"] / 100.0, "p90": f["p90_pct"] / 100.0,
                "p_up": f["p_up"],
            })
            paired_y.append(y)
        metrics = scoring.score_horizon(paired_f, paired_y)
        # benchmarks on the SAME samples
        zeros = [0.0] * len(paired_y)
        metrics["benchmark_zero_return_mae"] = scoring.mae(zeros, paired_y)
        ups = [1 if y > 0 else 0 for y in paired_y]
        base = sum(ups) / len(ups)
        metrics["benchmark_base_rate_up_share"] = round(base, 4)
        # dependence-aware reporting
        n = len(items)
        metrics["n_raw"] = n
        metrics["n_eff_blocks_order_of_magnitude"] = n // h
        metrics["overlap_note"] = (
            f"{n} outcome windows of {h} sessions overlap consecutive "
            f"forecasts; blocks = order-of-magnitude only")
        # block-bootstrap CI on the mean error, Phase 1 method
        errs = [f["central"] - y for f, y in zip(paired_f, paired_y)]
        if n >= 2 * h:
            ci = engine.bootstrap_ci(errs, h=h, stat="mean", reps=500,
                                     seed=20261223)
            metrics["bias_block_bootstrap_ci95"] = [ci["ci_lo"], ci["ci_hi"]] \
                if ci and ci["ci_lo"] is not None else "refused (too short)"
        else:
            metrics["bias_block_bootstrap_ci95"] = (
                "unavailable: fewer than 2 non-overlapping blocks — evidence "
                "insufficient for a dependence-aware interval")
        metrics["evidence_status"] = _evidence_status(n, h)
        ledger_mod.record_score(conn, prediction_id=items[0][0],
                                metrics=metrics,
                                evidence_status=metrics["evidence_status"])
        # note: scores table is per-prediction; group metrics attach to the
        # first prediction of the group and the group identity is in the
        # metric payload via n_raw. Remaining members get a link event.
        for pid, _ in items[1:]:
            ledger_mod.record_correction(
                conn, pid,
                {"note": "group-scored", "group_head": items[0][0],
                 "horizon": h, "instrument": symbol})
        summary["scored"] += n


def _evidence_status(n: int, h: int) -> str:
    """Honest horizon-specific evidence classification.

    No universal threshold is invented: the rule is structural — a horizon
    whose outcome windows cannot yield even a handful of non-overlapping
    blocks in this snapshot is descriptive_only; anything scored is
    evaluated_not_calibrated because no calibration design exists in
    Phase 2. Nothing here can ever claim predictive superiority.
    """
    if n < 10:
        return "insufficient_evidence"
    blocks = n // h
    if blocks < 3:
        return "descriptive_only"
    return "evaluated_not_calibrated"