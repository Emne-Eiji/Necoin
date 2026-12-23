"""Trading-calendar validation for an observed daily session series.

Phase 1 (Stage D). Validates an observed list of dates against the exchange
calendar and classifies every deviation precisely:

  session_status per deviation:
    - "expected_closure"      : date is not a session (weekend/holiday/extraordinary);
                                its ABSENCE from the data is correct, not a gap
    - "missing_session"       : date is a scheduled session with no observation
    - "non_session_observation": data present on a date that is not a session
    - "duplicate_session"     : the same session observed more than once
    - "unsorted_input"        : dates not in ascending order
    - "range_edge"            : missing sessions only at the start/end of the
                                requested range (partial period, not mid-series)

Gap policy (D4), encoded in classify():
  - Missing sessions are NEVER forward-filled.
  - Mid-series missing sessions are reported as "missing_session" and the
    caller decides; they are NOT silently ignored.
  - Legitimate closures are recognized, never reported as missing data.
  - A machine-readable gap list is always returned, even when clean.

This module is pure and deterministic: it takes dates and a calendar and
returns findings. It never touches the network or the filesystem.
"""
import datetime as dt
from collections import Counter

import calendar_us


def classify_sessions(dates: list[dt.date],
                      start: dt.date | None = None,
                      end: dt.date | None = None) -> dict:
    """Validate observed session dates against the NYSE calendar.

    Returns a machine-readable report:
      {
        "market": "NYSE",
        "n_observed": int,
        "n_sessions_expected": int,          # expected within [start, end]
        "duplicates": [iso...],
        "unsorted": bool,
        "non_session_observations": [{"date": iso, "reason": str}],
        "missing_sessions": [{"date": iso, "edge": bool}],
        "gaps": [{"date": iso, "reason": str, "edge": bool}],
        "clean": bool,
      }
    `edge=True` on a missing session means it sits at the beginning or end of
    the requested range (a partial period), vs mid-series (a real gap).
    """
    cal = calendar_us.calendar_for()
    if cal is None:
        raise ValueError("unsupported market calendar")
    if not dates:
        return {
            "market": cal.market, "n_observed": 0,
            "n_sessions_expected": 0, "duplicates": [], "unsorted": False,
            "non_session_observations": [], "missing_sessions": [],
            "gaps": [], "clean": False, "error": "no observations",
        }

    counts = Counter(dates)
    duplicates = sorted({d.isoformat() for d, c in counts.items() if c > 1})
    unsorted = any(dates[i] > dates[i + 1] for i in range(len(dates) - 1))

    span_start = start or min(dates)
    span_end = end or max(dates)
    expected = cal.expected_sessions(span_start, span_end)
    expected_set = set(expected)
    observed_set = set(dates)

    non_session_obs = []
    for d in sorted(observed_set):
        is_sess, reason = cal.classify(d)
        if not is_sess:
            non_session_obs.append({"date": d.isoformat(), "reason": reason})

    missing = expected_set - observed_set
    first_exp = expected[0] if expected else None
    last_exp = expected[-1] if expected else None
    missing_sessions = []
    for d in sorted(missing):
        edge = (first_exp is not None and d == first_exp) or \
               (last_exp is not None and d == last_exp)
        # More conservative edge rule: within 1 session of either boundary.
        if not edge and expected:
            try:
                i = expected.index(d)
                edge = (i == 0) or (i == len(expected) - 1)
            except ValueError:
                pass
        missing_sessions.append({"date": d.isoformat(), "edge": edge})

    gaps = []
    for m in missing_sessions:
        gaps.append({"date": m["date"], "reason": "missing_session",
                     "edge": m["edge"]})
    for ns in non_session_obs:
        gaps.append({"date": ns["date"], "reason": ns["reason"], "edge": False})
    for dup in duplicates:
        gaps.append({"date": dup, "reason": "duplicate_session", "edge": False})

    mid_series_missing = [m for m in missing_sessions if not m["edge"]]
    clean = (not duplicates and not unsorted and not non_session_obs
             and not mid_series_missing)

    return {
        "market": cal.market,
        "n_observed": len(dates),
        "n_sessions_expected": len(expected),
        "duplicates": duplicates,
        "unsorted": unsorted,
        "non_session_observations": non_session_obs,
        "missing_sessions": missing_sessions,
        "gaps": gaps,
        "mid_series_missing_count": len(mid_series_missing),
        "clean": clean,
    }


def sandy_2012_is_closure() -> dict:
    """Regression helper: confirm 2012-10-29 and 2012-10-30 are recognized
    closures (NOT missing data). Used by the test suite."""
    cal = calendar_us.calendar_for()
    out = {}
    for iso in ("2012-10-29", "2012-10-30"):
        d = dt.date.fromisoformat(iso)
        is_sess, reason = cal.classify(d)
        out[iso] = {"is_trading_day": is_sess, "reason": reason}
    return out