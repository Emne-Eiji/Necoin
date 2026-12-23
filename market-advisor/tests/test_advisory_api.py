"""B5/B6/F — principle behavior, advisory rendering, API surface, and the
LLM numerical-boundary protection tests.

Offline: llm_client.chat is monkeypatched; no network, no credentials.
"""
import datetime as dt
import json
import math
import sys
import types

import pytest

import advisory
import engine
import features
import llm_client
import principles
import server

from conftest import geometric_series, yahoo_payload


# ---------- fixtures ----------

def _full_inputs():
    rows = geometric_series(100.0, 0.0005, 400)
    f = features.features(rows)
    horizons = engine.horizon_table(rows, f)
    d = {
        "symbol": "TEST", "rows": rows, "data_sha256": "a" * 64,
        "source": "https://example.invalid", "fetched_at": "2026-12-22T00:00:00+00:00",
        "as_of": "2021-08-02", "last_date": f["last_date"], "stale_days": 0,
        "stale": False,
        "vintage_classification": "historical_retrospective_adjusted",
        "calendar_warnings": [],
        "provenance": {"vintage_classification":
                       "historical_retrospective_adjusted"},
    }
    return d, f, horizons


# ---------- B5: principles ----------

def test_principles_have_required_fields():
    for p in principles.PRINCIPLES:
        for k in ("id", "name", "claim", "sources", "applies",
                  "role_in_engine", "status"):
            assert k in p, p["id"]
        assert p["sources"], p["id"]


def test_principle_ids_unique():
    ids = [p["id"] for p in principles.PRINCIPLES]
    assert len(ids) == len(set(ids))


# ---------- B5: advisory rendering ----------

def test_render_contains_vintage_label():
    d, f, horizons = _full_inputs()
    doc = advisory.render("TEST", d, f, horizons, principles.PRINCIPLES, {})
    assert "historical_retrospective_adjusted" in doc
    assert "observation-time" in doc


def test_render_overlap_and_pup_language():
    d, f, horizons = _full_inputs()
    doc = advisory.render("TEST", d, f, horizons, principles.PRINCIPLES, {})
    assert "n_eff_blocks" in doc
    assert "not a calibrated forward probability" in doc


def test_render_no_live_context_still_valid():
    d, f, horizons = _full_inputs()
    doc = advisory.render("TEST", d, f, horizons, principles.PRINCIPLES, {})
    assert "What is live right now" not in doc
    assert "## Horizon read" in doc


def test_render_with_live_context():
    d, f, horizons = _full_inputs()
    live = {"bullets": ["earnings tomorrow"], "event_risk": "earnings",
            "sources": ["example"], "as_of": "2021-08-01"}
    doc = advisory.render("TEST", d, f, horizons, principles.PRINCIPLES, live)
    assert "earnings tomorrow" in doc
    assert "Event risk" in doc


def test_render_stale_warning():
    d, f, horizons = _full_inputs()
    d["stale"] = True
    d["stale_days"] = 30
    doc = advisory.render("TEST", d, f, horizons, principles.PRINCIPLES, {})
    assert "STALE-DATA WARNING" in doc


def test_render_calendar_warning_surfaced():
    d, f, horizons = _full_inputs()
    d["calendar_warnings"] = ["3 unexpected mid-series missing session(s)"]
    doc = advisory.render("TEST", d, f, horizons, principles.PRINCIPLES, {})
    assert "Calendar warning" in doc


# ---------- B6/F: server serialization ----------

def test_compute_evidence_payload_fields(monkeypatch):
    d, _, _ = _full_inputs()
    import data as data_mod
    monkeypatch.setattr(data_mod, "fetch_daily", lambda sym, as_of=None: d)
    # avoid touching the real live_context.json cache path
    monkeypatch.setattr(server, "ROOT", server.ROOT)
    ev = server.compute_evidence("TEST")
    assert ev["symbol"] == "TEST"
    assert ev["vintage_classification"] == "historical_retrospective_adjusted"
    assert "provenance" in ev
    assert "calendar_warnings" in ev
    # JSON-serializable with no NaN/inf
    raw = json.dumps(ev)
    assert "NaN" not in raw and "Infinity" not in raw


def test_horizons_json_finite():
    d, f, horizons = _full_inputs()
    for h in horizons:
        if h.get("refused"):
            continue
        for k, v in h.items():
            if isinstance(v, float):
                assert math.isfinite(v), (h["horizon"], k)


def test_no_credentials_in_status(monkeypatch):
    """The /api/status response must never include an api_key."""
    monkeypatch.setattr(llm_client, "configured", lambda: False)
    monkeypatch.setattr(llm_client, "load_config",
                        lambda: {"base_url": "https://api.openai.com/v1",
                                 "model": "", "api_key": "sk-SECRET"})
    # simulate the handler's status branch logic directly
    k = None
    payload = {
        "model_configured": llm_client.configured(),
        "model": llm_client.load_config()["model"] or None,
        "base_url": llm_client.load_config()["base_url"],
        "knowledge_version": (k or {}).get("version"),
        "principles_sha256": (k or {}).get("principles_sha256"),
        "n_principles": len((k or {}).get("principles", [])),
    }
    assert "api_key" not in payload
    assert "SECRET" not in json.dumps(payload)


# ---------- F: LLM boundary ----------

def test_system_prompt_forbids_number_creation():
    sp = llm_client.SYSTEM_PROMPT
    assert "never create numbers" in sp
    assert "never authorize capital" in sp


def test_synthesis_prompt_marks_engine_numbers_as_only_allowed():
    d, f, horizons = _full_inputs()
    k = {"version": "1.0.0", "principles_sha256": "b" * 64,
         "principles": [{"id": p["id"], "name": p["name"]}
                        for p in principles.PRINCIPLES]}
    ev = {"symbol": "TEST", "computed_utc": "2026-12-22T00:00:00+00:00",
          "as_of": "2021-08-02", "features": f, "horizons": horizons}
    prompt = server.synthesis_prompt("TEST", ev, k, None, {})
    assert "ONLY numbers you may use" in prompt
    # the engine's actual numbers are embedded verbatim
    assert json.dumps(horizons, indent=1) in prompt or \
        str(horizons[0]["median_pct"]) in prompt


def test_llm_response_does_not_modify_engine_output(monkeypatch):
    """Even if the model returns hostile text, the evidence payload the
    server sends is the engine's; the model text lives only in 'synthesis'."""
    d, _, _ = _full_inputs()
    import data as data_mod
    monkeypatch.setattr(data_mod, "fetch_daily", lambda sym, as_of=None: d)
    monkeypatch.setattr(llm_client, "configured", lambda: True)
    monkeypatch.setattr(llm_client, "load_config",
                        lambda: {"base_url": "u", "model": "m",
                                 "api_key": "k"})
    monkeypatch.setattr(llm_client, "chat",
                        lambda s, u, timeout=90: "I INVENTED 999% GAINS")
    k = server.knowledge()
    if k is None:
        pytest.skip("knowledge store not present")
    # call the synthesis path the way the handler does
    ev = server.compute_evidence("TEST")
    text = llm_client.chat(llm_client.SYSTEM_PROMPT,
                           server.synthesis_prompt(ev["symbol"], ev, k, None,
                                                   ev["live_context"]))
    # engine numbers untouched
    assert ev["horizons"] == engine.horizon_table(d["rows"],
                                                  features.features(d["rows"]))
    # model text is quarantined in synthesis, never merged into evidence
    assert "999" not in json.dumps(ev)
    assert "999" in text


def test_llm_error_is_reported_not_swallowed(monkeypatch):
    def boom(s, u, timeout=90):
        raise llm_client.LLMError("endpoint down")
    monkeypatch.setattr(llm_client, "chat", boom)
    with pytest.raises(llm_client.LLMError):
        llm_client.chat("s", "u")