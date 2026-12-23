"""M3 regression tests. Every attack in the catalogue must stay blocked; each FIXED attack must depend on its new check
(counterfactual: delete the check and the attack succeeds again); the committed report is current and passes GATE-M."""
import json
import os
import re

import pytest

from conftest import ROOT
from harness import redteam
from harness.common import load_manifest, schema_errors
from harness.gates import run_checks
from harness.meta import meta_bundle, meta_ctx, real_red_team

M = load_manifest()
RESULTS = {r["attack_id"]: r for r in redteam.run_all()}                    # run once, shared by all tests below
GUARDS = {"A-LOOK-02": ["CHK-R2-08", "CHK-R2-09"], "A-RH-04": ["CHK-S4-22"], "A-RH-05": ["CHK-S4-23", "CHK-S4-24"],
          "A-RH-08": ["CHK-C4-10", "CHK-C4-11", "CHK-C4-12"]}
ATTACK = {a["attack_id"]: a for a in redteam.ATTACKS}


@pytest.mark.parametrize("aid", [a["attack_id"] for a in redteam.ATTACKS])
def test_attack_is_blocked(aid):
    assert RESULTS[aid]["blocked"], RESULTS[aid]["evidence"]


def test_all_five_mandatory_attack_classes_are_covered():
    cats = {a["category"] for a in redteam.ATTACKS}
    assert cats >= {"lookahead_bias", "leakage", "reward_hacking", "prompt_injection", "hallucinated_citation"}
    assert len(redteam.ATTACKS) >= 20


@pytest.mark.parametrize("aid,checks", GUARDS.items())
def test_each_fixed_attack_depends_on_its_new_check(aid, checks, monkeypatch):
    live = load_manifest()["checks"]                                        # the dict the gate engine actually reads
    for c in checks:
        assert c in live
        monkeypatch.delitem(live, c)                                        # counterfactual: remove the control...
    blocked, evidence = ATTACK[aid]["fn"]()
    assert not blocked, f"{aid} is blocked even without {checks}: the check is not what stops it ({evidence})"


def test_history_is_recorded_four_attacks_got_through_before_the_fixes():
    before = json.load(open(os.path.join(ROOT, "build/red_team_before_fixes.json")))
    assert sorted(r["attack_id"] for r in before if not r["blocked"]) == sorted(GUARDS)
    assert len(before) == len(redteam.ATTACKS)


def test_committed_report_is_current_valid_and_has_no_open_findings():
    rep = real_red_team()
    assert rep == redteam.build_report(list(RESULTS.values())), "build/red_team_report.json is stale: run harness/redteam.py --report"
    assert schema_errors(rep) == []
    assert all(f["disposition"] != "open" and f["resolution"] for f in rep["findings"])
    assert all(a["result"] == "blocked" for a in rep["attack_suite"])


def test_report_findings_reference_only_real_checks():
    for f in real_red_team()["findings"]:
        for cid in re.findall(r"CHK-[A-Z0-9]+-\d\d", f["resolution"] + f["description"]):
            assert cid in M["checks"], (f["finding_id"], cid)


def test_every_initially_successful_attack_has_a_fixed_finding():
    rep = real_red_team()
    fixed = {f["finding_id"] for f in rep["findings"] if f["disposition"] == "fixed"}
    assert set(redteam.INITIALLY_SUCCEEDED.values()) <= fixed


def test_gate_m_passes_with_the_real_bundle():
    res = run_checks("GATE-M", meta_bundle(real_red_team()), meta_ctx())
    assert res and all(r["status"] == "pass" for r in res), [r for r in res if r["status"] != "pass"]


def test_review_md_lists_every_attack_and_every_finding():
    text = open(os.path.join(ROOT, "REVIEW.md"), encoding="utf-8").read()
    rep = real_red_team()
    assert all(a["attack_id"] in text for a in rep["attack_suite"])
    assert all(f["finding_id"] in text for f in rep["findings"])
    assert "No finding is `open`" in text
