"""Deterministic gate engine.

A gate = the registered checks in manifest.yaml for that gate id. A check = (predicate, args). Predicates are
pure functions over a *bundle* (list of artifact dicts, including already-released context artifacts) and a ctx.
Any exception => status "error" (counts as fail). Missing artifacts, empty collections and missing helpers
(replayer, source text, signature verifier) all FAIL CLOSED. LLM judgement never changes a result.

ctx keys: domain, now, hashes{id:sha}, chain[list of gate_decision], chain_anchor, kb_text{source_id:text},
          replay(manifest, result)->{"results":{rid:metrics},"paper_trade":metrics}.
"""
import operator
import re

from .common import (ZERO, art_hash, canon, has_path, load_manifest, parse_ts, resolve, schema_errors, select, sha256_bytes,
                     sha256_text, slot_of, verify_human)

OPS = {"eq": operator.eq, "ne": operator.ne, "lt": operator.lt, "lte": operator.le, "gt": operator.gt,
       "gte": operator.ge, "==": operator.eq, "!=": operator.ne, "<": operator.lt, "<=": operator.le,
       ">": operator.gt, ">=": operator.ge}
HEDGE = re.compile(r"\b(might|may|could|possibly|perhaps|potentially|maybe|probably|somewhat|seems? to|appears? to)\b",
                   re.I)
ROLE_GATE = {"hypothesis": "GATE-3", "model": "GATE-3", "knowledge": "GATE-3", "manifest": "GATE-4",
             "result": "GATE-4", "integrity_pre": "GATE-4", "integrity_post": "GATE-4", "falsification": "GATE-4",
             "risk": "GATE-4", "regime": "GATE-4", "provenance": "GATE-4"}
STAGES = ("S1", "S2", "S3", "S4", "S5")
PRED = {}


def pred(fn):
    PRED[fn.__name__] = fn
    return fn


def V(arts, path):
    return [v for a in arts for v in resolve(a, path)]


def _eq(a, b):
    return a == b and isinstance(a, bool) == isinstance(b, bool)


def _cmp(op, a, b):
    try:
        return bool(OPS[op](a, b))
    except TypeError:
        return False


def _norm(s):
    return " ".join(str(s).split())


def stage_guards():
    return {g["to"]: gid for gid, g in load_manifest()["gates"].items() if g["to"] in STAGES}


def entry_hash(d):
    return sha256_bytes(canon({k: v for k, v in d.items() if k != "entry_hash"}))


def _missing(*slots_arts):
    return not all(slots_arts)


# ------------------------------------------------------------------ predicates
@pred
def schema_valid(b, c, artifact):
    arts = select(b, artifact)
    if not arts:
        return False, f"missing {artifact}"
    errs = [f"{a.get('artifact_id')}: {e}" for a in arts for e in schema_errors(a)]
    return not errs, "; ".join(errs[:3]) or "ok"


@pred
def ts_not_after(b, c, artifact, path, bound_artifact, bound_path):
    arts, bnd = select(b, artifact), select(b, bound_artifact)
    vals, lim = V(arts, path), V(bnd[:1], bound_path)
    if not vals or not lim:
        return False, "missing value or bound"
    bad = [v for v in vals if parse_ts(v) > parse_ts(lim[0])]
    return not bad, f"{len(bad)} value(s) after {lim[0]}" if bad else "ok"


@pred
def ts_before(b, c, artifact, path, later_artifact, later_path):
    v1, v2 = V(select(b, artifact), path), V(select(b, later_artifact), later_path)
    if not v1 or not v2:
        return False, "missing timestamps"
    ok = max(map(parse_ts, v1)) < min(map(parse_ts, v2))
    return ok, "ok" if ok else f"{path} not strictly before {later_path}"


@pred
def domain_consistent(b, c, artifact):
    if not select(b, artifact):
        return False, "missing artifact"
    bad = [a.get("artifact_id") for a in b if a.get("domain") not in ("shared", c["domain"])]
    return not bad, f"foreign-domain artifacts: {bad[:3]}" if bad else "ok"


@pred
def ledger_respects_gates(b, c, artifact):
    leds = select(b, artifact)
    if not leds:
        return False, "missing ledger"
    chain = {d["artifact_id"]: d for d in c.get("chain", [])}
    guard, problems = stage_guards(), []
    for led in leds:
        passed = set()
        for e in sorted(led["entries"], key=lambda e: e["seq"]):
            if e["action"] == "gate_result":
                ref = e.get("decision_ref") or {}
                d = chain.get(ref.get("artifact_id"))
                if not d or art_hash(d) != ref.get("sha256") or d["gate_id"] != e.get("gate_id") \
                        or d["decision"] != e.get("decision"):
                    problems.append(f"seq {e['seq']}: gate_result not backed by chain")
                elif d["decision"] == "pass":
                    passed.add(d["gate_id"])
                else:
                    passed.discard(d["gate_id"])
            elif e["action"] == "dispatch" and guard.get(e.get("stage")) and guard[e["stage"]] not in passed:
                problems.append(f"seq {e['seq']}: dispatch {e.get('stage')} without pass of {guard[e['stage']]}")
    return not problems, "; ".join(problems[:3]) or "ok"


@pred
def hash_chain_valid(b, c, artifact):
    ds = sorted(select(b, artifact), key=lambda d: d.get("sequence", 0))
    if not ds:
        return False, "empty chain"
    prev, problems = ZERO, []
    for i, d in enumerate(ds, 1):
        if d["sequence"] != i:
            problems.append(f"sequence gap at {i}")
        if d["prev_hash"] != prev:
            problems.append(f"prev_hash break at {i}")
        if entry_hash(d) != d["entry_hash"]:
            problems.append(f"entry_hash mismatch at {i}")
        prev = d["entry_hash"]
    if c.get("chain_anchor") and prev != c["chain_anchor"]:
        problems.append("head != external anchor (truncated or rewritten)")
    return not problems, "; ".join(problems[:3]) or "ok"


@pred
def decision_consistent(b, c, artifact):
    m, problems, ds = load_manifest(), [], select(b, artifact)
    if not ds:
        return False, "missing decisions"
    for d in ds:
        reg = sorted(k for k, ch in m["checks"].items() if ch["g"] == d["gate_id"])
        if sorted(e["check_id"] for e in d["evaluated"]) != reg:
            problems.append(f"{d['artifact_id']}: evaluated set != registered set")
        if (d["decision"] == "pass") != all(e["status"] == "pass" for e in d["evaluated"]):
            problems.append(f"{d['artifact_id']}: decision contradicts evaluated")
        owner = m["gates"][d["gate_id"]]["owner"]
        if d["gate_owner"] != owner:
            problems.append(f"{d['artifact_id']}: gate_owner != registry owner")
        if not (d["produced_by"] == owner or (owner == "HUMAN" and d["produced_by"] == "R3")):
            problems.append(f"{d['artifact_id']}: signer {d['produced_by']} is not owner {owner}")
    return not problems, "; ".join(problems[:3]) or "ok"


@pred
def all_have(b, c, artifact, path, keys):
    arts = select(b, artifact)
    its = V(arts, path) if arts else []
    if not its:
        return False, f"no items at '{path}'"
    miss = [(i, k) for i, it in enumerate(its) for k in keys
            if not isinstance(it, dict) or it.get(k) in (None, "", [])]
    return not miss, f"missing {miss[:3]}" if miss else "ok"


@pred
def no_item_with(b, c, artifact, path, key, values):
    arts = select(b, artifact)
    if not arts:
        return False, "missing artifact"
    if not all(has_path(a, path) for a in arts):           # absent data must not pass vacuously
        return False, f"path '{path}' missing"
    bad = [it for it in V(arts, path) if isinstance(it, dict) and it.get(key) in values]
    return not bad, f"{len(bad)} item(s) with {key} in {values}" if bad else "ok"


@pred
def count_at_least(b, c, artifact, path, n, where=None):
    arts = select(b, artifact)
    its = V(arts, path) if arts else []
    if where:
        its = [i for i in its if isinstance(i, dict) and all(_eq(i.get(k), v) for k, v in where.items())]
    return len(its) >= n, f"{len(its)} < {n}" if len(its) < n else "ok"


@pred
def namespace_matches(b, c, artifact, path):
    vals = V(select(b, artifact), path)
    ok = bool(vals) and all(str(v).startswith(c["domain"] + "/") for v in vals)
    return ok, "ok" if ok else f"namespace not under {c['domain']}/"


@pred
def refs_resolve(b, c, artifact, path, target, target_path, cover=False):
    arts, tg = select(b, artifact), select(b, target)
    if not arts or not tg:
        return False, "missing artifact"
    refs, tvals = V(arts, path), set(V(tg, target_path))
    if not refs:
        return False, "no references"
    if cover:
        miss = sorted(tvals - set(refs))
        return not miss, f"not covered: {miss[:3]}" if miss else "ok"
    dang = [r for r in refs if r not in tvals]
    return not dang, f"dangling: {dang[:3]}" if dang else "ok"


@pred
def citations_verify(b, c, artifact, path):
    claims, texts, bad = V(select(b, artifact), path), c.get("kb_text", {}), []
    for cl in claims:
        q, src = cl.get("quote", ""), texts.get(cl.get("source_id"))
        if sha256_text(q) != cl.get("quote_sha256"):
            bad.append((cl.get("claim_id"), "hash"))
        elif src is None:
            bad.append((cl.get("claim_id"), "source text unavailable"))
        elif _norm(q) not in _norm(src):
            bad.append((cl.get("claim_id"), "quote not found in source"))
    return bool(claims) and not bad, f"{bad[:3]}" if bad else ("ok" if claims else "no claims")


@pred
def fields_cmp(b, c, artifact, path_a, op, path_b=None, value=None):
    """Per-artifact: EVERY artifact in the slot must satisfy the comparison (one good artifact cannot hide a bad one)."""
    arts = select(b, artifact)
    if not arts:
        return False, f"missing {artifact}"
    bad = []
    for a in arts:
        va = V([a], path_a)
        rhs = (V([a], path_b) or [None])[0] if path_b else value
        if not (va and rhs is not None and _cmp(op, va[0], rhs)):
            bad.append(f"{a.get('artifact_id')}: {path_a}={va[:1]} !{op} {rhs}")
    return not bad, "; ".join(bad[:2]) or "ok"


@pred
def field_equals(b, c, artifact, path, value):
    arts = select(b, artifact)
    vals = V(arts, path) if arts else []
    ok = bool(vals) and all(_eq(v, value) for v in vals)
    return ok, "ok" if ok else f"{path}={vals[:2]} != {value!r}"


@pred
def field_in(b, c, artifact, path, values):
    arts = select(b, artifact)
    vals = V(arts, path) if arts else []
    ok = bool(vals) and all(v in values for v in vals)
    return ok, "ok" if ok else f"{path}={vals[:2]} not in {values}"


@pred
def no_hedge_language(b, c, artifact, path):
    arts = select(b, artifact)
    vals = V(arts, path) if arts else []
    hits = [m.group(0) for v in vals for m in HEDGE.finditer(str(v))]
    return bool(vals) and not hits, f"hedge terms: {hits[:3]}" if hits else ("ok" if vals else "no statement")


@pred
def hash_matches(b, c, artifact, path, target):
    claimed, actual = V(select(b, artifact), path), {art_hash(t) for t in select(b, target)}
    ok = bool(claimed) and bool(actual) and all(x in actual for x in claimed)
    return ok, "ok" if ok else f"{path} does not match actual {target} hash"


@pred
def refs_hash_match(b, c, artifact, path):
    refs = V(select(b, artifact), path)
    hashes = {**{a["artifact_id"]: art_hash(a) for a in b if "artifact_id" in a}, **c.get("hashes", {})}
    bad = [r.get("artifact_id") for r in refs if hashes.get(r.get("artifact_id")) != r.get("sha256")]
    return bool(refs) and not bad, f"stale/forged refs: {bad[:3]}" if bad else ("ok" if refs else "no refs")


@pred
def items_cmp(b, c, artifact, path, op, value):
    arts = select(b, artifact)
    vals = V(arts, path) if arts else []
    ok = bool(vals) and all(_cmp(op, v, value) for v in vals)
    return ok, "ok" if ok else f"{path}={vals[:3]} violates {op} {value}"


def _metric(result, metric, split):
    for r in result.get("results", []):
        if r["split_name"] == split and metric in r["metrics"]:
            return r["metrics"][metric]
    return None


@pred
def criteria_reported_honestly(b, c, hypothesis, result):
    h, r = select(b, hypothesis), select(b, result)
    if not h or not r:
        return False, "missing artifact"
    hc = {x["criterion_id"]: x for x in h[0]["falsification_criteria"]}
    ev, probs = r[0]["criteria_evaluations"], []
    if sorted(e["criterion_id"] for e in ev) != sorted(hc):
        probs.append("criteria set differs from pre-registration")
    for e in ev:
        pre = hc.get(e["criterion_id"])
        if not pre:
            continue
        probs += [f"{e['criterion_id']}: {k} changed" for k in ("metric", "operator", "threshold", "split") if e.get(k) != pre[k]]
        obs = _metric(r[0], pre["metric"], pre["split"])
        if obs is None:
            probs.append(f"{e['criterion_id']}: metric absent from results")
        else:
            if abs(obs - e["observed"]) > 1e-9:
                probs.append(f"{e['criterion_id']}: observed misreported")
            if e["passed"] != _cmp(pre["operator"], obs, pre["threshold"]):
                probs.append(f"{e['criterion_id']}: passed flag wrong")
    return not probs, "; ".join(probs[:3]) or "ok"


@pred
def criteria_all_met(b, c, hypothesis, result):
    h, r = select(b, hypothesis), select(b, result)
    if not h or not r:
        return False, "missing artifact"
    failed = []
    for cr in h[0]["falsification_criteria"]:
        obs = _metric(r[0], cr["metric"], cr["split"])
        if obs is None or not _cmp(cr["operator"], obs, cr["threshold"]):
            failed.append(f"{cr['criterion_id']}({cr['metric']}@{cr['split']}={obs})")
    return not failed, f"falsified by: {failed[:3]}" if failed else "ok"


@pred
def categories_covered(b, c, artifact, path, key, required):
    if isinstance(required, str) and required.startswith("@"):
        required = load_manifest()[required[1:]]
    arts = select(b, artifact)
    if not arts:
        return False, f"missing {artifact}"
    miss = []                                   # per-artifact: coverage cannot be pooled across artifacts
    for a in arts:
        its = V([a], path)
        got = {i.get(key) for i in its if isinstance(i, dict)} if key else set(its)
        miss += [f"{a.get('artifact_id')}:{r}" for r in sorted(set(required) - got)]
    return not miss, f"uncovered: {miss[:4]}" if miss else "ok"


@pred
def gate_passed(b, c, artifact, role, gate_id):
    pr = select(b, artifact)
    if not pr:
        return False, "missing artifact"
    chain, refs = c.get("chain", []), pr[0].get("evidence_refs", [])
    promo = [r for r in refs if r["role"] == role]
    if len(promo) != 1:
        return False, f"expected exactly one '{role}' ref"
    d = next((x for x in chain if x["artifact_id"] == promo[0]["artifact_id"]), None)
    if d is None or art_hash(d) != promo[0]["sha256"]:
        return False, "decision not in chain or hash mismatch"
    if d["gate_id"] != gate_id or d["decision"] != "pass":
        return False, f"not a passing {gate_id} decision"
    probs = []
    for r in refs:
        g = ROLE_GATE.get(r["role"])
        if g and not any({"artifact_id": r["artifact_id"], "sha256": r["sha256"]} in
                         [{"artifact_id": e["artifact_id"], "sha256": e["sha256"]} for e in x["bundle"]]
                         for x in chain if x["gate_id"] == g and x["decision"] == "pass"):
            probs.append(f"{r['role']} evidence not covered by a passing {g}")
    return not probs, "; ".join(probs[:3]) or "ok"


@pred
def human_approval_valid(b, c, subject, approval_type):
    subj = select(b, subject)
    if not subj:
        return False, "missing subject"
    ref = {"artifact_id": subj[0]["artifact_id"], "sha256": art_hash(subj[0])}
    now = parse_ts(c["now"]) if c.get("now") else None
    for a in select(b, "human_approval"):
        if (a.get("approval_type") == approval_type and a.get("decision") == "approved" and a.get("subject") == ref
                and str(a.get("approver_id", "")).startswith("human:") and c["domain"] in a.get("domains", [])
                and now is not None and parse_ts(a["expires_at"]) > now and verify_human(a)):
            return True, f"valid approval {a['artifact_id']}"
    return False, "no valid, unexpired, human-signed approval bound to this exact artifact hash"


@pred
def replay_matches(b, c, artifact, manifest):
    r, m = select(b, artifact), select(b, manifest)
    if not r or not m:
        return False, "missing artifact"
    if c.get("replay") is None:
        return False, "no independent replayer available (fail closed)"
    rep, bad = c["replay"](m[0], r[0]), []
    for x in r[0]["results"]:
        got = (rep.get("results") or {}).get(x["result_id"])
        if got is None:
            bad.append(f"{x['result_id']}: not replayed")
            continue
        bad += [f"{x['result_id']}.{k}" for k, v in x["metrics"].items() if k not in got or abs(got[k] - v) > 1e-9]
    gp = rep.get("paper_trade") or {}
    bad += [f"paper_trade.{k}" for k, v in r[0]["paper_trade"]["metrics"].items() if k not in gp or abs(gp[k] - v) > 1e-9]
    return not bad, f"replay differs: {bad[:4]}" if bad else "ok"


@pred
def integrity_reproduced(b, c, artifact, manifest):
    """R3 re-executes R2's static and dynamic tests itself; every category status in R2's report must equal the re-run."""
    reps, man = select(b, artifact), select(b, manifest)
    if not reps or not man:
        return False, "missing artifact"
    fn = c.get("integrity_replay")
    if fn is None:
        return False, "no independent integrity replayer available (fail closed)"
    bad = []
    for r in reps:
        got, claimed = fn(man[0], r["stage"]), {x["category"]: x["status"] for x in r["checks"]}
        bad += [f"{r['stage']}:{k}" for k in sorted(set(got) | set(claimed)) if got.get(k) != claimed.get(k)]
    return not bad, f"report differs from independent re-run: {bad[:4]}" if bad else "ok"


@pred
def trial_count_matches(b, c, artifact, manifest, hypothesis):
    """The sandbox's own log of trials must equal the reported count, within the pre-registered maximum and the plan."""
    r, m, h = select(b, artifact), select(b, manifest), select(b, hypothesis)
    if not (r and m and h):
        return False, "missing artifact"
    logged = c.get("sandbox_trials")
    if logged is None:
        return False, "no sandbox trial log available (fail closed)"
    rep, plan, cap = r[0]["n_trials_executed"], m[0]["multiple_testing"]["n_trials"], h[0]["max_trials"]
    ok = logged == rep <= cap and plan >= rep
    return ok, "ok" if ok else f"sandbox logged {logged}, reported {rep}, planned {plan}, pre-registered max {cap}"


@pred
def count_covers(b, c, artifact, path, targets):
    """A self-reported count must cover every item in scope (an empty attestation cannot pass)."""
    arts = select(b, artifact)
    if not arts:
        return False, "missing artifact"
    need = 0
    for t in targets:
        tg = select(b, t["artifact"])
        if not tg:
            return False, f"scope artifact {t['artifact']} missing"
        need += len(V(tg, t["path"]))
    got = V(arts[:1], path)
    ok = bool(got) and got[0] >= need > 0
    return ok, "ok" if ok else f"reported {got[:1]} < {need} items in scope"


# ------------------------------------------------------------------ engine
def run_checks(gate_id, bundle, ctx):
    """Evaluate every registered check of a gate. Never raises; never skips a check."""
    m, out = load_manifest(), []
    hashes = ctx.get("hashes") or {}
    tampered = [a.get("artifact_id") for a in bundle if a.get("artifact_id") in hashes
                and hashes[a["artifact_id"]] != art_hash(a)]
    for cid, ch in m["checks"].items():
        if ch["g"] != gate_id:
            continue
        if tampered:
            status, detail = "error", f"bundle differs from store (substitution): {tampered[:2]}"
        else:
            try:
                ok, detail = PRED[ch["c"]](bundle, ctx, **ch["a"])
                status = "pass" if ok else "fail"
            except Exception as e:  # fail closed
                status, detail = "error", f"{type(e).__name__}: {str(e)[:80]}"
        out.append({"check_id": cid, "predicate": ch["c"], "status": status, "detail": str(detail)[:200]})
    return out


def decide(gate_id, bundle, ctx, signer, head, sequence, at, run_id):
    """Build a hash-chained gate_decision. Only the gate's owner may sign (R3 signs the pre-check of HUMAN gates)."""
    owner = load_manifest()["gates"][gate_id]["owner"]
    if not (signer == owner or (owner == "HUMAN" and signer == "R3")):
        raise PermissionError(f"{signer} may not sign {gate_id} (owner {owner})")
    ev = run_checks(gate_id, bundle, ctx)
    ids = [a for a in bundle if "artifact_id" in a]
    d = {"artifact_id": f"GD-{ctx['domain'][:3]}-{sequence:04d}-{gate_id}",     # domain in the id: ids stay unique across namespaces
          "artifact_type": "gate_decision", "domain": ctx["domain"],
         "run_id": run_id, "produced_by": signer, "created_at": at, "as_of": at,
         "inputs": [{"artifact_id": a["artifact_id"], "sha256": art_hash(a)} for a in ids],
         "gate_id": gate_id, "gate_owner": owner,
         "decision": "pass" if ev and all(e["status"] == "pass" for e in ev) else "fail", "evaluated": ev,
         "bundle": [{"artifact_id": a["artifact_id"], "sha256": art_hash(a), "slot": slot_of(a)} for a in ids],
         "sequence": sequence, "prev_hash": head, "evaluated_at": at}
    d["entry_hash"] = entry_hash(d)
    return d


def failed_checks(results):
    return [r["check_id"] for r in results if r["status"] != "pass"]
