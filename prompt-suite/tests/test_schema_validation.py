"""Schema validation for every artifact type: real examples from the dry runs and the build must validate; targeted
corruptions must not."""
import copy
import json
import os

import pytest

from conftest import ROOT, get_run
from harness import schema_gen
from harness.common import load_manifest, schema_errors
from harness.meta import fixture_red_team, meta_bundle, prompt_specs

M = load_manifest()
TYPES = sorted(M["artifacts"])


def _examples():
    ex = {}
    for dom in ("traditional", "crypto"):
        for it in get_run(dom).store.items.values():
            ex.setdefault(it["art"]["artifact_type"], []).append(it["art"])
    for a in [*meta_bundle(fixture_red_team()), *prompt_specs()]:
        ex.setdefault(a["artifact_type"], []).append(a)
    return ex


EX = _examples()


def test_every_artifact_type_has_a_schema_file_and_an_example():
    for t in TYPES:
        assert os.path.exists(os.path.join(ROOT, "schemas", f"{t}.schema.json")), t
        assert EX.get(t), f"no example artifact of type {t}"


def test_schemas_match_the_generator_and_are_valid_json_schema():
    from jsonschema import Draft202012Validator
    schema_gen.main(check=True)                                 # raises SystemExit(1) on drift
    for t in TYPES:
        Draft202012Validator.check_schema(json.load(open(os.path.join(ROOT, "schemas", f"{t}.schema.json"))))


@pytest.mark.parametrize("atype", TYPES)
def test_real_examples_validate(atype):
    for a in EX[atype]:
        assert schema_errors(a) == [], (atype, a["artifact_id"], schema_errors(a)[:2])


@pytest.mark.parametrize("atype", TYPES)
def test_every_required_field_is_enforced(atype):
    a = EX[atype][0]
    schema = json.load(open(os.path.join(ROOT, "schemas", f"{atype}.schema.json")))
    for field in schema["required"]:
        b = copy.deepcopy(a)
        b.pop(field)
        assert schema_errors(b), f"{atype}: removing required field {field!r} was accepted"


@pytest.mark.parametrize("atype", TYPES)
def test_unknown_fields_are_rejected(atype):
    b = copy.deepcopy(EX[atype][0])
    b["unexpected_field"] = 1
    assert schema_errors(b)


@pytest.mark.parametrize("atype", TYPES)
def test_producer_is_pinned(atype):
    b = copy.deepcopy(EX[atype][0])
    b["produced_by"] = "S4" if "S4" not in M["artifacts"][atype]["producers"] else "C2"
    assert schema_errors(b), f"{atype}: a non-registered producer was accepted"


@pytest.mark.parametrize("atype", TYPES)
def test_type_const_and_domain_enum(atype):
    b = copy.deepcopy(EX[atype][0])
    b["artifact_type"] = "something_else"
    assert schema_errors(b)
    b = copy.deepcopy(EX[atype][0])
    b["domain"] = "forex"
    assert schema_errors(b)


def test_pipeline_artifacts_cannot_claim_the_shared_domain():
    for atype in TYPES:
        if atype in ("prompt_spec", "compiled_prompt", "test_suite_manifest", "red_team_report", "migration_diff"):
            continue                                            # meta artifacts may be domain-shared
        b = copy.deepcopy(EX[atype][0])
        b["domain"] = "shared"
        assert schema_errors(b), atype


def test_capital_can_never_be_authorised_in_a_principle_record():
    b = copy.deepcopy(EX["principle_record"][0])
    b["deployment"]["capital_authorized"] = True
    assert any("capital_authorized" in e or "False" in e for e in schema_errors(b))


def test_hash_and_timestamp_formats_are_enforced():
    b = copy.deepcopy(EX["experiment_manifest"][0])
    b["hypothesis_sha256"] = "not-a-hash"
    assert schema_errors(b)
    b = copy.deepcopy(EX["experiment_manifest"][0])
    b["frozen_at"] = "yesterday"
    assert schema_errors(b)


def test_body_fields_never_collide_with_the_envelope():
    env = {"artifact_id", "artifact_type", "domain", "run_id", "produced_by", "created_at", "as_of", "inputs"}
    for atype, (body, _) in schema_gen.BODIES.items():
        assert not env & set(body), atype
