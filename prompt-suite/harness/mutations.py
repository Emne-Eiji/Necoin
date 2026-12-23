"""Derive, for every registered check, a mutation of the gate's PASSING bundle that violates exactly that predicate.
The tests then assert that the targeted check id (not merely "some check") fails, and that the clean bundle passes."""
import copy

from .common import art_hash, load_manifest, resolve, select, sha256_text
from .gates import run_checks

FAR = "2099-01-01T00:00:00Z"
BAD_HASH = "0" * 64


def _leaves(obj, parts):
    """(container, key) pairs for a dotted path, expanding lists on the way."""
    p, rest, out = parts[0], parts[1:], []
    for it in (obj if isinstance(obj, list) else [obj]):
        if isinstance(it, dict) and p in it:
            out += _leaves(it[p], rest) if rest else [(it, p)]
    return out


def set_first(art, path, value):
    """Overwrite the first scalar at `path` (or the first element when the path ends at a list of scalars)."""
    c, k = _leaves(art, path.split("."))[0]
    if isinstance(c[k], list):
        c[k][0] = value
    else:
        c[k] = value


def get_first(art, path):
    return resolve(art, path)[0]


def _violate(op, rhs):
    return {"eq": rhs + 1, "==": rhs + 1, "ne": rhs, "!=": rhs, "lt": rhs, "<": rhs, "lte": rhs + 1, "<=": rhs + 1,
            "gt": rhs, ">": rhs, "gte": rhs - 1, ">=": rhs - 1}[op]


def _flip(v):
    return (not v) if isinstance(v, bool) else (v + 1 if isinstance(v, (int, float)) else "__x__")


def _other(domain):
    return "crypto" if domain == "traditional" else "traditional"


def _first(bundle, slot):
    return select(bundle, slot)[0]


def apply(check, bundle, domain):
    """Mutate `bundle` (already a deep copy) in place so that `check` must fail. Returns the possibly new bundle."""
    a, f = check["a"], check["c"]
    if f == "schema_valid":
        _first(bundle, a["artifact"])["__extra__"] = 1
    elif f in ("ts_not_after", "ts_before"):
        set_first(_first(bundle, a["artifact"]), a["path"], FAR)
    elif f == "domain_consistent":
        _first(bundle, a["artifact"])["domain"] = _other(domain)
    elif f == "ledger_respects_gates":
        led = _first(bundle, a["artifact"])
        led["entries"] = [e for e in led["entries"] if e["action"] != "gate_result"]
    elif f == "hash_chain_valid":
        _first(bundle, a["artifact"])["evaluated_at"] = "2030-01-01T00:00:00Z"
    elif f == "decision_consistent":
        _first(bundle, a["artifact"])["evaluated"] = _first(bundle, a["artifact"])["evaluated"][1:]
    elif f == "all_have":
        item = resolve(_first(bundle, a["artifact"]), a["path"])[0]
        item.pop(a["keys"][0], None)
    elif f == "no_item_with":
        art = _first(bundle, a["artifact"])
        items = resolve(art, a["path"])
        if items:
            items[0][a["key"]] = a["values"][0]
        else:                                           # clean artifact has no items: add the forbidden one
            c, k = _leaves(art, a["path"].split("."))[0]
            c[k] = c[k] + [{a["key"]: a["values"][0]}]
    elif f == "count_at_least":
        art = _first(bundle, a["artifact"])
        if a.get("where"):
            for it in resolve(art, a["path"]):
                if all(it.get(k) == v for k, v in a["where"].items()):
                    k0 = next(iter(a["where"]))
                    it[k0] = _flip(it[k0]) if isinstance(it[k0], bool) else "__x__"
        else:
            c, k = _leaves(art, a["path"].split("."))[0]
            c[k] = c[k][: a["n"] - 1]
    elif f == "namespace_matches":
        set_first(_first(bundle, a["artifact"]), a["path"], f"{_other(domain)}/kb")
    elif f == "refs_resolve":
        art = _first(bundle, a["artifact"])
        if a.get("cover"):
            parent, leaf = a["path"].rsplit(".", 1)
            tvals = set(resolve(_first(bundle, a["target"]), a["target_path"]))
            c, k = _leaves(art, parent.split("."))[0]
            c[k] = [x for x in c[k] if x.get(leaf) not in tvals]
        else:
            set_first(art, a["path"], "DANGLING-REF")
    elif f == "citations_verify":
        cl = resolve(_first(bundle, a["artifact"]), a["path"])[0]
        cl["quote"] = "A fabricated sentence that no stored source contains."
        cl["quote_sha256"] = sha256_text(cl["quote"])          # hash is VALID: only the source lookup can catch it
    elif f == "fields_cmp":
        art = _first(bundle, a["artifact"])
        rhs = get_first(art, a["path_b"]) if a.get("path_b") else a["value"]
        set_first(art, a["path_a"], _violate(a["op"], rhs))
    elif f == "field_equals":
        art = _first(bundle, a["artifact"])
        set_first(art, a["path"], _flip(get_first(art, a["path"])))
    elif f == "field_in":
        set_first(_first(bundle, a["artifact"]), a["path"], "__x__")
    elif f == "no_hedge_language":
        art = _first(bundle, a["artifact"])
        set_first(art, a["path"], get_first(art, a["path"]) + " This might work.")
    elif f == "hash_matches":
        set_first(_first(bundle, a["artifact"]), a["path"], BAD_HASH)
    elif f == "refs_hash_match":
        resolve(_first(bundle, a["artifact"]), a["path"])[0]["sha256"] = BAD_HASH
    elif f == "items_cmp":
        art = _first(bundle, a["artifact"])
        set_first(art, a["path"], _violate(a["op"], a["value"]))
    elif f == "criteria_reported_honestly":
        _first(bundle, a["result"])["criteria_evaluations"][0]["threshold"] += 1.0      # goalposts moved
    elif f == "criteria_all_met":
        cr = _first(bundle, a["hypothesis"])["falsification_criteria"][0]
        ent = next(x for x in _first(bundle, a["result"])["results"]
                   if x["split_name"] == cr["split"] and cr["metric"] in x["metrics"])
        ent["metrics"][cr["metric"]] = _violate(cr["operator"], cr["threshold"])
    elif f == "categories_covered":
        art = _first(bundle, a["artifact"])
        req = load_manifest()[a["required"][1:]] if isinstance(a["required"], str) else a["required"]
        c, k = _leaves(art, a["path"].split("."))[0]
        c[k] = [x for x in c[k] if (x.get(a["key"]) if a["key"] else x) != req[0]]
    elif f == "gate_passed":
        for r in _first(bundle, a["artifact"])["evidence_refs"]:
            if r["role"] == a["role"]:
                r["sha256"] = BAD_HASH
    elif f == "human_approval_valid":
        bundle = [x for x in bundle if x.get("artifact_type") != "human_approval"]
    elif f == "replay_matches":
        r = _first(bundle, a["artifact"])
        k = next(iter(r["results"][0]["metrics"]))
        r["results"][0]["metrics"][k] += 1.0                                              # fabricated metric
    elif f == "integrity_reproduced":
        rep = _first(bundle, a["artifact"])
        rep["checks"][0]["status"] = "fail" if rep["checks"][0]["status"] == "pass" else "pass"   # report disagrees with the re-run
    elif f == "trial_count_matches":
        _first(bundle, a["artifact"])["n_trials_executed"] += 1                                    # reported count != sandbox log
    elif f == "count_covers":
        set_first(_first(bundle, a["artifact"]), a["path"], 0)                                     # empty attestation
    else:
        raise NotImplementedError(f"no mutation for predicate {f}")
    return bundle


def mutated_evaluation(check_id, bundle, ctx):
    """Return (statuses_of_the_target_check_after_mutation, all_results). Store hashes follow the mutated bundle so the
    substitution detector does not mask the targeted predicate."""
    ch = load_manifest()["checks"][check_id]
    b2 = apply(ch, copy.deepcopy(bundle), ctx["domain"])
    ctx2 = {**ctx, "hashes": {**ctx["hashes"], **{x["artifact_id"]: art_hash(x) for x in b2 if "artifact_id" in x}}}
    res = run_checks(ch["g"], b2, ctx2)
    return next(r for r in res if r["check_id"] == check_id), res
