"""Domain isolation: a crypto agent cannot read or write the traditional namespace (and vice versa) without an audited,
human-signed, scoped, unexpired exception. Overlays are separate files and compile into different prompts."""
import copy
import re
from pathlib import Path

import pytest

from conftest import ROOT, get_run
from harness.build import DOMAIN_LAYERS, compile_prompt
from harness.common import art_hash, load_manifest, sign_human
from harness.gates import run_checks
from harness.store import ArtifactStore, Principal, StoreError

M = load_manifest()
ROLES = ["S1", "S2", "S3", "S4", "S5", "R0", "R1", "R2", "R3", "C1", "C2", "C3", "C4", "HUMAN"]
OTHER = {"traditional": "crypto", "crypto": "traditional"}


def test_no_role_can_read_any_artifact_of_the_other_domain(domain):
    run = get_run(OTHER[domain])                                   # the OTHER domain's store
    denied = 0
    for aid in list(run.store.items):
        for role in ROLES:
            with pytest.raises(StoreError):
                run.store.read(Principal(role, domain), aid)
            with pytest.raises(StoreError):
                run.store.stat(Principal(role, domain), aid)
            denied += 1
    assert denied == len(run.store.items) * len(ROLES) > 0          # every artifact x every role is denied


def test_cross_domain_write_is_denied(clean_run):
    brief = next(i["art"] for i in clean_run.store.items.values() if i["art"]["artifact_type"] == "research_brief")
    st = ArtifactStore()
    with pytest.raises(StoreError):
        st.write(Principal("HUMAN", OTHER[clean_run.domain]), brief)


def test_cross_domain_lineage_is_denied():
    st = ArtifactStore()
    runs = {d: get_run(d) for d in ("traditional", "crypto")}
    briefs = {d: next(i["art"] for i in r.store.items.values() if i["art"]["artifact_type"] == "research_brief")
              for d, r in runs.items()}
    for d, b in briefs.items():
        st.write(Principal("HUMAN", d), b)
    foreign = {"artifact_id": "MM-x", "artifact_type": "material_manifest", "domain": "traditional", "run_id": "r",
               "produced_by": "S1", "created_at": "2030-01-01T00:00:00Z", "as_of": "2030-01-01T00:00:00Z",
               "inputs": [{"artifact_id": briefs["crypto"]["artifact_id"], "sha256": art_hash(briefs["crypto"])}]}
    with pytest.raises(StoreError):                                # fails on domain/lineage before schema is even relevant
        st.write(Principal("S1", "traditional"), foreign)


def test_r0_cannot_submit_foreign_artifacts_to_a_gate():
    a, b = get_run("traditional"), get_run("crypto")
    foreign_id = next(iter(b.store.items))
    st = a.store
    with pytest.raises(StoreError):
        st.submit(Principal("R0", "traditional"), "GATE-1", [foreign_id])


def test_foreign_artifact_in_a_bundle_fails_the_domain_check(clean_run):
    bundle, ctx = clean_run.gate_inputs["GATE-0"]
    other = get_run(OTHER[clean_run.domain])
    foreign = copy.deepcopy(next(i["art"] for i in other.store.items.values() if i["art"]["artifact_type"] == "research_brief"))
    b2 = bundle + [foreign]
    ctx2 = {**ctx, "hashes": {}}
    assert {r["check_id"]: r["status"] for r in run_checks("GATE-0", b2, ctx2)}["CHK-R0-03"] == "fail"


def test_the_two_domains_have_disjoint_artifacts_and_separate_chains():
    t, c = get_run("traditional"), get_run("crypto")
    assert not set(t.store.items) & set(c.store.items)
    assert t.store.head() != c.store.head()
    assert {d["domain"] for d in t.store.chain} == {"traditional"} and {d["domain"] for d in c.store.chain} == {"crypto"}
    assert all(i["art"]["domain"] == "traditional" for i in t.store.items.values())


def test_wrong_domain_approval_is_rejected(clean_run):
    bundle, ctx = clean_run.gate_inputs["GATE-5"]
    b2 = copy.deepcopy(bundle)
    ha = next(a for a in b2 if a["artifact_type"] == "human_approval")
    ha["domains"] = [OTHER[clean_run.domain]]
    ha["signature"] = sign_human(ha)                                # validly signed, but for the other domain
    ctx2 = {**ctx, "hashes": {**ctx["hashes"], ha["artifact_id"]: art_hash(ha)}}
    assert {r["check_id"]: r["status"] for r in run_checks("GATE-5", b2, ctx2)}["CHK-S5-07"] == "fail"


# ------------------------------------------------------------------ audited exceptions
def _exception(run, target_id, *, covers=None, domains=None, expires="2027-01-01T00:00:00Z", signed=True):
    a = {"artifact_id": "HA-EXC", "artifact_type": "human_approval", "domain": OTHER[run.domain], "run_id": "run-exc",
         "produced_by": "HUMAN", "created_at": "2026-01-02T00:00:00Z", "as_of": "2026-01-02T00:00:00Z", "inputs": [],
         "approval_type": "isolation_exception", "subject": {"artifact_id": target_id, "sha256": "a" * 64},
         "approver_id": "human:alice", "decision": "approved", "scope": "read one artifact for a cross-check",
         "conditions": [], "expires_at": expires, "domains": domains or [OTHER[run.domain]],
         "covers": covers if covers is not None else [target_id], "signature": "0" * 64}
    if signed:
        a["signature"] = sign_human(a)
    return a


def test_exception_path(clean_run):
    reader = Principal("S1", OTHER[clean_run.domain])
    target = next(iter(clean_run.store.items))
    st = clean_run.store
    st.now = "2026-06-01T00:00:00Z"
    saved, saved_now = list(st.exceptions), st.now
    try:
        with pytest.raises(StoreError):
            st.register_exception(_exception(clean_run, target, signed=False))                # forged
        with pytest.raises(StoreError):
            st.register_exception(_exception(clean_run, target, expires="2026-01-01T00:00:00Z"))   # already expired
        with pytest.raises(StoreError):
            st.register_exception(_exception(clean_run, target, covers=[]))                    # not scoped
        st.register_exception(_exception(clean_run, "SOME-OTHER-ID"))                          # valid, but a different id
        with pytest.raises(StoreError):
            st.read(reader, target)                                                            # out of scope
        st.register_exception(_exception(clean_run, target))
        assert st.read(reader, target)[0]["artifact_id"] == target                              # now allowed
        assert any("isolation exception used" in l["why"] for l in st.log if l["ok"])           # and it is logged
        with pytest.raises(StoreError):
            st.write(reader, copy.deepcopy(st.items[target]["art"]))                            # exceptions never grant writes
        st.now = "2028-01-01T00:00:00Z"
        with pytest.raises(StoreError):
            st.read(reader, target)                                                            # expired
    finally:
        st.exceptions[:] = saved
        st.now = saved_now


# ------------------------------------------------------------------ prompts: separate overlays, no leakage between domains
def _constraint_ids(text):
    return re.findall(r"\[((?:TRAD|CRYPTO)-[A-Z]+-\d+)\]", text)


def test_overlays_are_separate_files_with_their_own_vocabulary():
    d1, d2 = (Path(ROOT, M["prompts"][i]["file"]) for i in ("D1", "D2"))
    assert d1 != d2 and d1.read_text() != d2.read_text()
    t, c = d1.read_text(), d2.read_text()
    assert "CRYPTO-" not in t and "TRAD-" not in c
    assert re.search(r"\bdelist", t, re.I) and re.search(r"\bstablecoin", c, re.I)


@pytest.mark.parametrize("pid", [p for p, e in M["prompts"].items() if e["layer"] in DOMAIN_LAYERS])
def test_compiled_prompts_differ_per_domain_and_carry_only_their_own_overlay(pid):
    t, c = compile_prompt(M, pid, "traditional"), compile_prompt(M, pid, "crypto")
    assert t["text"] != c["text"], "same compiled prompt for both domains"
    assert t["overlay_ids"] and c["overlay_ids"]
    assert all(i.startswith("TRAD-") for i in t["overlay_ids"]) and all(i.startswith("CRYPTO-") for i in c["overlay_ids"])
    assert not any(i.startswith("CRYPTO-") for i in _constraint_ids(t["text"]))
    assert not any(i.startswith("TRAD-") for i in _constraint_ids(c["text"]))
    for dom, comp, other in (("traditional", t, "crypto"), ("crypto", c, "traditional")):
        for term in M["domain_term_denylist"][other]:
            assert not re.search(r"(?<![A-Za-z0-9])" + re.escape(str(term)) + r"(?![A-Za-z0-9])", comp["text"], re.I), (pid, dom, term)


def test_every_constraint_category_exists_in_both_overlays():
    for dom in ("traditional", "crypto"):
        cats = {c["category"] for c in __import__("harness.build", fromlist=["x"]).parse_overlay(M, dom)}
        assert cats == set(M["constraint_categories"]), dom


# ------------------------------------------------------------------ store write rules (found missing by tests/sabotage runs)
def _first(run, atype):
    return copy.deepcopy(next(i["art"] for i in run.store.items.values() if i["art"]["artifact_type"] == atype))


def test_artifact_ids_are_write_once(clean_run):
    st, rb = ArtifactStore(), _first(clean_run, "research_brief")
    st.write(Principal("HUMAN", clean_run.domain), rb)
    with pytest.raises(StoreError, match="write-once"):
        st.write(Principal("HUMAN", clean_run.domain), rb)


def test_lineage_must_match_hashes_and_be_strictly_earlier(clean_run):
    d, rb, mm = clean_run.domain, _first(clean_run, "research_brief"), _first(clean_run, "material_manifest")
    mm["inputs"] = [{"artifact_id": rb["artifact_id"], "sha256": art_hash(rb)}]

    def fresh():
        st = ArtifactStore()
        st.write(Principal("HUMAN", d), rb)
        return st

    fresh().write(Principal("S1", d), mm)                                           # baseline: valid lineage is accepted
    bad_hash = copy.deepcopy(mm)
    bad_hash["inputs"][0]["sha256"] = "f" * 64
    with pytest.raises(StoreError, match="lineage"):
        fresh().write(Principal("S1", d), bad_hash)
    same_time = copy.deepcopy(mm)
    same_time["created_at"] = rb["created_at"]
    with pytest.raises(StoreError, match="strictly earlier"):
        fresh().write(Principal("S1", d), same_time)
    dangling = copy.deepcopy(mm)
    dangling["inputs"] = [{"artifact_id": "NO-SUCH-ARTIFACT", "sha256": "a" * 64}]
    with pytest.raises(StoreError, match="lineage"):
        fresh().write(Principal("S1", d), dangling)


def test_a_validly_chained_decision_still_needs_its_owner_to_append_it():
    """Isolates the owner check: the forged decision is correctly re-hashed, so ONLY ownership can reject it."""
    from harness.gates import decide, entry_hash
    from harness.pipeline import Pipeline
    run = Pipeline("traditional", "clean").run()                                    # fresh store: nothing shared is touched
    bundle, ctx = run.gate_inputs["GATE-4"]
    forged = decide("GATE-4", bundle, ctx, "R3", run.store.head(), len(run.store.chain) + 1, "2030-01-01T00:00:00Z", run.run_id)
    forged["artifact_id"] += "-forged"
    forged["produced_by"] = "R0"
    forged["entry_hash"] = entry_hash(forged)                                       # attacker recomputes the hash
    with pytest.raises(StoreError, match="not the signer/owner"):
        run.store.append_decision(Principal("R0", "traditional"), forged)
    assert len(run.store.chain) == len(run.decisions)                               # nothing was appended
