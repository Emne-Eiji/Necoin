# USAGE: instantiate the suite for traditional and crypto separately

The two domains share core prompts and receive different overlays. Run them as two independent deployments.
They never share a store, a chain, an agent identity or a knowledge-base namespace.

```bash
pip install -r requirements.txt
make build                      # compiles the prompts per domain into build/compiled/
make test                       # must be green before any instantiation
```

## 1. Pick the domain and its prompts

| | Traditional | Crypto |
|---|---|---|
| Namespace | `traditional/...` | `crypto/...` |
| Overlay (separate files) | `runtime/overlays/D1_traditional_markets.md` | `runtime/overlays/D2_crypto_markets.md` |
| System prompts for R0-R3, S1-S5, C1-C4 | `build/compiled/traditional/<ID>.md` | `build/compiled/crypto/<ID>.md` |
| Agent identities | `Principal(role, "traditional")` | `Principal(role, "crypto")` |

Each compiled prompt is the shared body plus only that domain's overlay slice. A traditional agent never sees a crypto rule and vice versa.

## 2. Start a run (one per domain)

1. A **human** writes the `research_brief` (objective, universe, date range, constraints, max trials) into the domain's store.
2. **R0** evaluates GATE-0 and dispatches S1. From then on R0 dispatches a stage only after the guarding gate's passing decision is on the chain.
3. The pipeline then runs S1 -> S2 -> S3 -> C3 (regimes) -> S4 -> S5. R1, R2, C1, C2 and C4 run inside the stages. **R3** evaluates GATE-1 to GATE-4.
4. **S5** writes the principle record and requests human approval. Nothing is deployed until a human signs an approval bound to that record's hash.
5. At the end of every run (including halted runs) the ledger and the audit chain are checked against each other (GATE-X2, GATE-X1).

```python
from harness.pipeline import Pipeline
trad   = Pipeline("traditional").run()        # dry run with stub agents; replace the stubs with live agents + real tools
crypto = Pipeline("crypto").run()
for run in (trad, crypto):
    print(run.domain, run.completed, [(d["gate_id"], d["decision"]) for d in run.decisions])
```

## 3. Run the gates yourself

```python
from harness.gates import run_checks, decide
results = run_checks("GATE-4", bundle, ctx)          # every registered check for that gate; failures and errors both fail
```

`ctx` carries the domain, the store's hashes, the chain with its external anchor, the stored source text for citation checks, and the
independent replayers for S4's experiment and R2's integrity tests. If a replayer is missing, the check fails closed.

## 4. Cross-domain exceptions (rare)

A cross-domain read needs a `human_approval` of type `isolation_exception`: human-signed, scoped to named artifact ids, unexpired, and logged on use.
It never grants writes.

## 5. Before trusting a result

Read `REVIEW.md`. The approval signature is a test stub, the prompts have not been run against a live model, and the overlays need practitioner
and legal review. The dry run proves the architecture's controls work as specified; it does not prove the system is safe to trade with.
