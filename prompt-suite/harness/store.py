"""Reference artifact store: the only channel between agents.

Enforces (all denied attempts are logged and raise):
  * producer + domain: an artifact is written only by a registered producer role of that type, in its own domain;
  * immutability: ids are write-once; lineage refs must resolve to strictly earlier artifacts with matching hash;
  * release-gated reads: unreleased artifacts are readable only by their producer, the manifest's
    `pre_gate_readers`, and R3 for artifacts submitted to a gate; released ones by any same-domain agent role;
  * domain isolation: cross-domain reads need a human-signed, unexpired `isolation_exception` covering the id;
  * chain: gate_decision enters only via append_decision (owner-signed, hash-chained, internally consistent);
    a passing decision releases exactly the slots the manifest lists for that gate.
"""
import copy
from collections import namedtuple

from .common import (ZERO, art_hash, load_manifest, parse_ts, schema_errors, slot_parts, verify_human)
from .gates import entry_hash

Principal = namedtuple("Principal", "role domain")


class StoreError(PermissionError):
    pass


class ArtifactStore:
    def __init__(self, now="2026-01-01T00:00:00Z"):
        self.items, self.chain, self.submissions = {}, [], {}
        self.exceptions, self.log, self.now = [], [], now

    # -- helpers ------------------------------------------------------------------------------
    def _deny(self, p, op, aid, why):
        self.log.append({"op": op, "role": p.role, "domain": p.domain, "id": aid, "ok": False, "why": why})
        raise StoreError(f"{op} denied for {p.role}/{p.domain} on {aid}: {why}")

    def _ok(self, p, op, aid, note=""):
        self.log.append({"op": op, "role": p.role, "domain": p.domain, "id": aid, "ok": True, "why": note})

    def hashes(self):
        return {k: v["sha"] for k, v in self.items.items()}

    def head(self):
        return self.chain[-1]["entry_hash"] if self.chain else ZERO

    def is_released(self, aid):
        return bool(self.items[aid]["released_by"])

    # -- isolation exceptions -----------------------------------------------------------------
    def register_exception(self, approval):
        ok = (approval.get("artifact_type") == "human_approval" and approval.get("approval_type") == "isolation_exception"
              and approval.get("decision") == "approved" and str(approval.get("approver_id", "")).startswith("human:")
              and verify_human(approval) and parse_ts(approval["expires_at"]) > parse_ts(self.now)
              and not schema_errors(approval) and approval.get("covers"))
        if not ok:
            raise StoreError("isolation exception rejected: not a valid, unexpired, human-signed, scoped approval")
        self.exceptions.append(copy.deepcopy(approval))

    def _cross_domain_allowed(self, p, aid):
        return any(aid in e["covers"] and p.domain in e["domains"] and parse_ts(e["expires_at"]) > parse_ts(self.now)
                   for e in self.exceptions)

    def _domain_gate(self, p, op, a):
        public = load_manifest()["artifacts"][a["artifact_type"]].get("public", False)
        same = a["domain"] == p.domain or a["domain"] == "shared"
        if p.domain == "shared":
            same = a["domain"] == "shared" or public
        if not same and not self._cross_domain_allowed(p, a["artifact_id"]):
            self._deny(p, op, a["artifact_id"], f"cross-domain ({p.domain} -> {a['domain']}) without human exception")
        if not same:
            self._ok(p, op, a["artifact_id"], "isolation exception used")

    # -- writes -------------------------------------------------------------------------------
    def write(self, p, art):
        art = copy.deepcopy(art)
        m, t, aid = load_manifest(), art.get("artifact_type"), art.get("artifact_id", "?")
        reg = m["artifacts"].get(t)
        if reg is None:
            self._deny(p, "write", aid, "unknown artifact type")
        if t == "gate_decision":
            self._deny(p, "write", aid, "gate_decision enters only via append_decision")
        if p.role not in reg["producers"] or art.get("produced_by") != p.role:
            self._deny(p, "write", aid, f"{p.role} is not a registered producer of {t}")
        if art.get("domain") != p.domain and not (art.get("domain") == "shared" and p.role.startswith("M")):
            self._deny(p, "write", aid, "artifact domain differs from principal domain")
        errs = schema_errors(art)
        if errs:
            self._deny(p, "write", aid, "schema: " + "; ".join(errs[:2]))
        if aid in self.items:
            self._deny(p, "write", aid, "artifact ids are write-once")
        if t == "human_approval" and not verify_human(art):
            self._deny(p, "write", aid, "invalid human signature")
        for ref in art["inputs"]:
            src = self.items.get(ref["artifact_id"])
            if src is None or src["sha"] != ref["sha256"]:
                self._deny(p, "write", aid, f"lineage ref {ref['artifact_id']} unresolved or hash mismatch")
            if src["art"]["domain"] not in (art["domain"], "shared"):
                self._deny(p, "write", aid, "cross-domain lineage")
            if parse_ts(src["art"]["created_at"]) >= parse_ts(art["created_at"]):
                self._deny(p, "write", aid, "lineage ref is not strictly earlier")
        self.items[aid] = {"art": art, "sha": art_hash(art), "released_by": None}
        self._ok(p, "write", aid)
        return {"artifact_id": aid, "sha256": self.items[aid]["sha"]}

    # -- reads --------------------------------------------------------------------------------
    def stat(self, p, aid):
        """Metadata only (what R0 may see of unreleased artifacts)."""
        it = self.items.get(aid) or self._deny(p, "stat", aid, "unknown id")
        self._domain_gate(p, "stat", it["art"])
        a = it["art"]
        return {"artifact_id": aid, "artifact_type": a["artifact_type"], "sha256": it["sha"],
                "released": bool(it["released_by"])}

    def read(self, p, aid):
        it = self.items.get(aid) or self._deny(p, "read", aid, "unknown id")
        a = it["art"]
        self._domain_gate(p, "read", a)
        reg = load_manifest()["artifacts"][a["artifact_type"]]
        meta = p.role.startswith("M")
        if reg.get("public"):
            pass
        elif a["produced_by"] == p.role:
            pass
        elif it["released_by"] and not meta:
            pass
        elif p.role in reg.get("pre_gate_readers", []):
            pass
        elif p.role == "R3" and aid in self.submissions:
            pass
        else:
            self._deny(p, "read", aid, "artifact not released and role has no pre-gate access")
        self._ok(p, "read", aid)
        return copy.deepcopy(a), it["sha"]

    def submit(self, p, gate_id, ids):
        """R0 hands artifact refs to a gate; this grants R3 read access to exactly those ids."""
        if p.role != "R0":
            self._deny(p, "submit", gate_id, "only R0 submits artifacts to gates")
        for aid in ids:
            if aid not in self.items or self.items[aid]["art"]["domain"] not in (p.domain, "shared"):
                self._deny(p, "submit", aid, "unknown or foreign-domain artifact")
            self.submissions[aid] = gate_id
        self._ok(p, "submit", gate_id, f"{len(ids)} refs")

    # -- chain --------------------------------------------------------------------------------
    def append_decision(self, p, d):
        d = copy.deepcopy(d)
        m, gid = load_manifest(), d.get("gate_id", "?")
        owner = m["gates"].get(gid, {}).get("owner")
        if d.get("produced_by") != p.role or not (p.role == owner or (owner == "HUMAN" and p.role == "R3")):
            self._deny(p, "append_decision", gid, f"{p.role} is not the signer/owner of {gid}")
        if d.get("domain") != p.domain:
            self._deny(p, "append_decision", gid, "decision domain differs from principal domain")
        errs = schema_errors(d)
        if errs:
            self._deny(p, "append_decision", gid, "schema: " + "; ".join(errs[:2]))
        if d["sequence"] != len(self.chain) + 1 or d["prev_hash"] != self.head() or entry_hash(d) != d["entry_hash"]:
            self._deny(p, "append_decision", gid, "chain continuity / entry hash invalid")
        reg_ids = sorted(k for k, c in m["checks"].items() if c["g"] == gid)
        if sorted(e["check_id"] for e in d["evaluated"]) != reg_ids or \
                (d["decision"] == "pass") != all(e["status"] == "pass" for e in d["evaluated"]):
            self._deny(p, "append_decision", gid, "decision inconsistent with registered checks")
        for be in d["bundle"]:
            if be["artifact_id"] not in self.items or self.items[be["artifact_id"]]["sha"] != be["sha256"]:
                self._deny(p, "append_decision", gid, f"bundle ref {be['artifact_id']} not in store / hash differs")
        self.chain.append(d)
        self.items[d["artifact_id"]] = {"art": d, "sha": art_hash(d), "released_by": d["artifact_id"]}
        if d["decision"] == "pass":
            rels = [slot_parts(r) for r in m["gates"][gid]["releases"]]
            for be in d["bundle"]:
                t, v = slot_parts(be["slot"])
                if any(t == rt and (rv is None or v == rv) for rt, rv in rels):
                    self.items[be["artifact_id"]]["released_by"] = d["artifact_id"]
        self._ok(p, "append_decision", d["artifact_id"], d["decision"])
        return d
