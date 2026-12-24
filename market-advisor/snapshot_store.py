"""Phase 3: persistent, REPLAYABLE immutable snapshot store (stdlib only).

Corrective revision (2026-12-24). The original Phase 3 implementation hashed
rows but never stored them: the envelope carried provenance and a content
hash, while the actual (date, close) rows existed only in a separate pickle
cache. A snapshot could be verified but not replayed, and the manifest's
claim of preserving market data was untrue. This revision fixes that.

Schema: `neco-snapshot-2`

  neco-snapshot-2 (this module) REPLAYABLE: persists the exact canonical
  rows the research pipeline consumes, so a snapshot can be reloaded with no
  network access and the original content hash recomputed from stored data.
  neco-snapshot-1 (Phase 1 helper, and the first Phase 3 capture) is
  SUMMARY-ONLY: provenance + hashes, no rows. It is identified as such
  (`replayable: false`) and must never be presented as replayable. Old
  snapshots are NOT silently reinterpreted under the new schema.

Verification reports three DISTINCT things, which are often confused:
  structural validity   files exist, parse, and have the right shape
  content integrity     stored bytes and rows reproduce the recorded hashes
  analytical admissibility  corporate-action / vintage / quality conditions
                        that make the data usable for a given purpose
A snapshot can pass the first two and still fail the third: integrity is
not permission to analyze.

Transactions: payload and manifest are written into a temporary sibling
directory, fully verified there, then atomically renamed to the final
identity. A failure between writes therefore leaves the final identity
absent, never half-present, so a later capture cannot mistake an incomplete
snapshot for a duplicate.

Honesty constraints (do not relax):
  - Storing a retrospective pull does NOT make it point-in-time for its
    historical dates. The classification is preserved, not upgraded.
  - `close` is the provider's split-adjusted, dividend-EXCLUSIVE series;
    the return basis is declared, not implied.
  - Secrets are scanned over the fully serialized payload BEFORE any
    persistent write; a hit refuses the capture.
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

SNAPSHOT_SCHEMA = "neco-snapshot-2"
SNAPSHOT_SCHEMA_LEGACY = "neco-snapshot-1"
SNAPSHOT_STORE_SCHEMA = "neco-snapshot-store-2"

# Key-context patterns only: a suspicious field NAME followed by a JSON value.
# Scanning for bare words would false-positive on legitimate prose (the
# envelope's own note that "no credentials are part of the request").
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


class SnapshotError(Exception):
    pass


class SnapshotConflict(SnapshotError):
    """An existing snapshot identity has different or incomplete content."""


class SnapshotIncomplete(SnapshotError):
    """An existing snapshot directory is present but not valid/complete."""


# ---------------------------------------------------------------- rows

def canonical_rows(rows) -> list[list]:
    """Deterministic canonical form of the pipeline's rows.

    Each row is [ISO date, float value]. Dates are emitted as ISO strings and
    values as repr-exact floats so a reload reproduces the identical
    sequence. Nothing is rounded, sorted differently, or reformatted.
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


def rows_from_canonical(canonical: list) -> list[tuple]:
    """Reconstruct (dt.date, float) rows from the canonical form."""
    return [(dt.date.fromisoformat(d), float(v)) for d, v in canonical]


def rows_payload_sha256(rows) -> str:
    """Hash of the canonical rows alone (stable across captures of the same
    data regardless of when they were fetched)."""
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


def instrument_identity(meta: dict | None = None, *, observed_at: str | None = None,
                        fetched_identity: dict | None = None) -> dict:
    """Instrument/exchange identity from PROVIDER METADATA ONLY.

    `fetched_identity` is data.extract_exchange_identity(meta) when available
    (the live path). Without it we report explicit unknowns. The exchange is
    NEVER inferred from the symbol: AAPL and MSFT are Nasdaq-listed
    (NMS / NasdaqGS), which an earlier hard-coded 'NYSE' label asserted
    incorrectly.

    Listing exchange, trading-calendar implementation, and calendar version
    are separate fields: a US equity may be Nasdaq-listed while the project's
    calendar implementation happens to model NYSE sessions.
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
        # separate concerns, kept separate on purpose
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


# ---------------------------------------------------------------- capture

def build_envelope(fetched: dict, *, store_dir: str | None = None) -> dict:
    """Build the neco-snapshot-2 envelope INCLUDING the canonical rows."""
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

    envelope = {
        "snapshot_schema": SNAPSHOT_SCHEMA,
        "replayable": True,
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
        "fields_consumed": ca.get("fields_consumed",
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
            "corporate_actions": {
                "events_status": (ca.get("events_report") or {}).get("status"),
                "events_field_present":
                    (ca.get("events_report") or {}).get("events_field_present"),
                "categories_absent":
                    (ca.get("events_report") or {}).get("categories_absent"),
                "n_events": len((ca.get("events_report") or {}).get("events", [])),
                "admissible": (ca.get("admissibility") or {}).get("admissible"),
            },
        },
        "n_rows": len(canonical),
        "first_date": canonical[0][0] if canonical else None,
        "last_date": canonical[-1][0] if canonical else None,
        # the exact canonical rows consumed by the pipeline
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

    # content hash covers provenance + canonical rows: recomputable from
    # stored data alone, which is what makes integrity verifiable offline.
    envelope["content_sha256"] = content_hash(envelope)
    return envelope


def content_hash(envelope: dict) -> str:
    """Recompute the content hash from a snapshot envelope's stored inputs."""
    prov_payload = _canonical(envelope.get("provenance") or {})
    row_payload = json.dumps(envelope.get("rows") or [],
                             separators=(",", ":"), sort_keys=True)
    return _sha256(prov_payload + "|" + row_payload)


def capture_and_store(fetched: dict, store_dir: str, *,
                      as_of: str | None = None) -> dict:
    """Persist one fetch_daily result as an immutable replayable snapshot.

    Transactional: build -> write into a temp sibling -> verify the complete
    temp snapshot -> atomic rename to the final identity. Failure anywhere
    before the rename leaves no final directory.
    """
    envelope = build_envelope(fetched, store_dir=store_dir)
    if as_of:
        envelope["as_of_cutoff"] = as_of

    payload_text = json.dumps(envelope, indent=2, sort_keys=True)
    # secrets gate over the FULLY serialized payload (rows included), before
    # any persistent write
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
        # An existing identity must be COMPLETE and VALID to be a duplicate.
        rep = verify_snapshot(final_dir)
        if rep["ok"] and rep.get("replayable"):
            with open(os.path.join(final_dir, "payload.json"), "r",
                      encoding="utf-8") as f:
                if _sha256(f.read()) == stored_hash:
                    return {"status": "duplicate", "snapshot_dir": final_dir,
                            "content_sha256": envelope["content_sha256"],
                            "stored_payload_sha256": stored_hash,
                            "replayable": True,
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
            "captured_at_utc": envelope["recorded_at_utc"],
            "provider": envelope["provider"],
            "symbol": envelope["symbol"],
            "vintage_classification": envelope["vintage_classification"],
            "return_basis": envelope["return_basis"],
            "content_sha256": envelope["content_sha256"],
            "rows_payload_sha256": envelope["rows_payload_sha256"],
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

        # verify the COMPLETE temp snapshot before publishing it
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
            "stored_payload_sha256": stored_hash,
            "manifest_sha256": manifest["manifest_sha256"],
            "replayable": True,
            "identity": envelope["instrument_identity"]}


# ---------------------------------------------------------------- load/verify

def load_envelope(store_dir: str) -> dict:
    p = os.path.join(store_dir, "payload.json")
    if not os.path.exists(p):
        raise SnapshotError(f"no payload.json in {store_dir}")
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def load_rows(store_dir: str) -> list[tuple]:
    """Reconstruct the pipeline's rows from a stored snapshot. No network."""
    env = load_envelope(store_dir)
    if env.get("snapshot_schema") != SNAPSHOT_SCHEMA or "rows" not in env:
        raise SnapshotError(
            f"snapshot is {env.get('snapshot_schema')} and stores no rows; "
            f"it is not replayable (summary-only)")
    return rows_from_canonical(env["rows"])


def is_replayable(store_dir: str) -> bool:
    try:
        env = load_envelope(store_dir)
    except (SnapshotError, json.JSONDecodeError, OSError):
        return False
    return (env.get("snapshot_schema") == SNAPSHOT_SCHEMA
            and isinstance(env.get("rows"), list)
            and bool(env.get("replayable")))


def manifest_of(store_dir: str) -> dict | None:
    p = os.path.join(store_dir, "manifest.json")
    if not os.path.exists(p):
        return None
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def verify_snapshot(store_dir: str) -> dict:
    """Verify a stored snapshot along three distinct axes."""
    structural, integrity, admissibility = [], [], []

    payload_path = os.path.join(store_dir, "payload.json")
    manifest_path = os.path.join(store_dir, "manifest.json")
    for p in (payload_path, manifest_path):
        if not os.path.exists(p):
            structural.append(f"missing {os.path.basename(p)}")
    if structural:
        return {"ok": False, "structural_valid": False,
                "content_intact": False, "admissible": False,
                "reasons": structural,
                "snapshot_schema": None, "replayable": False}

    try:
        env = load_envelope(store_dir)
        man = manifest_of(store_dir) or {}
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        structural.append(f"unparseable json: {e}")
        return {"ok": False, "structural_valid": False,
                "content_intact": False, "admissible": False,
                "reasons": structural}

    schema = env.get("snapshot_schema")
    if schema not in (SNAPSHOT_SCHEMA, SNAPSHOT_SCHEMA_LEGACY):
        structural.append(f"unknown snapshot_schema {schema!r}")
    replayable = is_replayable(store_dir)
    if schema == SNAPSHOT_SCHEMA and "rows" not in env:
        structural.append("neco-snapshot-2 envelope has no rows collection")

    # ---- content integrity: recompute from STORED data ----
    with open(payload_path, "r", encoding="utf-8") as f:
        payload_text = f.read()
    stored_hash = _sha256(payload_text)
    if man.get("stored_payload_sha256") and \
            stored_hash != man["stored_payload_sha256"]:
        integrity.append("payload bytes do not match the manifest hash "
                         "(corruption or tampering)")
    if replayable:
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
            integrity.append("manifest content hash disagrees with payload")
    if man.get("manifest_sha256"):
        m2 = dict(man)
        claimed = m2.pop("manifest_sha256")
        if _sha256(json.dumps(m2, indent=2, sort_keys=True)) != claimed:
            integrity.append("manifest self-hash mismatch")
    if env.get("vintage_classification") != man.get("vintage_classification"):
        integrity.append("vintage classification differs between payload "
                         "and manifest")

    # ---- analytical admissibility (NOT the same as integrity) ----
    vintage = env.get("vintage_classification")
    if vintage == provenance.VINTAGE_RETROSPECTIVE:
        admissibility.append(
            "data are historical_retrospective_adjusted: observation-time "
            "cutoff only; no point-in-time vintage claim")
    qr = env.get("quality_report") or {}
    for w in qr.get("calendar_warnings") or []:
        admissibility.append(f"calendar warning: {w}")
    if qr.get("stale"):
        admissibility.append(
            f"stale data: {qr.get('stale_days')} days beyond as_of")
    ca = qr.get("corporate_actions") or {}
    if ca.get("admissible") is False:
        admissibility.append("corporate-action admissibility failed")
    if not replayable:
        admissibility.append(
            "snapshot is summary-only (no stored rows): it cannot be "
            "replayed or re-scored")

    reasons = structural + integrity
    return {"ok": not (structural or integrity),
            "structural_valid": not structural,
            "content_intact": not integrity,
            "admissible": not admissibility,
            "admissibility_notes": admissibility,
            "reasons": reasons,
            "snapshot_schema": schema,
            "replayable": replayable,
            "content_sha256": env.get("content_sha256"),
            "rows_payload_sha256": env.get("rows_payload_sha256"),
            "stored_payload_sha256": stored_hash,
            "manifest_sha256": man.get("manifest_sha256"),
            "vintage_classification": vintage}


def default_store_dir() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(here, "out", "snapshots")