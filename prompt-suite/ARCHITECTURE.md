# ARCHITECTURE — KMH Research Platform Prompt Suite

Two independent research domains (`traditional`, `crypto`) run the same five-stage pipeline:
**Material Discovery → Deep Study → KMH Generation → Practical Testing → Principle Establishment.**
Knowledge (K), Models (M) and Hypotheses (H) are three separate artifact types with three schemas.
This document is the spec; `manifest.yaml` is its machine-readable form; tests enforce both.

## 1. Agent roster (20 prompts)

| Layer | ID | Name | Responsibility (one) |
|---|---|---|---|
| meta | M0 | Master Architect | Canonical build prompt (verbatim copy; not regenerated) |
| meta | M1 | Prompt Compiler | Prompt spec → production prompt + token check |
| meta | M2 | Test Harness Generator | Emits the pytest/backtest/adversarial/e2e harness |
| meta | M3 | Red-Team Reviewer | Attacks prompts and code; read-only |
| meta | M4 | Domain Adapter | Emits overlays + migration diff |
| runtime_shared | R0 | Orchestrator/Router | Plan, delegate, route on gate decisions (control plane) |
| runtime_shared | R1 | Knowledge Curator | Ingest, chunk, provenance, citation, graph |
| runtime_shared | R2 | Data Integrity Guardian | PIT, survivorship, leakage, events, timestamps |
| runtime_shared | R3 | Evaluation Gatekeeper | Apply registered checks, decide, write audit record |
| stage | S1 | Material Scout | Find and register source material |
| stage | S2 | Deep Study Analyst | Extract cited claims, methods, definitions, limits |
| stage | S3 | KMH Generator | Write K, M, H artifacts |
| stage | S4 | Experiment & Backtest Engineer | Pre-register, run, report experiments |
| stage | S5 | Principle & Governance Agent | Write principle with monitoring/rollback |
| cross_cutting | C1 | Falsification Critic | Independently try to refute H |
| cross_cutting | C2 | Risk & Compliance Sentinel | Risk limits, capacity, compliance flags |
| cross_cutting | C3 | Regime & Drift Monitor | Define regimes; monitor drift |
| cross_cutting | C4 | Provenance Auditor | Verify citations and artifact lineage |
| overlay | D1 | Traditional Markets Overlay | Domain rules (traditional) |
| overlay | D2 | Crypto Markets Overlay | Domain rules (crypto) |

## 2. Data flow

```mermaid
flowchart LR
  H[HUMAN research_brief] --> G0{GATE-0 R0}
  G0 --> S1 --> R1a[R1 materials] --> G1{GATE-1 R3}
  G1 --> S2 --> R1b[R1 study] --> C4a[C4 study] --> G2{GATE-2 R3}
  G2 --> S3 --> C1a[C1 pre_test] --> C4b[C4 kmh] --> G3{GATE-3 R3}
  G3 --> C3[C3 regimes] --> S4 --> R2[R2 pre/post] --> G4{GATE-4 R3}
  S4 --> C1b[C1 post_test] --> G4
  S4 --> C2 --> G4
  S4 --> C4c[C4 results] --> G4
  G4 --> S5 --> G5{GATE-5 HUMAN}
```

Every arrow into a stage crosses a gate. A stage reads only **validated** artifacts of the previous
gate, never another stage's raw context or chat history.

## 3. Control plane

* **R0** dispatches, routes and records (`run_ledger`). It may sign a `gate_decision` only for the two gates
  it owns (GATE-0, GATE-X1); the data layer rejects any entry whose `produced_by` is not the gate's owner.
  It cannot sign R3-owned gates, cannot read unvalidated artifact content, cannot grant human approval.
* **R3** signs every other `gate_decision` (hash-chained, append-only). For HUMAN-owned GATE-5, R3 signs the
  mechanical pre-check, which can only pass if a valid human-signed `human_approval` is in the bundle.
  Criteria come from the registered checks in `manifest.yaml`, not from R3's judgement. No waivers.
* **Anti-fabrication:** R3 replays the frozen manifest in the sandbox and compares the metrics with S4's
  result (CHK-S4-19). S4's own `reproducibility` block is never trusted on its own.
* **No self-approval:** R0's ledger is checked by R3 (GATE-X2); R3's chain is checked by R0 (GATE-X1);
  C4 independently audits the chain.
* **S4 → S5** has no direct path: GATE-4 (owner R3) releases S4's artifacts; the store refuses S5 reads
  of unreleased artifacts. Promotion needs ≥1 out-of-sample test, ≥1 regime-split test (≥2 regimes) and
  ≥1 executed falsification attempt.
* **Capital:** GATE-5 is owned by a human. Agents cannot write `human_approval`;
  `principle_record.deployment.capital_authorized` is always `false`.
* **Graph shape:** the artifact graph is acyclic per *instance* (lineage refs are hashes of strictly earlier
  artifacts; tested), but the *type-level* graph has intentional cycles: `gate_decision` chains to itself, S5 reads
  the GATE-4 decision while GATE-5 evaluates S5's output, and S4 and R2 form a review loop.

## 4. Gates (every gate has a named owner)

| Gate | Name | Owner | From → To |
|---|---|---|---|
| GATE-0 | brief_admission | R0 | HUMAN → S1 |
| GATE-1 | material_release | R3 | S1 → S2 |
| GATE-2 | study_release | R3 | S2 → S3 |
| GATE-3 | kmh_release | R3 | S3 → S4 |
| GATE-4 | promotion | R3 | S4 → S5 |
| GATE-5 | capital_deployment | HUMAN | S5 → DEPLOYMENT |
| GATE-X1 | audit_chain_check | R0 | R3 output |
| GATE-X2 | ledger_check | R3 | R0 output |
| GATE-M | prompt_release | R3 | M1–M4 outputs |

Each gate is a set of **checks** (`CHK-*`). A check is a registered predicate plus arguments
(`schema_valid`, `refs_resolve`, `ts_before`, `criteria_all_met`, …). The harness derives a violating
mutation per predicate and asserts the check rejects it, so every check has a rejection test.

## 5. Artifacts (typed JSON, one schema each in `schemas/`)

`research_brief` (HUMAN) · `material_manifest` (S1) · `study_record` (S2) · `kb_receipt` (R1) ·
`knowledge` / `model_spec` / `hypothesis_spec` (S3) · `experiment_manifest` / `experiment_result` (S4) ·
`integrity_report` (R2) · `falsification_report` (C1) · `risk_report` (C2) · `regime_drift_report` (C3) ·
`provenance_report` (C4) · `gate_decision` (R3) · `human_approval` (HUMAN) · `principle_record` (S5) ·
`run_ledger` (R0) · `prompt_spec` / `compiled_prompt` (M1) · `test_suite_manifest` (M2) ·
`red_team_report` (M3) · `domain_constraints` / `migration_diff` (M4).
All carry a common envelope (`artifact_id, artifact_type, domain, run_id, produced_by, created_at, as_of,
inputs`) and use `unevaluatedProperties: false`. `produced_by` and `artifact_type` are pinned per schema
(`gate_decision` allows `R0` or `R3`, and the store requires it to equal the gate's owner). Body fields may not
reuse envelope names; `harness/schema_gen.py` asserts this (it caught `model_spec.inputs` during the build).
Schemas are generated (`python harness/schema_gen.py`) and a drift test fails if they are edited by hand.

## 6. Domain isolation and overlays

Shared prompts hold no market rules. At instantiation `compile(prompt, domain)` appends the matching
overlay **slice** (D1 or D2, only sections whose `APPLIES_TO` names that prompt). Namespaces are
`traditional/…` and `crypto/…`; a principal bound to one domain cannot read or write the other.
An exception needs a human-signed `human_approval` of type `isolation_exception` (scoped, expiring,
logged). Overlays are parsed into `domain_constraints`; the migration diff below is generated.

## 7. Point-in-time integrity

Every dataset access is `as_of`-bound (`pit_query`). R2 runs static checks (feature windows end ≤ decision
time, fills after decision, embargoed splits, data cut-offs ≤ `as_of`) and a dynamic **future-perturbation
invariance test**: replace data after each sampled decision time with noise; signals must not change.

## 8. Token budgets

Runtime prompts ≤ 2,500 est. tokens (R0 ≤ 4,000); tool descriptions ≤ 300. Budget applies to
body + largest overlay slice. Estimator: `max(chars/3.8, words*1.3)` — a conservative heuristic, not a
tokenizer. M0 (build-time canonical copy) has an explicit 4,000 cap. Generated table:

<!-- BEGIN TOKEN_TABLE -->
| Prompt | Layer | Body | Max overlay slice | Max total | Budget | Status |
|---|---|---|---|---|---|---|
| M0 | meta | 2357 | 0 | 2357 | 4000 | ok |
| M1 | meta | 1184 | 0 | 1184 | 2500 | ok |
| M2 | meta | 1115 | 0 | 1115 | 2500 | ok |
| M3 | meta | 1068 | 0 | 1068 | 2500 | ok |
| M4 | meta | 1082 | 0 | 1082 | 2500 | ok |
| R0 | runtime_shared | 1569 | 91 | 1660 | 4000 | ok |
| R1 | runtime_shared | 1068 | 157 | 1225 | 2500 | ok |
| R2 | runtime_shared | 1255 | 435 | 1690 | 2500 | ok |
| R3 | runtime_shared | 1247 | 73 | 1320 | 2500 | ok |
| S1 | stage | 1319 | 220 | 1539 | 2500 | ok |
| S2 | stage | 1163 | 157 | 1320 | 2500 | ok |
| S3 | stage | 1345 | 254 | 1599 | 2500 | ok |
| S4 | stage | 1616 | 367 | 1983 | 2500 | ok |
| S5 | stage | 1395 | 240 | 1635 | 2500 | ok |
| C1 | cross_cutting | 1155 | 227 | 1382 | 2500 | ok |
| C2 | cross_cutting | 993 | 291 | 1284 | 2500 | ok |
| C3 | cross_cutting | 1048 | 237 | 1285 | 2500 | ok |
| C4 | cross_cutting | 1085 | 155 | 1240 | 2500 | ok |
| D1 | overlay | 1371 | 0 | 1371 | 2500 | ok |
| D2 | overlay | 1377 | 0 | 1377 | 2500 | ok |
<!-- END TOKEN_TABLE -->

## 9. Domain migration diff (generated from overlays)

<!-- BEGIN MIGRATION_DIFF -->
| Category | traditional | crypto |
|---|---|---|
| market_calendar | TRAD-CAL-01 | CRYPTO-CAL-01 |
| pit_data | TRAD-PIT-01 | CRYPTO-PIT-01 |
| survivorship | TRAD-SURV-01 | CRYPTO-SURV-01 |
| discrete_events | TRAD-EVT-01 | CRYPTO-EVT-01 |
| timestamps | TRAD-TS-01 | CRYPTO-TS-01 |
| execution_costs | TRAD-COST-01 | CRYPTO-COST-01 |
| venue_data_quality | TRAD-VENUE-01 | CRYPTO-VENUE-01 |
| leverage_financing | TRAD-LEV-01 | CRYPTO-LEV-01 |
| regulatory_compliance | TRAD-REG-01 | CRYPTO-REG-01 |
| regime_definitions | TRAD-REGIME-01 | CRYPTO-REGIME-01 |
<!-- END MIGRATION_DIFF -->

## 10. Test harness map

`test_schema_validation` (every artifact) · `test_gate_rejection` (every check; adversarial cases) ·
`test_domain_isolation` · `test_lookahead_bias` · `test_prompt_injection` · `test_end_to_end_dry_run`
(planted-effect toy hypothesis, noise control, leaky variant, both domains) ·
`test_architecture_invariants` (manifest resolution, headers, budgets, tool permissions, R3 bypass).
Plus `test_redteam` (22 attacks as regressions, a counterfactual per fixed attack, report currency, GATE-M on the real bundle).
Single command: `make test` (or `python -m pytest`). `make sabotage` breaks one control at a time and requires the suite to notice.

## 11. Return envelope

Agents return one small control-plane message, `{"status": "ok"|"escalate", "artifact_refs": [{artifact_id, sha256}], "reason": ""}`.
It carries no content and is not a registered artifact. R0 records its effect in the `run_ledger`. All content travels as typed artifacts.

## 12. Controls added by the red-team review (see REVIEW.md)

| Check | Gate | Closes |
|---|---|---|
| CHK-R2-08, CHK-R2-09 | GATE-4 | R3 re-executes R2's integrity tests; a self-attested report that differs from the re-run fails (a lazy R2 had passed a stealth lookahead strategy through every gate) |
| CHK-S4-22 | GATE-4 | The sandbox's own trial log must equal the reported trial count, within the pre-registered maximum (hidden best-of-many trials) |
| CHK-S4-23, CHK-S4-24 | GATE-4 | fee and slippage must be above zero (zero-cost experiments) |
| CHK-C4-10, CHK-C4-11, CHK-C4-12 | GATE-2, 3, 4 | C4's checked count must cover every item in scope (an empty "verified 0 of 0" attestation) |

The registry now holds 116 checks. Every check has a derived mutation and a rejection test in both domains.

## 13. Not verified

LLM behaviour (the dry run uses deterministic stub agents), real data and costs, the production tool layer, the human signature scheme
(an HMAC test stub) and domain-expert review of the overlays. These are recorded as findings in REVIEW.md, none of them closed.
