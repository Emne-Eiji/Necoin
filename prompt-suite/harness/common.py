"""Shared helpers for the harness: manifest/schema loading, canonical hashing, timestamps,
dotted-path resolution, token estimation and a TEST-ONLY human signature stub."""
import hashlib
import hmac
import json
import math
import os
from datetime import datetime, timezone

import yaml
from jsonschema import Draft202012Validator

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ZERO = "0" * 64
_M = {}
_V = {}


def load_manifest(fresh=False):
    """Cached manifest. A fresh load refreshes the SAME dict in place so references held elsewhere never go stale."""
    if "m" not in _M:
        _M["m"] = yaml.safe_load(open(os.path.join(ROOT, "manifest.yaml"), encoding="utf-8"))
    elif fresh:
        new = yaml.safe_load(open(os.path.join(ROOT, "manifest.yaml"), encoding="utf-8"))
        _M["m"].clear()
        _M["m"].update(new)
    return _M["m"]


def validator(atype):
    if atype not in _V:
        path = os.path.join(ROOT, "schemas", f"{atype}.schema.json")
        _V[atype] = Draft202012Validator(json.load(open(path, encoding="utf-8")))
    return _V[atype]


def schema_errors(art):
    """Return a list of human-readable schema errors ([] if valid). Unknown type -> one error."""
    try:
        v = validator(art.get("artifact_type", ""))
    except (FileNotFoundError, AttributeError):
        return [f"no schema for artifact_type={art.get('artifact_type')!r}"]
    return [f"{'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message[:90]}" for e in v.iter_errors(art)]


# ---- hashing / time ---------------------------------------------------------------------------
def canon(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha256_text(s):
    return sha256_bytes(s.encode("utf-8"))


def art_hash(art):
    return sha256_bytes(canon(art))


def parse_ts(s):
    if len(s) == 10:
        return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def est_tokens(text):
    """Conservative heuristic (NOT a tokenizer): ceil(max(chars/3.8, words*1.3))."""
    return math.ceil(max(len(text) / 3.8, len(text.split()) * 1.3))


# ---- slots & paths ----------------------------------------------------------------------------
def slot_parts(slot):
    t, _, v = slot.partition("@")
    return t, (v or None)


def select(arts, slot):
    """Artifacts matching a slot `type` or `type@variant` (variant field per manifest.variant_fields)."""
    t, v = slot_parts(slot)
    vf = load_manifest().get("variant_fields", {}).get(t)
    return [a for a in arts if a.get("artifact_type") == t and (v is None or a.get(vf) == v)]


def slot_of(a):
    t = a.get("artifact_type")
    vf = load_manifest().get("variant_fields", {}).get(t)
    return f"{t}@{a[vf]}" if vf and a.get(vf) else t


def resolve(obj, path):
    """All values at a dotted path, expanding arrays at every level (including the last).
    '' returns [obj]. Missing keys yield nothing (callers fail closed on empty)."""
    cur = [obj]
    if path in (None, ""):
        return cur
    for part in path.split("."):
        nxt = []
        for c in cur:
            for it in (c if isinstance(c, list) else [c]):
                if isinstance(it, dict) and part in it:
                    nxt.append(it[part])
        cur = nxt
    out = []
    for v in cur:
        out.extend(v) if isinstance(v, list) else out.append(v)
    return out


def has_path(obj, path):
    """True if the dotted path exists in the artifact (an empty list counts as existing)."""
    cur = [obj]
    for part in path.split("."):
        nxt = [it[part] for c in cur for it in (c if isinstance(c, list) else [c]) if isinstance(it, dict) and part in it]
        if not nxt:
            return False
        cur = nxt
    return True


# ---- TEST-ONLY human signature stub -----------------------------------------------------------
# Production must replace this with a real signature scheme whose private key never reaches an agent.
# Only the "human" fixture in harness/pipeline.py and tests may call sign_human().
_HUMAN_TEST_KEY = b"kmh-harness-test-key-not-a-secret"


def _approval_body(a):
    return {k: v for k, v in a.items() if k != "signature"}


def sign_human(approval):
    return hmac.new(_HUMAN_TEST_KEY, canon(_approval_body(approval)), hashlib.sha256).hexdigest()


def verify_human(approval):
    try:
        return hmac.compare_digest(sign_human(approval), approval.get("signature", ""))
    except Exception:
        return False
