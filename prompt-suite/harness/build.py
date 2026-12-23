#!/usr/bin/env python3
"""Build step (the M1 compiler's mechanics + M4's generated artifacts).

  python harness/build.py            write headers, build/ outputs, token table, migration diff
  python harness/build.py --check    exit 1 if anything on disk differs from what a rebuild would produce

Single source of truth = manifest.yaml (+ the prompt bodies and the two overlay files). Everything else is derived.
"""
import json
import os
import re
import sys

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from harness.common import est_tokens, load_manifest, schema_errors, sha256_text  # noqa: E402

FM = re.compile(r"\A---\n(.*?)\n---\n", re.S)
CONSTRAINT = re.compile(r"^### CONSTRAINT (\S+)\nCATEGORY: (\S+)\nAPPLIES_TO: ([^\n]+)\nRULE: (.+?)(?=\n### CONSTRAINT |\Z)",
                        re.M | re.S)
DOMAIN_LAYERS = ("runtime_shared", "stage", "cross_cutting")
OVERLAY = {"traditional": "D1", "crypto": "D2"}
BUILT_AT = "2026-01-01T00:00:00Z"


def path_of(m, pid):
    return os.path.join(ROOT, m["prompts"][pid]["file"])


def split_prompt(text):
    mt = FM.match(text)
    return (yaml.safe_load(mt.group(1)) if mt else None), (text[mt.end():] if mt else text)


def header_of(m, pid):
    p = m["prompts"][pid]
    h = {"id": pid, **{k: p[k] for k in ("name", "layer", "domain", "depends_on", "tools", "input_artifacts",
                                         "output_artifacts", "gate_criteria", "token_budget")}}
    return h


def render_header(h):
    return "---\n" + yaml.safe_dump(h, sort_keys=False, default_flow_style=None, width=250) + "---\n"


def parse_overlay(m, domain):
    _, body = split_prompt(open(path_of(m, OVERLAY[domain]), encoding="utf-8").read())
    return [{"constraint_id": a, "category": b, "applies_to": [x.strip() for x in c.split(",")], "rule": " ".join(d.split())}
            for a, b, c, d in CONSTRAINT.findall(body)]


def sections_present(m, pid, body):
    sm = m["prompts"][pid].get("section_map")
    if sm:
        return [s for s, marker in sm.items() if marker in body]
    return [s for s in m["required_sections"] if re.search(rf"^# {re.escape(s)}\s*$", body, re.M)]


def compile_prompt(m, pid, domain=None):
    e = m["prompts"][pid]
    _, body = split_prompt(open(path_of(m, pid), encoding="utf-8").read())
    body = body.strip("\n")
    sl = [c for c in parse_overlay(m, domain) if pid in c["applies_to"]] if domain and e["layer"] in DOMAIN_LAYERS else []
    text = body
    if domain and e["layer"] in DOMAIN_LAYERS:
        text += f"\n\n# DOMAIN OVERLAY ({domain})\n" + "\n".join(f"- [{c['constraint_id']}] {c['rule']}" for c in sl)
    return {"prompt_id": pid, "domain": domain, "text": text, "body": body, "tokens": est_tokens(text),
            "overlay_ids": [c["constraint_id"] for c in sl], "sections": sections_present(m, pid, body),
            "overlay_tokens": est_tokens(text) - est_tokens(body) if sl else 0}


def term_hits(m, body):
    hits = []
    for dom, terms in m["domain_term_denylist"].items():
        for t in terms:
            if re.search(r"(?<![A-Za-z0-9])" + re.escape(str(t)) + r"(?![A-Za-z0-9])", body, re.I):
                hits.append(f"{dom}:{t}")
    return hits


def build():
    m, files, problems = load_manifest(fresh=True), {}, []
    table, compiled = {}, {}
    ov = {d: parse_overlay(m, d) for d in OVERLAY if os.path.exists(path_of(m, OVERLAY[d]))}
    for pid, e in m["prompts"].items():
        p = path_of(m, pid)
        if not os.path.exists(p):
            table[pid] = {"status": "missing"}
            continue
        _, body = split_prompt(open(p, encoding="utf-8").read())
        files[p] = render_header(header_of(m, pid)) + body
        doms = list(OVERLAY) if e["layer"] in DOMAIN_LAYERS else [None]
        cs = [compile_prompt(m, pid, d) for d in doms]
        for c in cs:
            compiled[f"build/compiled/{c['domain'] or 'shared'}/{pid}.md"] = c["text"] + "\n"
        worst = max(cs, key=lambda c: c["tokens"])
        miss = [s for s in m["required_sections"] if s not in cs[0]["sections"]]
        hits = term_hits(m, cs[0]["body"]) if (e["layer"] != "overlay" and pid != "M0") else []
        if e["layer"] in DOMAIN_LAYERS and any(not c["overlay_ids"] for c in cs):
            problems.append(f"{pid}: no overlay constraint applies (domain-bound prompt would stop)")
        status = "ok" if worst["tokens"] <= e["token_budget"] else "OVER"
        table[pid] = {"body": est_tokens(cs[0]["body"]), "max_overlay": max(c["overlay_tokens"] for c in cs),
                      "max_total": worst["tokens"], "budget": e["token_budget"], "status": status,
                      "missing_sections": miss, "domain_term_hits": hits}
        problems += [f"{pid}: over budget {worst['tokens']}>{e['token_budget']}"] * (status == "OVER")
        problems += [f"{pid}: missing sections {miss}"] * bool(miss)
        problems += [f"{pid}: domain terms in shared prompt: {hits}"] * bool(hits)
    # M4 artifacts
    mk = lambda aid, atype, dom, body: {"artifact_id": aid, "artifact_type": atype, "domain": dom, "run_id": "build",
                                         "produced_by": "M4", "created_at": BUILT_AT, "as_of": BUILT_AT, "inputs": [], **body}
    dcs = {}
    for d, cons in ov.items():
        raw = split_prompt(open(path_of(m, OVERLAY[d]), encoding="utf-8").read())[1]   # body only: stable under header rewrites
        dcs[d] = mk(f"DC-{d}", "domain_constraints", d, {"source_overlay": {"file": m["prompts"][OVERLAY[d]]["file"], "sha256": sha256_text(raw)},
                                                        "constraints": cons})
        files[os.path.join(ROOT, f"build/domain_constraints.{d}.json")] = json.dumps(dcs[d], indent=1) + "\n"
        errs = schema_errors(dcs[d])
        problems += [f"domain_constraints@{d}: {e}" for e in errs]
    cats = m["constraint_categories"]
    entries, uncovered = [], 0
    for c in cats:
        row = {k: [x["constraint_id"] for x in ov.get(k, []) if x["category"] == c] for k in OVERLAY}
        uncovered += int(not (row["traditional"] and row["crypto"]))
        entries.append({"category": c, "traditional": row["traditional"], "crypto": row["crypto"], "differs": row["traditional"] != row["crypto"],
                        "summary": f"{len(row['traditional'])} traditional vs {len(row['crypto'])} crypto constraint(s)"})
    viol = sum(len(v.get("domain_term_hits", [])) for v in table.values())
    md = mk("MD-1", "migration_diff", "shared", {"entries": entries, "summary": {"total_categories": len(cats), "uncovered_count": uncovered,
                                                                                "shared_prompt_violations": viol}})
    problems += [f"migration_diff: {e}" for e in schema_errors(md)]
    files[os.path.join(ROOT, "build/migration_diff.json")] = json.dumps(md, indent=1) + "\n"
    files[os.path.join(ROOT, "build/token_table.json")] = json.dumps(table, indent=1) + "\n"
    for rel, txt in compiled.items():
        files[os.path.join(ROOT, rel)] = txt
    # generated doc sections
    rows = ["| Prompt | Layer | Body | Max overlay slice | Max total | Budget | Status |", "|---|---|---|---|---|---|---|"]
    for pid, e in m["prompts"].items():
        t = table[pid]
        rows.append(f"| {pid} | {e['layer']} | " + (" | ".join(str(t[k]) for k in ("body", "max_overlay", "max_total", "budget", "status"))
                                                   if "body" in t else "- | - | - | - | missing") + " |")
    mig = ["| Category | traditional | crypto |", "|---|---|---|"] + [f"| {x['category']} | {', '.join(x['traditional'])} | {', '.join(x['crypto'])} |" for x in entries]
    arch = open(os.path.join(ROOT, "ARCHITECTURE.md"), encoding="utf-8").read()
    for tag, content in (("TOKEN_TABLE", "\n".join(rows)), ("MIGRATION_DIFF", "\n".join(mig))):
        arch = re.sub(rf"(<!-- BEGIN {tag} -->\n).*?(<!-- END {tag} -->)", lambda g: g.group(1) + content + "\n" + g.group(2), arch, flags=re.S)
    files[os.path.join(ROOT, "ARCHITECTURE.md")] = arch
    te = "# BEGIN TOKEN_ESTIMATES\ntoken_estimates:\n" + "".join(
        f"  {pid}: {json.dumps({k: v for k, v in t.items() if k in ('body', 'max_overlay', 'max_total', 'budget', 'status')}) if 'body' in t else '{status: missing}'}\n"
        for pid, t in table.items()) + "# END TOKEN_ESTIMATES"
    man = open(os.path.join(ROOT, "manifest.yaml"), encoding="utf-8").read()
    files[os.path.join(ROOT, "manifest.yaml")] = re.sub(r"# BEGIN TOKEN_ESTIMATES.*?# END TOKEN_ESTIMATES", lambda g: te, man, flags=re.S)
    return files, table, problems


def main():
    files, table, problems = build()
    if "--check" in sys.argv:
        drift = [os.path.relpath(p, ROOT) for p, c in files.items() if not os.path.exists(p) or open(p, encoding="utf-8").read() != c]
        print("build drift:", drift) if drift else print("build up to date")
        sys.exit(1 if drift else 0)
    for p, c in files.items():
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w", encoding="utf-8").write(c)
    done = {k: v for k, v in table.items() if "body" in v}
    print(f"built {len(files)} files | prompts present: {len(done)}/{len(table)} | problems: {len(problems)}")
    for k, v in table.items():
        print(f"  {k:3s} " + (f"body {v['body']:5d}  slice {v['max_overlay']:4d}  total {v['max_total']:5d} / {v['budget']}  {v['status']}" if "body" in v else "missing"))
    for p in problems:
        print("  PROBLEM:", p)
    return 1 if (problems and "--strict" in sys.argv) else 0


if __name__ == "__main__":
    sys.exit(main())
