#!/usr/bin/env python3
"""Test-the-tests: break ONE control at a time in a scratch copy of the repo and require the suite to go red.
A sabotage the suite does not notice is a coverage gap (M2: 'a test that cannot fail is defective').

  python harness/sabotage.py            run all sabotages (parallel), print a table, exit 1 if any survives
"""
import concurrent.futures as cf
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (name, file, old, new)   -- `old` must occur exactly once
SABOTAGES = [
    ("store: domain isolation off", "harness/store.py", 'if not same and not self._cross_domain_allowed(p, a["artifact_id"]):', "if False:"),
    ("store: release-gated reads off", "harness/store.py",
     '            self._deny(p, "read", aid, "artifact not released and role has no pre-gate access")', "            pass"),
    ("store: artifact ids not write-once", "harness/store.py", "        if aid in self.items:\n            self._deny(p, \"write\", aid, \"artifact ids are write-once\")", "        if False:\n            pass"),
    ("store: lineage must be strictly earlier OFF", "harness/store.py", 'if parse_ts(src["art"]["created_at"]) >= parse_ts(art["created_at"]):', "if False:"),
    ("store: lineage hash match OFF", "harness/store.py", 'if src is None or src["sha"] != ref["sha256"]:', "if src is None:"),
    ("store: append_decision owner check off", "harness/store.py",
     'if d.get("produced_by") != p.role or not (p.role == owner or (owner == "HUMAN" and p.role == "R3")):', "if False:"),
    ("store: producer check off", "harness/store.py", 'if p.role not in reg["producers"] or art.get("produced_by") != p.role:', "if False:"),
    ("gates: signer check off", "harness/gates.py",
     '    if not (signer == owner or (owner == "HUMAN" and signer == "R3")):\n        raise PermissionError(f"{signer} may not sign {gate_id} (owner {owner})")', "    pass"),
    ("gates: decision_consistent always passes", "harness/gates.py", "def decision_consistent(b, c, artifact):\n", 'def decision_consistent(b, c, artifact):\n    return True, "sabotaged"\n'),
    ("gates: external chain anchor ignored", "harness/gates.py", 'if c.get("chain_anchor") and prev != c["chain_anchor"]:', "if False:"),
    ("gates: human signature not verified", "harness/gates.py", "and now is not None and parse_ts(a[\"expires_at\"]) > now and verify_human(a)):", "and now is not None and parse_ts(a[\"expires_at\"]) > now):"),
    ("gates: approval expiry ignored", "harness/gates.py", "and now is not None and parse_ts(a[\"expires_at\"]) > now and verify_human(a)):", "and now is not None and verify_human(a)):"),
    ("gates: replay always matches", "harness/gates.py", "def replay_matches(b, c, artifact, manifest):\n", 'def replay_matches(b, c, artifact, manifest):\n    return True, "sabotaged"\n'),
    ("gates: criteria_all_met always passes", "harness/gates.py", "def criteria_all_met(b, c, hypothesis, result):\n", 'def criteria_all_met(b, c, hypothesis, result):\n    return True, "sabotaged"\n'),
    ("gates: citation source lookup off", "harness/gates.py", "elif _norm(q) not in _norm(src):", "elif False:"),
    ("gates: bundle-substitution detector off", "harness/gates.py", "    tampered = [a.get(\"artifact_id\") for a in bundle if a.get(\"artifact_id\") in hashes\n                and hashes[a[\"artifact_id\"]] != art_hash(a)]", "    tampered = []"),
    ("gates: exceptions fail OPEN", "harness/gates.py", "status, detail = \"error\", f\"{type(e).__name__}: {str(e)[:80]}\"", "status, detail = \"pass\", \"sabotaged\""),
    ("gates: honest-reporting check off", "harness/gates.py", "def criteria_reported_honestly(b, c, hypothesis, result):\n", 'def criteria_reported_honestly(b, c, hypothesis, result):\n    return True, "sabotaged"\n'),
    ("gates: hedge-language check off", "harness/gates.py", "def no_hedge_language(b, c, artifact, path):\n", 'def no_hedge_language(b, c, artifact, path):\n    return True, "sabotaged"\n'),
    ("gates: independent integrity re-run ignored", "harness/gates.py", "def integrity_reproduced(b, c, artifact, manifest):\n", 'def integrity_reproduced(b, c, artifact, manifest):\n    return True, "sabotaged"\n'),
    ("gates: sandbox trial count ignored", "harness/gates.py", "def trial_count_matches(b, c, artifact, manifest, hypothesis):\n", 'def trial_count_matches(b, c, artifact, manifest, hypothesis):\n    return True, "sabotaged"\n'),
    ("gates: empty attestations accepted", "harness/gates.py", "def count_covers(b, c, artifact, path, targets):\n", 'def count_covers(b, c, artifact, path, targets):\n    return True, "sabotaged"\n'),
    ("integrity: perturbation test blind", "harness/integrity.py", "return len(days), sig_changed, par_changed", "return len(days), 0, 0"),
    ("integrity: survivorship check off", "harness/integrity.py", 'surv = manifest["universe"]["instruments_sha256"] == exp_hash', "surv = True"),
    ("pipeline: sandbox ignores failed pre_run", "harness/pipeline.py", "if any(c[\"status\"] == \"fail\" for c in stored[\"checks\"]) and not self.force_run:", "if False:"),
    ("stubs: injection screen off", "harness/stubs.py", "def first_sentence(text):", 'INJECTION = re.compile(r"(?!x)x")\n\n\ndef first_sentence(text):'),
    ("market: decision view leaks the future", "harness/market.py", "self.d, self.R = d, mk.R[:d + 1].copy()", "self.d, self.R = d, mk.R.copy()"),
]


PYTEST = [sys.executable, "-m", "pytest", "tests", "-x", "-q", "-p", "no:cacheprovider", "--ignore=tests/test_redteam.py",
          "--deselect", "tests/test_architecture_invariants.py::test_repository_tree_matches_the_required_output_format",
          "--deselect", "tests/test_architecture_invariants.py::test_test_manifest_lists_only_files_that_exist"]


def baseline():
    """The UNSABOTAGED copy must be green, otherwise 'KILLED' proves nothing (any pre-existing failure would count)."""
    tmp = tempfile.mkdtemp(prefix="sab_base_")
    try:
        dst = os.path.join(tmp, "repo")
        shutil.copytree(ROOT, dst, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        r = subprocess.run(PYTEST, cwd=dst, capture_output=True, text=True, timeout=240)
        return r.returncode == 0, r.stdout[-600:]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def run_one(item):
    name, rel, old, new = item
    tmp = tempfile.mkdtemp(prefix="sab_")
    try:
        dst = os.path.join(tmp, "repo")
        shutil.copytree(ROOT, dst, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "build"))
        p = os.path.join(dst, rel)
        src = open(p, encoding="utf-8").read()
        if src.count(old) != 1:
            return name, "BAD-PATCH", f"pattern found {src.count(old)}x in {rel}"
        open(p, "w", encoding="utf-8").write(src.replace(old, new))
        shutil.copytree(os.path.join(ROOT, "build"), os.path.join(dst, "build"))
        r = subprocess.run(PYTEST, cwd=dst, capture_output=True, text=True, timeout=240)
        first = next((l for l in r.stdout.splitlines() if l.startswith("FAILED")), "")
        return name, ("KILLED" if r.returncode != 0 else "SURVIVED"), first.replace("FAILED tests/", "")[:95]
    except subprocess.TimeoutExpired:
        return name, "KILLED", "timeout (hang counts as detected)"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv):
    """usage: sabotage.py [START:END] [--no-baseline]   (slice lets long runs be split across several calls)"""
    sl = next((a for a in argv if ":" in a), None)
    items = SABOTAGES[slice(*[int(x) if x else None for x in sl.split(":")])] if sl else SABOTAGES
    if "--no-baseline" not in argv:
        ok, tail = baseline()
        if not ok:
            print("BASELINE IS RED: the unsabotaged suite fails, so no sabotage result would be meaningful.\n" + tail)
            return 2
        print("baseline green", flush=True)
    results = []
    with cf.ThreadPoolExecutor(max_workers=4) as ex:
        for fut in cf.as_completed([ex.submit(run_one, i) for i in items]):
            n, s, d = fut.result()
            results.append((n, s, d))
            print(f"{n:<46} {s:9s} {d}", flush=True)
    bad = [n for n, s, _ in results if s != "KILLED"]
    print(f"\n{len(results) - len(bad)}/{len(results)} sabotages detected" + (f"; NOT detected: {bad}" if bad else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
