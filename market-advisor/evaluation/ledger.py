"""Immutable prediction ledger (SQLite, append-only).

Phase 2 design decisions:
  - SQLite (stdlib sqlite3): the repository is stdlib-only; SQLite gives
    real uniqueness constraints, transactions, and queryability without a
    server. Justified over JSON files because prediction identity, duplicate
    prevention, and lifecycle enforcement are exactly what a relational
    store is for.
  - Append-only: `predictions` rows are INSERT-only (enforced by trigger);
    outcomes, scores, and every state transition live in separate linked
    tables. A correction is a new `events` row plus a superseding record —
    never a mutation.
  - Lifecycle states: generated -> pending_maturity -> matured -> scored,
    with unscorable / invalidated as terminal auditable states. Transitions
    are validated here (permitted-transition map) and recorded as events.
  - Deterministic IDs: prediction_id = sha256(run_id|instrument|market|
    origin_date|horizon|methodology)[:32]. Same inputs -> same ID, so
    duplicate generation is detectable by the UNIQUE constraint.

Prediction types: `historical_simulation` (the only type Phase 2 creates)
and `prospective_shadow` (reserved; creating one from retrospective data
is rejected).
"""
import datetime as dt
import hashlib
import json
import math
import sqlite3

LEDGER_SCHEMA_VERSION = "neco-ledger-1"

PREDICTION_TYPES = ("historical_simulation", "prospective_shadow")

STATES = ("generated", "pending_maturity", "matured", "scored",
          "unscorable", "invalidated")

# Permitted lifecycle transitions (enforced in record_transition).
TRANSITIONS = {
    "generated": {"pending_maturity", "invalidated"},
    "pending_maturity": {"matured", "unscorable", "invalidated"},
    "matured": {"scored", "unscorable", "invalidated"},
    "scored": {"invalidated"},          # only via explicit correction events
    "unscorable": {"invalidated"},
    "invalidated": set(),
}

_EVENT_TYPES = ("created", "state_change", "outcome_available",
                "scored", "unscorable", "invalidated", "correction",
                "superseded")


class LedgerError(Exception):
    pass


def make_prediction_id(run_id: str, instrument: str, market: str,
                       origin_date: str, horizon: int, methodology: str) -> str:
    key = "|".join([run_id, instrument.upper(), market.upper(), origin_date,
                    str(horizon), methodology])
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]


def _check_finite_floats(obj, path="root"):
    """Reject NaN/inf anywhere in a nested JSON-able structure."""
    if isinstance(obj, float):
        if not math.isfinite(obj):
            raise LedgerError(f"non-finite value at {path}")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _check_finite_floats(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _check_finite_floats(v, f"{path}[{i}]")


def open_ledger(path: str) -> sqlite3.Connection:
    """Create/open a ledger DB and enforce the schema."""
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS runs (
        run_id TEXT PRIMARY KEY,
        protocol_hash TEXT NOT NULL,
        protocol_json TEXT NOT NULL,
        source_commit TEXT,
        engine_version TEXT,
        feature_version TEXT,
        scoring_version TEXT,
        data_snapshot_sha256 TEXT,
        created_utc TEXT NOT NULL,
        ledger_schema_version TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS predictions (
        prediction_id TEXT PRIMARY KEY,
        run_id TEXT NOT NULL REFERENCES runs(run_id),
        instrument TEXT NOT NULL,
        market TEXT NOT NULL,
        origin_date TEXT NOT NULL,
        horizon INTEGER NOT NULL,
        horizon_unit TEXT NOT NULL,
        prediction_type TEXT NOT NULL,
        methodology TEXT NOT NULL,
        state TEXT NOT NULL,
        refusal_reason TEXT,
        forecast_json TEXT NOT NULL,
        provenance_json TEXT NOT NULL,
        target_date TEXT,
        created_utc TEXT NOT NULL,
        UNIQUE (run_id, instrument, market, origin_date, horizon)
    );
    CREATE TABLE IF NOT EXISTS outcomes (
        outcome_id TEXT PRIMARY KEY,
        prediction_id TEXT NOT NULL UNIQUE REFERENCES predictions(prediction_id),
        outcome_date TEXT NOT NULL,
        start_price REAL NOT NULL,
        end_price REAL NOT NULL,
        realized_return REAL NOT NULL,
        return_definition TEXT NOT NULL,
        vintage_classification TEXT NOT NULL,
        validation_status TEXT NOT NULL,
        scored_utc TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS scores (
        score_id TEXT PRIMARY KEY,
        prediction_id TEXT NOT NULL UNIQUE REFERENCES predictions(prediction_id),
        metric_json TEXT NOT NULL,
        evidence_status TEXT NOT NULL,
        scored_utc TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS events (
        event_id INTEGER PRIMARY KEY AUTOINCREMENT,
        prediction_id TEXT NOT NULL REFERENCES predictions(prediction_id),
        event_type TEXT NOT NULL,
        detail_json TEXT NOT NULL,
        event_utc TEXT NOT NULL
    );
    -- immutability: predictions are INSERT-only once written
    CREATE TRIGGER IF NOT EXISTS preds_no_update
    BEFORE UPDATE ON predictions
    BEGIN
        SELECT RAISE(ABORT, 'predictions are immutable');
    END;
    CREATE TRIGGER IF NOT EXISTS preds_no_delete
    BEFORE DELETE ON predictions
    BEGIN
        SELECT RAISE(ABORT, 'predictions cannot be deleted');
    END;
    CREATE TRIGGER IF NOT EXISTS outcomes_no_update
    BEFORE UPDATE ON outcomes
    BEGIN
        SELECT RAISE(ABORT, 'outcomes are immutable');
    END;
    """)
    conn.commit()
    return conn


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _append_event(conn, prediction_id, event_type, detail):
    if event_type not in _EVENT_TYPES:
        raise LedgerError(f"unknown event type: {event_type}")
    conn.execute(
        "INSERT INTO events (prediction_id, event_type, detail_json, event_utc)"
        " VALUES (?, ?, ?, ?)",
        (prediction_id, event_type,
         json.dumps(detail, sort_keys=True), _now()))


def record_run(conn, run_id: str, protocol: dict, *, source_commit=None,
               engine_version=None, feature_version=None,
               scoring_version=None, data_snapshot_sha256=None) -> dict:
    from . import protocol_hash, validate_protocol
    validate_protocol(protocol)
    ph = protocol_hash(protocol)
    rec = {
        "run_id": run_id, "protocol_hash": ph,
        "protocol_json": json.dumps(protocol, sort_keys=True),
        "source_commit": source_commit,
        "engine_version": engine_version,
        "feature_version": feature_version,
        "scoring_version": scoring_version,
        "data_snapshot_sha256": data_snapshot_sha256,
        "created_utc": _now(),
        "ledger_schema_version": LEDGER_SCHEMA_VERSION,
    }
    try:
        conn.execute(
            "INSERT INTO runs (run_id, protocol_hash, protocol_json,"
            " source_commit, engine_version, feature_version, scoring_version,"
            " data_snapshot_sha256, created_utc, ledger_schema_version)"
            " VALUES (:run_id, :protocol_hash, :protocol_json,"
            " :source_commit, :engine_version, :feature_version,"
            " :scoring_version, :data_snapshot_sha256, :created_utc,"
            " :ledger_schema_version)", rec)
        conn.commit()
    except sqlite3.IntegrityError as e:
        raise LedgerError(f"run_id must be unique: {e}") from e
    return rec


def record_prediction(conn, *, run_id: str, instrument: str, market: str,
                      origin_date: str, horizon: int, horizon_unit: str,
                      prediction_type: str, methodology: str,
                      forecast: dict | None, provenance: dict,
                      refusal_reason: str | None = None,
                      target_date: str | None = None) -> dict:
    """Insert an immutable prediction record. Deterministic ID."""
    validate_protocol_ = (horizon_unit == "trading_sessions")
    if not validate_protocol_:
        raise LedgerError("horizon_unit must be trading_sessions")
    if prediction_type not in PREDICTION_TYPES:
        raise LedgerError(f"unknown prediction_type: {prediction_type}")
    if prediction_type == "prospective_shadow" and \
            provenance.get("vintage_classification") == \
            "historical_retrospective_adjusted":
        raise LedgerError(
            "a retrospective vintage cannot be recorded as prospective_shadow")
    if forecast is None and not refusal_reason:
        raise LedgerError("a prediction is either a forecast or a refusal")
    if forecast is not None:
        if not isinstance(forecast, dict):
            raise LedgerError("forecast must be a JSON object")
        _check_finite_floats(forecast)
        pu = forecast.get("p_up")
        if pu is not None and not (0.0 <= pu <= 1.0):
            raise LedgerError(
                f"p_up must be a frequency in [0,1]; got {pu}")
    # vintage honesty: only Phase 1 classifications; no vintage_verified
    # without evidence (Phase 1 rule)
    vc = provenance.get("vintage_classification")
    if vc not in ("historical_retrospective_adjusted",
                  "prospective_snapshot", "vintage_verified"):
        raise LedgerError(
            f"invalid vintage_classification: {vc!r} "
            "(must be a Phase 1 classification)")
    if vc == "vintage_verified" and not provenance.get("vintage_evidence"):
        raise LedgerError("vintage_verified requires evidence (Phase 1 rule)")
    pid = make_prediction_id(run_id, instrument, market, origin_date,
                             horizon, methodology)
    state = "generated" if forecast is not None else "unscorable"
    rec = {
        "prediction_id": pid, "run_id": run_id,
        "instrument": instrument.upper(), "market": market.upper(),
        "origin_date": origin_date, "horizon": int(horizon),
        "horizon_unit": horizon_unit, "prediction_type": prediction_type,
        "methodology": methodology, "state": state,
        "refusal_reason": refusal_reason,
        "forecast_json": json.dumps(forecast, sort_keys=True) if forecast
                         else json.dumps(None),
        "provenance_json": json.dumps(provenance, sort_keys=True),
        "target_date": target_date, "created_utc": _now(),
    }
    try:
        with conn:
            conn.execute(
                "INSERT INTO predictions (prediction_id, run_id, instrument,"
                " market, origin_date, horizon, horizon_unit,"
                " prediction_type, methodology, state, refusal_reason,"
                " forecast_json, provenance_json, target_date, created_utc)"
                " VALUES (:prediction_id, :run_id, :instrument, :market,"
                " :origin_date, :horizon, :horizon_unit, :prediction_type,"
                " :methodology, :state, :refusal_reason, :forecast_json,"
                " :provenance_json, :target_date, :created_utc)", rec)
            _append_event(conn, pid, "created",
                          {"state": state, "refusal": refusal_reason})
    except sqlite3.IntegrityError as e:
        raise LedgerError(f"duplicate or invalid prediction record: {e}") from e
    return rec


def record_transition(conn, prediction_id: str, to_state: str,
                       reason: str | None = None):
    """Move a prediction through the lifecycle.

    The predictions table itself is INSERT-only (immutability trigger); the
    authoritative state lives in the append-only events log. This function
    validates the transition against the permitted map and records it.
    """
    row = conn.execute(
        "SELECT state FROM predictions WHERE prediction_id = ?",
        (prediction_id,)).fetchone()
    if row is None:
        raise LedgerError(f"unknown prediction: {prediction_id}")
    cur = current_state(conn, prediction_id)
    if to_state not in TRANSITIONS.get(cur, set()):
        raise LedgerError(f"illegal transition {cur} -> {to_state}")
    with conn:
        _append_event(conn, prediction_id, "state_change",
                      {"from": cur, "to": to_state, "reason": reason})
    return {"prediction_id": prediction_id, "from": cur, "to": to_state}


def current_state(conn, prediction_id: str) -> str:
    """Authoritative state = latest state_change event, else creation state."""
    row = conn.execute(
        "SELECT detail_json FROM events WHERE prediction_id = ? "
        "AND event_type = 'state_change' ORDER BY event_id DESC LIMIT 1",
        (prediction_id,)).fetchone()
    if row:
        return json.loads(row[0])["to"]
    row = conn.execute("SELECT state FROM predictions WHERE prediction_id = ?",
                       (prediction_id,)).fetchone()
    return row[0] if row else None


def record_outcome(conn, *, prediction_id: str, outcome_date: str,
                   start_price: float, end_price: float,
                   realized_return: float, return_definition: str,
                   vintage_classification: str,
                   validation_status: str = "valid") -> dict:
    """Store a matured outcome as a separate immutable record."""
    if not math.isfinite(start_price) or not math.isfinite(end_price) or \
            not math.isfinite(realized_return):
        raise LedgerError("outcome prices/return must be finite")
    st = current_state(conn, prediction_id)
    if st not in ("pending_maturity", "matured"):
        raise LedgerError(f"outcome rejected: prediction state is {st}")
    oid = hashlib.sha256(
        f"outcome|{prediction_id}".encode()).hexdigest()[:32]
    with conn:
        conn.execute(
            "INSERT INTO outcomes (outcome_id, prediction_id, outcome_date,"
            " start_price, end_price, realized_return, return_definition,"
            " vintage_classification, validation_status, scored_utc)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (oid, prediction_id, outcome_date, start_price, end_price,
             realized_return, return_definition, vintage_classification,
             validation_status, _now()))
        _append_event(conn, prediction_id, "outcome_available",
                      {"outcome_id": oid, "date": outcome_date,
                       "validation": validation_status})
    if validation_status == "valid":
        record_transition(conn, prediction_id, "matured",
                          reason="outcome validated")
    else:
        record_transition(conn, prediction_id, "unscorable",
                          reason=f"outcome invalid: {validation_status}")
    return {"outcome_id": oid, "prediction_id": prediction_id}


def record_score(conn, *, prediction_id: str, metrics: dict,
                 evidence_status: str) -> dict:
    """Store scoring results; scores are separate from predictions."""
    _check_finite_floats(metrics)
    st = current_state(conn, prediction_id)
    if st != "matured":
        raise LedgerError(f"cannot score: prediction state is {st}")
    sid = hashlib.sha256(
        f"score|{prediction_id}".encode()).hexdigest()[:32]
    with conn:
        conn.execute(
            "INSERT INTO scores (score_id, prediction_id, metric_json,"
            " evidence_status, scored_utc) VALUES (?, ?, ?, ?, ?)",
            (sid, prediction_id, json.dumps(metrics, sort_keys=True),
             evidence_status, _now()))
        _append_event(conn, prediction_id, "scored",
                      {"score_id": sid, "evidence_status": evidence_status})
    record_transition(conn, prediction_id, "scored")
    return {"score_id": sid, "prediction_id": prediction_id}


def mark_unscorable(conn, prediction_id: str, reason: str):
    record_transition(conn, prediction_id, "unscorable", reason=reason)
    with conn:
        _append_event(conn, prediction_id, "unscorable", {"reason": reason})


def record_correction(conn, prediction_id: str, detail: dict):
    """A correction is an auditable event, never a mutation."""
    with conn:
        _append_event(conn, prediction_id, "correction", detail)


def export_ledger(conn) -> dict:
    """Deterministic export: sorted rows, canonical JSON."""
    runs = [dict(zip(
        [c[0] for c in cur.description], r))
        for cur in [conn.execute("SELECT * FROM runs")]
        for r in cur.fetchall()]
    preds = []
    for cur in [conn.execute(
            "SELECT * FROM predictions ORDER BY prediction_id")]:
        cols = [c[0] for c in cur.description]
        for r in cur.fetchall():
            preds.append(dict(zip(cols, r)))
    outcomes = []
    for cur in [conn.execute("SELECT * FROM outcomes ORDER BY outcome_id")]:
        cols = [c[0] for c in cur.description]
        for r in cur.fetchall():
            outcomes.append(dict(zip(cols, r)))
    scores = []
    for cur in [conn.execute("SELECT * FROM scores ORDER BY score_id")]:
        cols = [c[0] for c in cur.description]
        for r in cur.fetchall():
            scores.append(dict(zip(cols, r)))
    events = []
    for cur in [conn.execute("SELECT * FROM events ORDER BY event_id")]:
        cols = [c[0] for c in cur.description]
        for r in cur.fetchall():
            events.append(dict(zip(cols, r)))
    doc = {
        "ledger_schema_version": LEDGER_SCHEMA_VERSION,
        "runs": sorted(runs, key=lambda x: x["run_id"]),
        "predictions": preds,
        "outcomes": sorted(outcomes, key=lambda x: x["outcome_id"]),
        "scores": sorted(scores, key=lambda x: x["score_id"]),
        "events": events,
    }
    raw = json.dumps(doc, sort_keys=True, separators=(",", ":"))
    doc["export_sha256"] = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return doc