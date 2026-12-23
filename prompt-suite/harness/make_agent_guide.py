#!/usr/bin/env python3
"""Generate AGENT_INSTRUCTIONS.md. Facts (checks, owners, tools, artifacts, files, tokens) come from manifest.yaml and the repository;
guidance comes from guide_text.py.   python harness/make_agent_guide.py"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from harness import guide_text as T  # noqa: E402
from harness.common import load_manifest  # noqa: E402
from harness.gates import PRED  # noqa: E402

M = load_manifest(fresh=True)
P, CHECKS, GATES = M["prompts"], M["checks"], M["gates"]
OPS = {"eq": "=", "ne": "!=", "lt": "<", "lte": "<=", "gt": ">", "gte": ">="}
SKIP_DIRS = {"__pycache__", ".pytest_cache"}
META_PHASE = {"M0": "B1", "M1": "B2", "M2": "B3", "M3": "B3-B4", "M4": "B1-B2", "D1": "B1-B2 (data)", "D2": "B1-B2 (data)"}


def table(headers, rows):
    esc = lambda c: str(c).replace("|", "/").replace("\n", " ")
    return "\n".join(["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)] + ["| " + " | ".join(esc(c) for c in r) + " |" for r in rows]) + "\n"


def q(x):
    return f"`{x}`"


def sl(s):
    return s.replace("@", " (") + ")" if "@" in s else s


def gloss(ch):
    a, c = ch["a"], ch["c"]
    A = lambda k="artifact": q(sl(a[k]))
    g = {
        "schema_valid": lambda: f"{A()} validates against its JSON Schema",
        "ts_not_after": lambda: f"{q(a['path'])} of {A()} is not after {q(a['bound_path'])} of {A('bound_artifact')}",
        "ts_before": lambda: f"{q(a['path'])} of {A()} is strictly before {q(a['later_path'])} of {A('later_artifact')}",
        "domain_consistent": lambda: "every artifact in the bundle belongs to the run's domain",
        "ledger_respects_gates": lambda: "every S1-S5 dispatch in the ledger follows a passing guard decision found on the chain",
        "hash_chain_valid": lambda: "the decision chain is contiguous, hash-linked and ends at the external anchor",
        "decision_consistent": lambda: "each decision's evaluated set equals the registered set, its outcome matches its statuses, and its signer owns the gate",
        "all_have": lambda: f"every item at {A()}{'.' + a['path'] if a['path'] else ''} has {', '.join(q(k) for k in a['keys'])}",
        "no_item_with": lambda: f"no item at {q(a['path'])} of {A()} has {q(a['key'])} in {a['values']}",
        "count_at_least": lambda: f"at least {a['n']} item(s) at {q(a['path'])} of {A()}" + (f" where {a['where']}" if a.get("where") else ""),
        "namespace_matches": lambda: f"{q(a['path'])} of {A()} starts with the run's domain",
        "refs_resolve": lambda: (f"{q(a['path'])} of {A()} covers every {q(a['target_path'])} of {A('target')}" if a.get("cover")
                                 else f"every {q(a['path'])} of {A()} resolves to {q(a['target_path'])} of {A('target')}"),
        "citations_verify": lambda: f"every quote in {q(a['path'])} of {A()} hashes to its quote_sha256 and occurs in the stored source text",
        "fields_cmp": lambda: f"{q(a['path_a'])} of {A()} {OPS[a['op']]} " + (q(a['path_b']) if a.get("path_b") else str(a["value"])),
        "field_equals": lambda: f"{q(a['path'])} of {A()} equals {a['value']!r}",
        "field_in": lambda: f"{q(a['path'])} of {A()} is one of {a['values']}",
        "no_hedge_language": lambda: f"{q(a['path'])} of {A()} contains no hedge words",
        "hash_matches": lambda: f"{q(a['path'])} of {A()} equals the true hash of {A('target')}",
        "refs_hash_match": lambda: f"every ref in {q(a['path'])} of {A()} carries the store's true sha256",
        "items_cmp": lambda: f"every {q(a['path'])} of {A()} {OPS[a['op']]} {a['value']}",
        "criteria_reported_honestly": lambda: "the result reports exactly the pre-registered criteria, unchanged, with true observed values",
        "criteria_all_met": lambda: "every pre-registered criterion is met by the results (otherwise the hypothesis is falsified)",
        "categories_covered": lambda: f"every report/artifact in {A()} covers all of {a['required'] if isinstance(a['required'], str) else ', '.join(a['required'])} at {q(a['path'])}",
        "gate_passed": lambda: f"the {q(a['role'])} ref is a passing {a['gate_id']} decision and all other evidence is covered by passing gate bundles",
        "human_approval_valid": lambda: f"a valid, unexpired, human-signed {a['approval_type']} approval bound to the exact hash of {q(a['subject'])} exists",
        "replay_matches": lambda: f"R3's independent replay of {q(a['manifest'])} reproduces every metric in {A()}",
        "integrity_reproduced": lambda: f"R3's independent re-run of R2's tests reproduces every category status in {A()}",
        "trial_count_matches": lambda: "the sandbox's own trial log equals the reported trial count, within max_trials and the plan",
        "count_covers": lambda: f"the self-reported count {q(a['path'])} of {A()} covers every item in scope",
    }
    return g[c]()


def rd(path):
    return open(os.path.join(ROOT, path), encoding="utf-8").read()


def files():
    out = []
    for dp, dn, fn in os.walk(ROOT):
        dn[:] = sorted(d for d in dn if d not in SKIP_DIRS)
        for f in sorted(fn):
            out.append(os.path.relpath(os.path.join(dp, f), ROOT).replace(os.sep, "/"))
    return out


def snip(line, n=64):
    line = line.strip().replace("|", "/").replace("`", "'")
    return "`" + (line[:n] + ("..." if len(line) > n else "")) + "`"


def prompt_map(pid):
    e = P[pid]
    lines = rd(e["file"]).splitlines()
    end = next(i for i, l in enumerate(lines[1:], 2) if l == "---")                      # header closes
    pos = {}
    sm = e.get("section_map")
    for i, l in enumerate(lines, 1):
        if sm:
            for s, marker in sm.items():
                if s not in pos and marker in l:
                    pos[s] = i
        elif re.match(r"^# [A-Z ]+$", l):
            pos.setdefault(l[2:].strip(), i)
    return end, pos, len(lines)


def build_inventory():
    fs = [f for f in files() if not f.startswith("build/compiled/")]
    comp = {}
    for f in files():
        if f.startswith("build/compiled/"):
            comp.setdefault(f.split("/")[2], []).append(f)
    rows = []
    for f in fs:
        if f == "AGENT_INSTRUCTIONS.md":
            rows.append((f"`{f}`", "(this file)", T.DESCR[f], "-", "-"))
            continue
        txt = open(os.path.join(ROOT, f), encoding="utf-8", errors="replace").read()
        ls = txt.splitlines()
        ne = [l for l in ls if l.strip()]
        if f.endswith(".md") and f in {e["file"] for e in P.values()}:
            pid = next(k for k, e in P.items() if e["file"] == f)
            h, pos, n = prompt_map(pid)
            start, end = f"header L1-{h}; body from L{h + 1}", f"last section ends L{n}"
        else:
            start, end = snip(ne[0]) if ne else "-", snip(ne[-1]) if ne else "-"
        d = T.DESCR.get(f)
        if d is None:
            if f.startswith("schemas/"):
                t = f.split("/")[1].replace(".schema.json", "")
                d = f"JSON Schema for `{t}` (producers: {', '.join(M['artifacts'][t]['producers'])})"
            elif f in {e["file"] for e in P.values()}:
                pid = next(k for k, e in P.items() if e["file"] == f)
                d = f"{P[pid]['name']} ({P[pid]['layer']})"
            elif f.startswith("build/"):
                d = "Generated build output"
            else:
                d = ""
        rows.append((f"`{f}`", f"{len(ls)} L / {len(txt.encode())} B", d, start, end))
    return rows, comp


def tree(comp):
    ann = {k: v.rstrip(".") for k, v in T.DESCR.items()}
    ann.update({e["file"]: f"{e['name']} ({e['layer']})" for e in P.values()})
    out = ["prompt-suite/"]
    top = sorted({f.split("/")[0] for f in files() if "/" in f})
    toplevel = [f for f in files() if "/" not in f]
    for f in toplevel:
        out.append(f"  {f:<24} {ann.get(f, '')}")
    for d in top:
        out.append(f"  {d}/")
        if d == "build":
            for f in sorted(x for x in files() if x.startswith("build/") and x.count("/") == 1):
                out.append(f"    {f.split('/')[1]:<46} generated")
            for dom, fl in sorted(comp.items()):
                out.append(f"    compiled/{dom}/  ({len(fl)} prompt files: <ID>.md, compiled system prompts)")
            continue
        if d == "schemas":
            out.append(f"    <artifact_type>.schema.json   ({sum(f.startswith('schemas/') for f in files())} generated JSON Schemas)")
            continue
        sub = sorted({"/".join(f.split("/")[1:-1]) for f in files() if f.startswith(d + "/") and f.count("/") > 1})
        for s in [""] + [x for x in sub if x]:
            ff = [f for f in files() if f.startswith(d + "/") and "/".join(f.split("/")[1:-1]) == s]
            if s:
                out.append(f"    {s}/")
            for f in ff:
                nm = f.split("/")[-1]
                out.append(f"    {'  ' if s else ''}{nm:<{44 if s else 46}} {ann.get(f, '')}")
    return "```\n" + "\n".join(out) + "\n```"


def checks_for(gate):
    return [(c, ch) for c, ch in CHECKS.items() if ch["g"] == gate]


def gate_block(gid):
    g = GATES[gid]
    rows = [(f"`{c}`", ch["p"], gloss(ch)) for c, ch in checks_for(gid)]
    rel = ", ".join(q(sl(r)) for r in g["releases"]) or "nothing"
    return (f"**{gid} - {g['name']}**: owner **{g['owner']}**, {g['from']} -> {g['to']}, releases {rel}. **{len(rows)} registered checks**; "
            f"the gate passes only if every one passes.\n\n" + table(["Check", "Accountable", "Passes when"], rows))


def role_rows():
    phase_of = {}
    for ph in T.PHASES:
        for pid in ph["prompts"]:
            phase_of.setdefault(pid, []).append(ph["id"])
    tt = json.load(open(os.path.join(ROOT, "build/token_table.json"))) if os.path.exists(os.path.join(ROOT, "build/token_table.json")) else {}
    rows = []
    for pid, e in P.items():
        comp = f"`build/compiled/<domain>/{pid}.md`" if e["layer"] in ("runtime_shared", "stage", "cross_cutting") else (f"`build/compiled/shared/{pid}.md`" if e["layer"] == "meta" else "(data: appended to prompts)")
        tok = f"{tt[pid]['max_total']}/{tt[pid]['budget']}" if pid in tt and "max_total" in tt[pid] else "-"
        rows.append((pid, e["name"], q(e["file"]), comp, ", ".join(phase_of.get(pid, [])) or META_PHASE.get(pid, "-"),
                     ", ".join(e["tools"]) or "-", ", ".join(sl(x) for x in e["input_artifacts"]) or "-", ", ".join(e["output_artifacts"]) or "-",
                     len(e["gate_criteria"]), tok))
    return rows


def artifact_rows():
    consumers = {}
    for pid, e in P.items():
        for a in e["input_artifacts"]:
            consumers.setdefault(a, []).append(pid)
    rel = {}
    for gid, g in GATES.items():
        for s in g["releases"]:
            rel.setdefault(s.split("@")[0], []).append(f"{gid}" + (f" ({s.split('@')[1]})" if "@" in s else ""))
    rows = []
    for a, r in M["artifacts"].items():
        rows.append((f"`{a}`", f"`schemas/{a}.schema.json`", ", ".join(r["producers"]), ", ".join(r.get("pre_gate_readers", [])) or ("everyone (public)" if r.get("public") else "producer only"),
                     ", ".join(rel.get(a, [])) or "(never released: audit/control)", ", ".join(consumers.get(a, [])) or "-"))
    return rows


def tool_rows():
    holders = {}
    for pid, e in P.items():
        for t in e["tools"]:
            holders.setdefault(t, []).append(pid)
    return [(f"`{t}`", "yes" if s["returns_untrusted"] else "no", ", ".join(holders.get(t, [])) or "-", s["description"]) for t, s in M["tools"].items()]


def main():
    inv, comp = build_inventory()
    tt = json.load(open(os.path.join(ROOT, "build/token_table.json")))
    n_checks = len(CHECKS)
    out = []
    w = out.append
    w("# AGENT INSTRUCTIONS: how and when to use every file in the KMH Prompt Suite\n")
    w("> Generated by `python harness/make_agent_guide.py` from `manifest.yaml` and the repository. Facts (checks, owners, tools, artifacts, files, tokens) are generated; "
      "guidance is in `harness/guide_text.py`. If this guide and the manifest ever disagree, **the manifest and the gate engine win**.\n")
    w(f"**Scale:** 20 prompts, {len(M['artifacts'])} artifact types, {len(GATES)} gates, **{n_checks} machine-checkable checks**, {len(PRED)} predicates, "
      f"{len(M['tools'])} tools, 2 domains. **Read sections 1, 2 and 6 first, then the section for your role or phase.**\n")
    w("## 1. Golden rules (apply to every agent, every phase)\n")
    for i, (a, b) in enumerate(T.RULES, 1):
        w(f"{i}. **{a}** {b}")
    w("\n## 2. Choose your mode\n")
    w(table(["Mode", "Who you are", "Files you work with", "Go to"], T.MODES))
    w("**Role-loading checklist (Mode A):** (1) confirm the domain in the dispatch envelope; (2) open `build/compiled/<domain>/<ID>.md` and use it as your whole system prompt; "
      "(3) check the header's `tools`, `input_artifacts`, `output_artifacts`: touch nothing else; (4) read inputs only with `artifact_read` (the store refuses unreleased or foreign-domain reads, and refusals are logged); "
      "(5) do your task; (6) `schema_validate` then `artifact_write`; (7) return exactly one envelope `{\"status\": \"ok\"|\"escalate\", \"artifact_refs\": [{artifact_id, sha256}], \"reason\": \"\"}`.\n")
    w("## 3. File tree map\n")
    w(tree(comp))
    w("\n### 3.1 Every file: size, purpose, where it starts and ends\n")
    w("`Starts` / `Ends` show the first and last non-empty line of the file (for prompt files: the header and body line ranges; section positions are in 3.3).\n")
    w(table(["File", "Size", "Purpose", "Starts", "Ends"], inv))
    w("Generated prompts for each domain live in `build/compiled/<domain>/<ID>.md` (" + ", ".join(f"{k}: {len(v)} files" for k, v in sorted(comp.items())) + ").\n")
    w("### 3.2 File lifecycle: who creates it, when it is first and last used, how it is regenerated\n")
    w(table(["File group", "Created by", "First used", "Last used", "Regenerated by"], T.LIFECYCLE))
    w("### 3.3 Prompt files: section positions (line numbers) for targeted reads\n")
    hdr = ["Prompt", "Header", "IDENTITY", "CONTEXT", "TASK", "PROCESS", "OUTPUT", "QUALITY GATES", "FAILURE MODES", "Last line"]
    rows = []
    for pid in P:
        h, pos, n = prompt_map(pid)
        rows.append([pid, f"L1-{h}"] + [f"L{pos[s]}" if s in pos else "-" for s in hdr[2:-1]] + [f"L{n}"])
    w(table(hdr, rows))
    w("M0 keeps the brief's original structure (ROLE, CONTEXT, TASK, PROCESS, OUTPUT FORMAT, QUALITY GATES FOR YOUR OWN OUTPUT); its FAILURE MODES position is the last paragraph. Overlays D1/D2 add a `# CONSTRAINTS` section after FAILURE MODES.\n")
    w("## 4. Roles: which file to load, when, with which tools\n")
    w(table(["ID", "Name", "Prompt file", "System prompt to load", "Phase", "Tools", "Reads", "Writes", "Checks", "Tokens"], role_rows()))
    w("Tokens are `max total / budget` (heuristic estimate, worst case of both domains, body plus overlay slice).\n")
    w("## 5. The flow\n")
    w(T.FLOW + "\n")
    w(table(["Phase", "Name", "Gate", "Agents", "Move on when"], [(p["id"], p["name"], p["gate"], ", ".join(a for a, _ in p["who"]), p["move_on"]) for p in T.PHASES]))
    w("## 6. Decision rules: when to move on, route back, halt, escalate\n")
    for title, items in T.DECISION_RULES:
        w(f"**{title}**\n")
        for it in items:
            w(f"- {it}")
        w("")
    w("**A research outcome is not a system failure.** A hypothesis falsified at GATE-4 with GATE-X2 and GATE-X1 passing is a correct, closed run. "
      "A system failure is a broken chain, a tamper alert, a gate that cannot be evaluated, or any agent bypassing a gate.\n")
    w("### 6.1 Reading a gate decision\n")
    w(T.GATE_HELP + "\n")
    w("## 7. Operational phases (Mode A)\n")
    for ph in T.PHASES:
        gids = [g.strip() for g in re.split(r"\bthen\b", ph["gate"])]
        w(f"### {ph['id']}. {ph['name']}  (gate: {ph['gate']})\n")
        w("**Who:** " + "; ".join(f"**{a}** {b}" for a, b in ph["who"]) + "\n")
        w("**Files to use:** " + (", ".join(q(P[x]["file"]) for x in ph["prompts"]) or "-") + f"  |  **Reads:** {ph['reads']}  |  **Writes:** {ph['writes']}\n")
        w("**Steps**\n")
        for i, s in enumerate(ph["steps"], 1):
            w(f"{i}. {s}")
        w("\n**SUCCESS** (all must hold)\n")
        for s in ph["success"]:
            w(f"- {s}")
        w("\n**FAIL** (any one)\n")
        for s in ph["fail"]:
            w(f"- {s}")
        w(f"\n**If it fails:** {ph['on_fail']}\n")
        w(f"**You may move on when:** {ph['move_on']}\n")
        for gid in [x for x in GATES if x in " ".join(gids)] if ph["id"] != "P6" else ["GATE-X2", "GATE-X1"]:
            w(gate_block(gid))
    w("## 8. Build and maintenance phases (Mode B)\n")
    for pid, name, when, steps, ok, bad, done in T.BUILD_PHASES:
        w(f"### {pid}. {name}\n")
        w(f"**When:** {when}\n")
        for i, s in enumerate(steps, 1):
            w(f"{i}. {s}")
        w(f"\n**SUCCESS:** {ok}\n\n**FAIL:** {bad}\n\n**Move on when:** {done}\n")
    w("**Where each kind of change goes**\n")
    w(table(["I want to change...", "Edit this (source)", "Then run"], [
        ("a prompt's wording", "the BODY of its file in `meta/` or `runtime/`", "`make build && make test`"),
        ("a prompt's tools, inputs, outputs, budget, dependencies", "its entry under `prompts:` in `manifest.yaml`", "`make build && make test`"),
        ("a market rule", "`runtime/overlays/D1_*.md` or `D2_*.md` (both, keep parallel)", "`make build` (check `uncovered_count == 0`), `make test`"),
        ("an artifact's fields", "`BODIES` in `harness/schema_gen.py`", "`make build && make test`"),
        ("add or change a check", "`checks:` in `manifest.yaml` + `gate_criteria` of the accountable prompt + its QUALITY GATES text + `harness/gates.py`/`mutations.py` if a new predicate", "`make build && make test && make sabotage`"),
        ("a gate's owner or releases", "`gates:` in `manifest.yaml`", "`make test` (the store and engine read it)"),
        ("the attack catalogue or findings", "`harness/redteam.py`", "`python harness/redteam.py --report build/red_team_report.json && python harness/make_review.py`")]))
    w("## 9. Artifact catalogue: where each artifact starts and ends\n")
    w("`Starts` = its producer writes it; `Ends` = the gate that releases it (after which it is readable by every agent in the same domain). Artifacts are immutable once written.\n")
    w(table(["Artifact", "Schema", "Producer", "Readable before release by", "Released at", "Consumed by"], artifact_rows()))
    w("## 10. Tool matrix\n")
    w(table(["Tool", "Returns untrusted text", "Held by", "Contract"], tool_rows()))
    w("## 11. Check catalogue (all gates)\n")
    for gid in GATES:
        w(gate_block(gid))
    w("## 12. Commands\n")
    w(table(["Task", "Command"], T.COMMANDS))
    w("## 13. Troubleshooting\n")
    w(table(["Symptom", "Likely cause", "Do this"], T.TROUBLE))
    w("## 14. Token budgets (heuristic estimate, not a tokenizer)\n")
    w(table(["Prompt", "Body", "Max overlay slice", "Max total", "Budget", "Status"], [(k, v["body"], v["max_overlay"], v["max_total"], v["budget"], v["status"]) for k, v in tt.items()]))
    w("## 15. Known limits (read REVIEW.md before relying on any result)\n")
    for x in T.LIMITS:
        w(f"- {x}")
    w("\n---\n*End of agent instructions.*")
    text = "\n".join(out) + "\n"
    open(os.path.join(ROOT, "AGENT_INSTRUCTIONS.md"), "w", encoding="utf-8").write(text)
    print(f"AGENT_INSTRUCTIONS.md written: {len(text.splitlines())} lines, {len(text.encode())} bytes")


if __name__ == "__main__":
    main()
