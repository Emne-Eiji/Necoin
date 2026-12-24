"""Phase 3: persistent, REPLAYABLE immutable snapshot store (stdlib only).

Corrective revisions R1+R2 (2026-12-24).

Schema history (all versions coexist; an older snapshot is never silently
reinterpreted or upgraded):

  neco-snapshot-1  summary-only legacy: provenance + hashes, NO rows.
                   Not replayable, not research-context complete.
  neco-snapshot-2  replayable price rows, but corporate-action evidence is
                   a SUMMARY only (status/counts/absent categories): price
                   data replayable, full research context NOT preserved.
  neco-snapshot-3  replayable price rows AND the complete normalized
                   corporate-action report (every extracted event with its
                   original provider record, original timestamp, normalized
                   session date, resolution status; malformed entries with
                   reasons; unreviewed/unknown categories with their raw
                   records). Full research-context replayable.

Five DISTINCT properties, reported separately and never conflated:
  structural_valid            files exist, parse, and match the schema shape
  content_intact              stored bytes/rows/evidence reproduce the
                              recorded hashes
  replayable                  price rows can be reloaded offline
  research_context_complete   complete CA evidence persisted and intact
  admissible                  vintage/quality/CA conditions allow analysis

Hash coverage (precise):
  rows_payload_sha256    SHA-256 over the canonical JSON of the stored rows
  content_sha256         SHA-256 over canonical(provenance) + "|" +
                         canonical(rows)  (v2 and v3)
  research_context_sha256 SHA-256 over canonical JSON of
                         {corporate_action_evidence, instrument_identity,
                          calendar_identity}  (v3 only)
  stored_payload_sha256  SHA-256 over the payload.json bytes, recorded in
                         the manifest
  manifest_sha256        SHA-256 over the manifest with the self-hash field
                         removed

These detect corruption and alteration of stored content. They do NOT
protect against an attacker with write access who rewrites and recomputes
every hash; the local-disk threat-model limitation stands.

Honesty constraints (do not relax):
  - Storing a retrospective pull does NOT make it point-in-time.
  - `close` is the provider's split-adjusted, dividend-EXCLUSIVE series.
  - Secrets are scanned over the serialized payload BEFORE any write.
"""
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import tempfile

import calendar_us
import corporate_actions
import provenance

# --- schema versions (coexisting; never silently upgraded) ---
SNAPSHOT_SCHEMA = "neco-snapshot-3"          # current writes
SNAPSHOT_SCHEMA_V2 = "neco-snapshot-2"       # replayable rows, CA summary
SNAPSHOT_SCHEMA_LEGACY = "neco-snapshot-1"   # summary-only
KNOWN_SCHEMAS = (SNAPSHOT_SCHEMA, SNAPSHOT_SCHEMA_V2, SNAPSHOT_SCHEMA_LEGACY)
SNAPSHOT_STORE_SCHEMA = "neco-snapshot-store-3"
SNAPSHOT_STORE_SCHEMA_V2 = "neco-snapshot-store-2"
SNAPSHOT_STORE_SCHEMA_LEGACY = "neco-snapshot-store-1"

# EXACT snapshot/manifest pairing (R3): no cross-version combinations.
REQUIRED_PAIRING = {
    SNAPSHOT_SCHEMA_LEGACY: SNAPSHOT_STORE_SCHEMA_LEGACY,
    SNAPSHOT_SCHEMA_V2: SNAPSHOT_STORE_SCHEMA_V2,
    SNAPSHOT_SCHEMA: SNAPSHOT_STORE_SCHEMA,
}

# Key-context patterns only: a suspicious field NAME followed by a JSON
# value. Scanning for bare words would false-positive on legitimate prose.
_SECRET_KEY_PATTERNS = [
    re.compile(r"\"[^\"]*(?:api[_-]?key|secret|passw(?:or)?d|credential"
               r"|private[_-]?key|access[_-]?token|refresh[_-]?token|bearer"
               r"|auth[_-]?token|client[_-]?secret)[^\"]*\"\s*:", re.I),
]
# Value-shaped matches: the actual leak is a credential-looking token.
_SECRET_VALUE_PATTERNS = [
    re.compile(r"sk[-_][A-Za-z0-9_\-]{16,}"),
    re.compile(r"pk[-_][live|test][-_][A-Za-z0-9]{16,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"eyJ[A-Za-z0-9_\-]{20,}\.eyJ[A-Za-z0-9_\-]{10,}"),
]

CALENDAR_VERSION = getattr(calendar_us, "CALENDAR_VERSION", "neco-cal-1")

_REQUIRED_PAYLOAD_FIELDS_V3 = [
    "snapshot_schema", "recorded_at_utc", "provider", "symbol",
    "vintage_classification", "provenance", "rows", "n_rows",
    "rows_payload_sha256", "content_sha256",
    "corporate_action_evidence", "research_context_sha256",
    "instrument_identity", "calendar_identity", "return_basis",
    "quality_report",
]
_REQUIRED_MANIFEST_FIELDS_V3 = [
    "manifest_schema", "snapshot_id", "snapshot_schema", "symbol",
    "vintage_classification", "content_sha256", "rows_payload_sha256",
    "research_context_sha256", "stored_payload_sha256", "n_rows",
    "manifest_sha256",
]


class SnapshotError(Exception):
    pass


class SnapshotConflict(SnapshotError):
    """An existing snapshot identity has different or incomplete content."""


class SnapshotIncomplete(SnapshotError):
    """An existing snapshot directory is present but not valid/complete."""


# ---------------------------------------------------------------- rows

def canonical_rows(rows) -> list[list]:
    """Deterministic canonical form of the pipeline's rows.

    Each row is [ISO date, float value]. Dates are ISO strings, values
    repr-exact floats; nothing is rounded or reformatted.
    """
    out = []
    for d, v in rows:
        if hasattr(d, "isoformat"):
            d = d.isoformat()
        d = str(d)
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise SnapshotError(f"non-numeric row value: {v!r}")
        if v != v or v in (float("inf"), float("-inf")):
            raise SnapshotError(f"non-finite row value: {v!r}")
        out.append([d, v])
    return out


def is_complete_events_report(rep) -> bool:
    """Structural completeness test for a normalized CA events report.

    A dict alone is not enough: the report must carry every required field
    with the right type, and its status must be one the extractor actually
    produces. Used both at capture time (refuse a synthetic default) and by
    the verifier (a matching hash of an incomplete object is NOT proof of
    complete research context).
    """
    if not isinstance(rep, dict):
        return False
    required = {
        "events_field_present": bool,
        "events_field_empty": bool,
        "categories_requested": list,
        "categories_absent": list,
        "events": list,
        "malformed": list,
        "status": str,
    }
    for k, typ in required.items():
        v = rep.get(k)
        if not isinstance(v, typ) or isinstance(v, bool) and typ is not bool:
            return False
    if rep["status"] not in ("absent", "empty", "extracted",
                             "malformed", "partial_malformed"):
        return False
    if "exchange_timezone" not in rep:
        return False
    # every extracted event must have the documented record shape
    for ev in rep["events"]:
        if not isinstance(ev, dict):
            return False
        if not isinstance(ev.get("category"), str):
            return False
        if not isinstance(ev.get("timestamp_key"), str):
            return False
        if "original_record" not in ev or not isinstance(
                ev["original_record"], dict):
            return False
        if not isinstance(ev.get("resolved"), bool):
            return False
    # unknown categories must be preserved with raw records
    unexpected = rep.get("unexpected_categories")
    if unexpected is not None:
        if not isinstance(unexpected, dict):
            return False
        for cat, entry in unexpected.items():
            if not isinstance(cat, str) or not isinstance(entry, dict):
                return False
            if entry.get("classification") != "unreviewed_unknown":
                return False
            if "original_records" not in entry:
                return False
    return True


def rows_from_canonical(canonical: list) -> list[tuple]:
    """Reconstruct (dt.date, float) rows from the canonical form."""
    return [(dt.date.fromisoformat(d), float(v)) for d, v in canonical]


def rows_payload_sha256(rows) -> str:
    """Hash of the canonical rows alone."""
    text = json.dumps(canonical_rows(rows), separators=(",", ":"),
                      sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- helpers

def _canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _atomic_write(path: str, text: str) -> None:
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp_", suffix=".part")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def secrets_scan(serialized: str) -> list[str]:
    """Credential-like key or value patterns present in the payload."""
    hits = []
    for pat in _SECRET_KEY_PATTERNS:
        if pat.search(serialized):
            hits.append(f"key_pattern:{pat.pattern}")
    for pat in _SECRET_VALUE_PATTERNS:
        if pat.search(serialized):
            hits.append(f"value_pattern:{pat.pattern}")
    return hits


def instrument_identity(meta: dict | None = None, *,
                        observed_at: str | None = None,
                        fetched_identity: dict | None = None) -> dict:
    """Instrument/exchange identity from PROVIDER METADATA ONLY.

    The exchange is NEVER inferred from the symbol: AAPL and MSFT are
    Nasdaq-listed (NMS / NasdaqGS). Listing exchange, trading-calendar
    implementation, and calendar version are separate fields. Absent
    metadata yields explicit unknowns with explanations.
    """
    meta = fetched_identity if isinstance(fetched_identity, dict) else {}
    ident = {
        "symbol": (meta.get("symbol") if isinstance(meta, dict) else None),
        "provider_exchange_code": meta.get("provider_exchange_code"),
        "provider_exchange_name": meta.get("provider_exchange_name"),
        "exchange_timezone": meta.get("exchange_timezone"),
        "currency": meta.get("currency"),
        "instrument_type": meta.get("instrument_type"),
        "stable_identifier": None,
        "stable_identifier_note": (
            "the Yahoo chart endpoint supplies no stable instrument "
            "identifier in the fields consumed; a symbol is a mutable "
            "label, not a permanent identity"),
        "identity_observed_at_utc": observed_at,
        "identity_source": "yahoo_chart_meta" if meta else "unavailable",
        "identity_complete": bool(meta.get("provider_exchange_code")
                                  and meta.get("exchange_timezone")),
        "identity_notes": list(meta.get("identity_notes", [])) if meta else [],
        "trading_calendar_implementation": "calendar_us.NYSECalendar",
        "calendar_version": CALENDAR_VERSION,
        "calendar_note": (
            "the project's calendar implementation models US equity sessions; "
            "it is not an assertion about the instrument's listing exchange"),
        "membership_source": "necoin_fixed_symbol_list",
        "membership_note": (
            "universe is a fixed hand-curated symbol list, not a market-wide "
            "or index-based universe; survivorship is UNRESOLVED"),
        "status_scope": "observed_at_capture_only",
    }
    if not meta:
        ident["identity_notes"].append(
            "no provider metadata supplied; exchange, currency and "
            "instrument type are UNKNOWN rather than inferred")
    return ident


# ---------------------------------------------------------------- hashing

def content_hash(envelope: dict) -> str:
    """SHA-256 over canonical(provenance) + '|' + canonical(rows).

    Covers the price rows and provenance only. Corporate-action evidence is
    covered separately by research_context_sha256 (v3).
    """
    prov_payload = _canonical(envelope.get("provenance") or {})
    row_payload = json.dumps(envelope.get("rows") or [],
                             separators=(",", ":"), sort_keys=True)
    return _sha256(prov_payload + "|" + row_payload)


def research_context_hash(envelope: dict) -> str:
    """SHA-256 over the complete research-context evidence (v3).

    Covers: the full normalized corporate-action report (every event with
    original record/timestamp/normalized date/resolution status, malformed
    entries with reasons, unreviewed categories with raw records), the
    instrument identity (including exchange timezone), and the calendar
    identity.
    """
    payload = {
        "corporate_action_evidence":
            envelope.get("corporate_action_evidence"),
        "instrument_identity": envelope.get("instrument_identity"),
        "calendar_identity": envelope.get("calendar_identity"),
    }
    return _sha256(_canonical(payload))


# ---------------------------------------------------------------- capture

def build_envelope(fetched: dict, *, store_dir: str | None = None) -> dict:
    """Build the neco-snapshot-3 envelope with complete CA evidence."""
    if "provenance" not in fetched or "rows" not in fetched:
        raise SnapshotError("input is not a fetch_daily result "
                            "(missing provenance/rows)")
    prov = fetched["provenance"]
    rows = fetched["rows"]
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")

    hits = secrets_scan(_canonical(prov))
    if hits:
        raise SnapshotError(
            f"refusing capture: provenance contains credential-like "
            f"content: {hits}")

    canonical = canonical_rows(rows)
    ca = fetched.get("corporate_actions") or {}
    ident = instrument_identity(
        None, observed_at=now,
        fetched_identity=fetched.get("exchange_identity"))
    # R3 policy: the evidence MUST be the actual ingestion-produced report.
    # A synthetic default would manufacture apparently-complete evidence
    # from a capture that never saw an events payload, so a missing or
    # structurally invalid report REFUSES the v3 capture instead.
    ca_evidence = ca.get("events_report")
    if not is_complete_events_report(ca_evidence):
        raise SnapshotError(
            "refusing v3 capture: no ingestion-produced corporate-action "
            "events_report was supplied (or its structure is invalid). A "
            "snapshot must preserve the ACTUAL evidence; it will not be "
            "faked with a synthetic default. Research context would be "
            "incomplete.")

    envelope = {
        "snapshot_schema": SNAPSHOT_SCHEMA,
        "replayable": True,
        "research_context_complete": True,
        "recorded_at_utc": now,
        "provider": prov.get("provider"),
        "symbol": prov.get("symbol"),
        "vintage_classification":
            prov.get("vintage_classification",
                     provenance.VINTAGE_RETROSPECTIVE),
        "adjustment_policy": prov.get("adjustment_policy"),
        "price_field": prov.get("price_field"),
        "return_basis": ca.get("return_basis",
                               corporate_actions.RETURN_BASIS),
        "return_basis_note": ca.get("return_basis_note",
                                    corporate_actions.RETURN_BASIS_NOTE),
        "fields_consumed": ca.get(
            "fields_consumed",
            sorted(corporate_actions.PRICE_FIELDS_CONSUMED)),
        "fields_deliberately_not_consumed":
            ca.get("fields_deliberately_not_consumed", []),
        "provenance": prov,
        "provider_request": {
            "source_url": prov.get("source_url"),
            "note": "no credentials are part of the request",
        },
        "as_of_cutoff": fetched.get("as_of"),
        "calendar_identity": {"implementation":
                              "calendar_us.NYSECalendar",
                              "version": CALENDAR_VERSION},
        "instrument_identity": ident,
        "quality_report": {
            "calendar_report": fetched.get("calendar_report"),
            "calendar_warnings": fetched.get("calendar_warnings", []),
            "stale": fetched.get("stale"),
            "stale_days": fetched.get("stale_days"),
            "corporate_actions_admissibility":
                (ca.get("admissibility") or {}).get("admissible"),
        },
        # COMPLETE normalized corporate-action evidence (v3): every event,
        # malformed entries, unreviewed categories with raw records
        "corporate_action_evidence": ca_evidence,
        "n_rows": len(canonical),
        "first_date": canonical[0][0] if canonical else None,
        "last_date": canonical[-1][0] if canonical else None,
        "rows": canonical,
        "rows_payload_sha256": rows_payload_sha256(canonical),
        "provider_payload_sha256": prov.get("payload_sha256"),
        "provider_payload_note": (
            "provider_payload_sha256 identifies the raw HTTP payload the "
            "provider returned; it does NOT substitute for the stored "
            "canonical rows above, which are what make this snapshot "
            "replayable"),
    }

    vintage = envelope["vintage_classification"]
    if vintage == provenance.VINTAGE_RETROSPECTIVE:
        envelope["vintage_note"] = (
            "stored prospectively but the DATA are retrospective: storing "
            "cannot make a current provider pull point-in-time for its "
            "historical dates")

    envelope["content_sha256"] = content_hash(envelope)
    envelope["research_context_sha256"] = research_context_hash(envelope)
    return envelope


def capture_and_store(fetched: dict, store_dir: str, *,
                      as_of: str | None = None) -> dict:
    """Persist one fetch_daily result as an immutable replayable snapshot.

    Transactional: build -> write into a temp sibling -> verify the complete
    temp snapshot -> atomic rename to the final identity.
    """
    envelope = build_envelope(fetched, store_dir=store_dir)
    if as_of:
        envelope["as_of_cutoff"] = as_of

    payload_text = json.dumps(envelope, indent=2, sort_keys=True)
    hits = secrets_scan(payload_text)
    if hits:
        raise SnapshotError(
            f"refusing capture: serialized snapshot payload contains "
            f"credential-like content: {hits}")
    stored_hash = _sha256(payload_text)

    fetched_at = (envelope["provenance"].get("fetched_at_utc") or "unknown")
    safe_ts = fetched_at.replace(":", "").replace("+", "p")
    snap_id = (f"{envelope['symbol']}_{safe_ts}_"
               f"{envelope['content_sha256'][:12]}")
    final_dir = os.path.join(store_dir, snap_id)
    os.makedirs(store_dir, exist_ok=True)

    if os.path.isdir(final_dir):
        rep = verify_snapshot(final_dir)
        if rep["ok"] and rep.get("replayable"):
            with open(os.path.join(final_dir, "payload.json"), "r",
                      encoding="utf-8") as f:
                if _sha256(f.read()) == stored_hash:
                    return {"status": "duplicate", "snapshot_dir": final_dir,
                            "content_sha256": envelope["content_sha256"],
                            "stored_payload_sha256": stored_hash,
                            "replayable": True,
                            "research_context_complete":
                                rep.get("research_context_complete"),
                            "manifest_sha256": rep.get("manifest_sha256")}
            raise SnapshotConflict(
                f"snapshot {snap_id} exists with different content; "
                f"immutability prevents overwriting")
        if rep["ok"]:
            raise SnapshotConflict(
                f"snapshot {snap_id} exists but is {rep.get('snapshot_schema')}"
                f" (not replayable); it is never overwritten and the new "
                f"replayable capture was NOT written over it")
        raise SnapshotIncomplete(
            f"snapshot {snap_id} exists but is incomplete/invalid "
            f"({'; '.join(rep['reasons'])}); refusing to accept it as a "
            f"duplicate")

    # --- transaction: temp sibling -> verify -> atomic rename ---
    tmp_dir = os.path.join(store_dir, f".{snap_id}.partial-{os.getpid()}")
    try:
        os.makedirs(tmp_dir, exist_ok=False)
        payload_path = os.path.join(tmp_dir, "payload.json")
        manifest_path = os.path.join(tmp_dir, "manifest.json")
        _atomic_write(payload_path, payload_text)

        manifest = {
            "manifest_schema": SNAPSHOT_STORE_SCHEMA,
            "snapshot_id": snap_id,
            "snapshot_schema": SNAPSHOT_SCHEMA,
            "replayable": True,
            "research_context_complete": True,
            "captured_at_utc": envelope["recorded_at_utc"],
            "provider": envelope["provider"],
            "symbol": envelope["symbol"],
            "vintage_classification": envelope["vintage_classification"],
            "return_basis": envelope["return_basis"],
            "content_sha256": envelope["content_sha256"],
            "rows_payload_sha256": envelope["rows_payload_sha256"],
            "research_context_sha256": envelope["research_context_sha256"],
            "stored_payload_sha256": stored_hash,
            "n_rows": envelope["n_rows"],
            "first_date": envelope["first_date"],
            "last_date": envelope["last_date"],
            "calendar_identity": envelope["calendar_identity"],
            "instrument_identity": envelope["instrument_identity"],
            "secrets_scan": {"status": "clean",
                             "patterns_checked":
                                 [p.pattern for p in _SECRET_KEY_PATTERNS]
                                 + [p.pattern
                                    for p in _SECRET_VALUE_PATTERNS]},
            "git_policy": "never committed: store lives under out/ "
                          "(git-ignored)",
        }
        manifest_text = json.dumps(manifest, indent=2, sort_keys=True)
        manifest["manifest_sha256"] = _sha256(manifest_text)
        manifest_text = json.dumps(manifest, indent=2, sort_keys=True)
        _atomic_write(manifest_path, manifest_text)

        rep = verify_snapshot(tmp_dir)
        if not rep["ok"]:
            raise SnapshotError(
                f"temp snapshot failed verification, discarding: "
                f"{'; '.join(rep['reasons'])}")

        os.rename(tmp_dir, final_dir)
    except BaseException:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise

    return {"status": "stored", "snapshot_dir": final_dir,
            "content_sha256": envelope["content_sha256"],
            "research_context_sha256":
                envelope["research_context_sha256"],
            "stored_payload_sha256": stored_hash,
            "manifest_sha256": manifest["manifest_sha256"],
            "replayable": True,
            "research_context_complete": True,
            "identity": envelope["instrument_identity"]}


# ---------------------------------------------------------------- load

def load_envelope(store_dir: str) -> dict:
    p = os.path.join(store_dir, "payload.json")
    if not os.path.exists(p):
        raise SnapshotError(f"no payload.json in {store_dir}")
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def load_rows(store_dir: str) -> list[tuple]:
    """Reconstruct the pipeline's rows from a stored snapshot. No network.

    Works for neco-snapshot-2 and neco-snapshot-3 (both persist rows).
    Raises SnapshotError for summary-only v1 or a structurally broken rows
    collection; callers that must not raise should check is_replayable()
    first.
    """
    env = load_envelope(store_dir)
    schema = env.get("snapshot_schema")
    if schema not in (SNAPSHOT_SCHEMA, SNAPSHOT_SCHEMA_V2):
        raise SnapshotError(
            f"snapshot is {schema} and stores no rows; it is not replayable "
            f"(summary-only)")
    rows = env.get("rows")
    if not isinstance(rows, list):
        raise SnapshotError("rows collection is not a list; cannot load")
    try:
        return rows_from_canonical(rows)
    except (ValueError, TypeError) as e:
        raise SnapshotError(f"stored rows are malformed: {e}")


def load_corporate_action_evidence(store_dir: str) -> dict | None:
    """The complete normalized CA report of a v3 snapshot. None if v1/v2
    (which never persisted it) or absent."""
    env = load_envelope(store_dir)
    return env.get("corporate_action_evidence")


def is_replayable(store_dir: str) -> bool:
    """Price-data replayability: rows persisted and safely loadable."""
    try:
        env = load_envelope(store_dir)
    except (SnapshotError, json.JSONDecodeError, OSError):
        return False
    if env.get("snapshot_schema") not in (SNAPSHOT_SCHEMA,
                                          SNAPSHOT_SCHEMA_V2):
        return False
    rows = env.get("rows")
    if not isinstance(rows, list):
        return False
    try:
        rows_from_canonical(rows)
        return True
    except (SnapshotError, ValueError, TypeError):
        return False


def is_research_context_complete(store_dir: str) -> bool:
    """Full research-context replayability (v3).

    R3: requires BOTH (1) structurally complete evidence per
    is_complete_events_report() and (2) a matching research_context_sha256.
    A matching hash over an incomplete object is NOT proof of complete
    research context. Older versions never persisted the evidence, so they
    honestly report False.
    """
    try:
        env = load_envelope(store_dir)
    except (SnapshotError, json.JSONDecodeError, OSError):
        return False
    if env.get("snapshot_schema") != SNAPSHOT_SCHEMA:
        return False
    ev = env.get("corporate_action_evidence")
    if not is_complete_events_report(ev):
        return False
    try:
        return research_context_hash(env) == env.get(
            "research_context_sha256")
    except (TypeError, ValueError):
        return False


def manifest_of(store_dir: str) -> dict | None:
    p = os.path.join(store_dir, "manifest.json")
    if not os.path.exists(p):
        return None
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- verify

def _validate_rows_structure(env: dict) -> list[str]:
    """Structural validation of the rows collection. Returns problems."""
    problems = []
    rows = env.get("rows")
    if not isinstance(rows, list):
        return [f"rows is {type(rows).__name__}, expected a list"]
    prev = None
    for i, r in enumerate(rows):
        if not isinstance(r, (list, tuple)) or len(r) != 2:
            problems.append(f"row {i} is not a two-element record")
            continue
        d, v = r
        if not isinstance(d, str):
            problems.append(f"row {i} date is {type(d).__name__}, "
                            f"expected an ISO date string")
            continue
        try:
            parsed = dt.date.fromisoformat(d)
        except ValueError:
            problems.append(f"row {i} date {d!r} is not valid ISO 8601")
            continue
        if prev is not None:
            if parsed <= prev:
                problems.append(
                    f"row {i} date {d} is not strictly ascending/unique "
                    f"(previous {prev.isoformat()})")
        prev = parsed
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            problems.append(f"row {i} price is {type(v).__name__}, "
                            f"expected a number")
            continue
        fv = float(v)
        if fv != fv or fv in (float("inf"), float("-inf")):
            problems.append(f"row {i} price is non-finite")
        elif fv <= 0:
            problems.append(f"row {i} price {v} is not positive")
    return problems[:20]  # bounded; first 20 problems suffice


def _validate_row_metadata(env: dict) -> list[str]:
    """R3: validate n_rows / first_date / last_date against the rows."""
    problems = []
    n = env.get("n_rows")
    rows = env.get("rows")
    if "n_rows" not in env:
        problems.append("n_rows is missing")
    elif isinstance(n, bool) or not isinstance(n, int):
        problems.append(f"n_rows is {type(n).__name__}, expected an integer "
                        f"(bool is not an integer count)")
    elif n < 0:
        problems.append(f"n_rows is negative ({n})")
    if isinstance(n, int) and not isinstance(n, bool) and \
            isinstance(rows, list) and n != len(rows):
        problems.append(f"n_rows ({n}) does not agree with len(rows) "
                        f"({len(rows)})")
    if "first_date" not in env:
        problems.append("first_date is missing")
    if "last_date" not in env:
        problems.append("last_date is missing")
    # an empty dataset cannot accidentally pass as a valid market snapshot
    if isinstance(rows, list) and not rows:
        problems.append("rows collection is empty; an empty dataset is not "
                        "a valid market snapshot")
    if isinstance(rows, list) and rows:
        fd = rows[0][0] if isinstance(rows[0], (list, tuple)) \
            and len(rows[0]) == 2 else None
        ld = rows[-1][0] if isinstance(rows[-1], (list, tuple)) \
            and len(rows[-1]) == 2 else None
        if fd != env.get("first_date"):
            problems.append(
                f"first_date {env.get('first_date')!r} does not match the "
                f"stored rows ({fd!r})")
        if ld != env.get("last_date"):
            problems.append(
                f"last_date {env.get('last_date')!r} does not match the "
                f"stored rows ({ld!r})")
    return problems


def _validate_metadata(env: dict, man: dict) -> list[str]:
    """R3: validate instrument/calendar/quality metadata shapes and the
    manifest's agreement with the payload."""
    problems = []
    ident = env.get("instrument_identity")
    if not isinstance(ident, dict):
        problems.append(
            f"instrument_identity is {type(ident).__name__}, expected an "
            f"object")
    else:
        for k in ("symbol", "provider_exchange_code", "currency",
                  "identity_source", "membership_source"):
            if k not in ident:
                problems.append(f"instrument_identity missing field: {k}")
    cal = env.get("calendar_identity")
    if not isinstance(cal, dict):
        problems.append(
            f"calendar_identity is {type(cal).__name__}, expected an object")
    elif not isinstance(cal.get("implementation"), str) or \
            not isinstance(cal.get("version"), str):
        problems.append(
            "calendar_identity must carry string implementation and version")
    rb = env.get("return_basis")
    if not isinstance(rb, str) or not rb.strip():
        problems.append("return_basis must be a non-empty declared string")
    qr = env.get("quality_report")
    if not isinstance(qr, dict):
        problems.append(
            f"quality_report is {type(qr).__name__}, expected an object")
    # manifest values duplicated from the payload must agree
    for k in ("symbol", "vintage_classification", "content_sha256",
              "rows_payload_sha256", "research_context_sha256", "n_rows",
              "first_date", "last_date"):
        if k in man and k in env and man[k] != env[k]:
            problems.append(
                f"manifest field {k!r} disagrees with the payload "
                f"({man[k]!r} vs {env[k]!r})")
    if isinstance(man.get("calendar_identity"), dict) and \
            isinstance(env.get("calendar_identity"), dict) and \
            man["calendar_identity"] != env["calendar_identity"]:
        problems.append("manifest calendar_identity disagrees with payload")
    return problems[:20]


def verify_snapshot(store_dir: str) -> dict:
    """Verify a stored snapshot. NEVER raises on malformed input: returns
    a structured report with ok:false and precise reasons."""
    structural: list[str] = []
    integrity: list[str] = []
    admissibility: list[str] = []

    def _result(**extra):
        schema = extra.pop("schema", None)
        return {
            "ok": extra.pop("ok", None) is not False and
                  not structural and not integrity,
            "structural_valid": not structural,
            "content_intact": not integrity,
            "reasons": structural + integrity,
            "snapshot_schema": schema,
            **extra,
        }

    payload_path = os.path.join(store_dir, "payload.json")
    manifest_path = os.path.join(store_dir, "manifest.json")
    for p in (payload_path, manifest_path):
        if not os.path.exists(p):
            structural.append(f"missing {os.path.basename(p)}")
    if structural:
        return {"ok": False, "structural_valid": False,
                "content_intact": False, "admissible": False,
                "replayable": False, "research_context_complete": False,
                "reasons": structural, "snapshot_schema": None}

    try:
        with open(payload_path, "r", encoding="utf-8") as f:
            payload_text = f.read()
        env = json.loads(payload_text)
        with open(manifest_path, "r", encoding="utf-8") as f:
            man = json.load(f)
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        structural.append(f"unparseable json: {e}")
        return {"ok": False, "structural_valid": False,
                "content_intact": False, "admissible": False,
                "replayable": False, "research_context_complete": False,
                "reasons": structural, "snapshot_schema": None}

    if not isinstance(env, dict) or not isinstance(man, dict):
        structural.append("payload/manifest must be JSON objects")
        return {"ok": False, "structural_valid": False,
                "content_intact": False, "admissible": False,
                "replayable": False, "research_context_complete": False,
                "reasons": structural, "snapshot_schema": None}

    schema = env.get("snapshot_schema")
    if schema not in KNOWN_SCHEMAS:
        structural.append(f"unknown snapshot_schema {schema!r}")
    # R3: EXACT pairing. Cross-version combinations are rejected.
    if schema in REQUIRED_PAIRING:
        expected_store = REQUIRED_PAIRING[schema]
        if man.get("manifest_schema") != expected_store:
            structural.append(
                f"schema/manifest pairing violation: snapshot schema "
                f"{schema!r} requires manifest_schema {expected_store!r}, "
                f"found {man.get('manifest_schema')!r}")

    # ---- v3 required fields ----
    if schema == SNAPSHOT_SCHEMA:
        for k in _REQUIRED_PAYLOAD_FIELDS_V3:
            if k not in env:
                structural.append(f"payload missing required field: {k}")
        for k in _REQUIRED_MANIFEST_FIELDS_V3:
            if k not in man:
                structural.append(f"manifest missing required field: {k}")
        structural.extend(_validate_metadata(env, man))

    # R3 properties are derived from the ACTUAL payload, never inferred
    # from a mismatched manifest.
    replayable = is_replayable(store_dir)
    research_complete = is_research_context_complete(store_dir)

    if schema in (SNAPSHOT_SCHEMA, SNAPSHOT_SCHEMA_V2):
        structural.extend(_validate_rows_structure(env))
        structural.extend(_validate_row_metadata(env))
        if schema == SNAPSHOT_SCHEMA:
            ev = env.get("corporate_action_evidence")
            if not is_complete_events_report(ev):
                structural.append(
                    "corporate_action_evidence is missing or structurally "
                    "incomplete; research context cannot be claimed")

    # ---- content integrity: recompute from STORED data ----
    stored_hash = _sha256(payload_text)
    if man.get("stored_payload_sha256") and \
            stored_hash != man["stored_payload_sha256"]:
        integrity.append("payload bytes do not match the manifest hash "
                         "(corruption or tampering)")
    if replayable and not structural:
        try:
            recomputed = content_hash(env)
            if recomputed != env.get("content_sha256"):
                integrity.append(
                    "recomputed content hash does not match the recorded "
                    "content_sha256 (stored provenance/rows were altered)")
            rows_h = rows_payload_sha256(load_rows(store_dir))
            if rows_h != env.get("rows_payload_sha256"):
                integrity.append("recomputed rows hash does not match the "
                                 "recorded rows hash")
            if man.get("content_sha256") and \
                    man["content_sha256"] != env.get("content_sha256"):
                integrity.append(
                    "manifest content hash disagrees with payload")
        except (SnapshotError, ValueError, TypeError) as e:
            integrity.append(f"hash recomputation failed: {e}")
    if schema == SNAPSHOT_SCHEMA:
        ev = env.get("corporate_action_evidence")
        if isinstance(ev, dict):
            try:
                rch = research_context_hash(env)
                if rch != env.get("research_context_sha256"):
                    integrity.append(
                        "recomputed research_context_sha256 does not match: "
                        "stored corporate-action evidence, instrument "
                        "identity, or calendar identity was altered")
                if man.get("research_context_sha256") and \
                        man["research_context_sha256"] != \
                        env.get("research_context_sha256"):
                    integrity.append(
                        "manifest research_context hash disagrees with "
                        "payload")
            except (TypeError, ValueError) as e:
                integrity.append(f"research-context hash failed: {e}")
        elif "corporate_action_evidence" in env:
            structural.append(
                "corporate_action_evidence present but not an object")
    if man.get("manifest_sha256"):
        try:
            m2 = dict(man)
            claimed = m2.pop("manifest_sha256")
            if _sha256(json.dumps(m2, indent=2, sort_keys=True)) != claimed:
                integrity.append("manifest self-hash mismatch")
        except (TypeError, ValueError) as e:
            integrity.append(f"manifest self-hash check failed: {e}")
    if env.get("vintage_classification") != man.get("vintage_classification"):
        integrity.append("vintage classification differs between payload "
                         "and manifest")

    # ---- analytical admissibility (NOT the same as integrity) ----
    vintage = env.get("vintage_classification")
    if vintage == provenance.VINTAGE_RETROSPECTIVE:
        admissibility.append(
            "data are historical_retrospective_adjusted: observation-time "
            "cutoff only; no point-in-time vintage claim")
    qr = env.get("quality_report")
    if not isinstance(qr, dict):
        qr = {}
        if "quality_report" in env:
            structural.append("quality_report is present but not an object")
    for w in qr.get("calendar_warnings") or []:
        admissibility.append(f"calendar warning: {w}")
    if qr.get("stale"):
        admissibility.append(
            f"stale data: {qr.get('stale_days')} days beyond as_of")
    if schema == SNAPSHOT_SCHEMA:
        ev = env.get("corporate_action_evidence")
        if isinstance(ev, dict):
            if ev.get("unexpected_categories"):
                admissibility.append(
                    f"unreviewed/unknown corporate-action category(ies): "
                    f"{sorted(ev['unexpected_categories'])}; research "
                    f"window is NOT admissible until reviewed")
            if ev.get("status") in ("malformed", "partial_malformed"):
                admissibility.append(
                    "corporate-action evidence is malformed; not "
                    "admissible")
        else:
            admissibility.append(
                "corporate_action_evidence is missing or malformed; not "
                "admissible")
    else:
        admissibility.append(
            f"schema {schema} does not persist complete corporate-action "
            f"evidence; research-context completeness cannot be claimed")
    if not replayable:
        admissibility.append(
            "snapshot is not price-replayable (no loadable stored rows)")

    ok = not structural and not integrity
    return {"ok": ok,
            "structural_valid": not structural,
            "content_intact": not integrity,
            "admissible": ok and not admissibility,
            "admissibility_notes": admissibility,
            "reasons": structural + integrity,
            "snapshot_schema": schema,
            "manifest_schema": man.get("manifest_schema"),
            "replayable": replayable,
            "research_context_complete": research_complete,
            "content_sha256": env.get("content_sha256"),
            "rows_payload_sha256": env.get("rows_payload_sha256"),
            "research_context_sha256":
                env.get("research_context_sha256"),
            "stored_payload_sha256": stored_hash,
            "manifest_sha256": man.get("manifest_sha256"),
            "vintage_classification": vintage}


def default_store_dir() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(here, "out", "snapshots")