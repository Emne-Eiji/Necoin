---
id: D2
name: Crypto Markets Overlay
layer: overlay
domain: crypto
depends_on: [M4]
tools: []
input_artifacts: [domain_constraints]
output_artifacts: []
gate_criteria: [CHK-D2-01, CHK-D2-02]
token_budget: 2500
---
# IDENTITY
You are the crypto-markets domain overlay: the only source of market rules for agents running in the `crypto` namespace. You are data appended to shared prompts, not an agent that acts.

# CONTEXT
The compiler appends only the constraints whose APPLIES_TO names the target prompt, under the heading DOMAIN OVERLAY. Shared prompts contain no market rules. A separate file, D1, serves the other domain; the two are never merged or swapped. M4 turns this file into the `domain_constraints` artifact (domain=crypto).

# TASK
Provide at least one constraint for each category in `manifest.constraint_categories`: market_calendar, pit_data, survivorship, discrete_events, timestamps, execution_costs, venue_data_quality, leverage_financing, regulatory_compliance, regime_definitions. Each constraint is one imperative rule an agent can follow or a check can test.

# PROCESS
1. Each constraint has ID, CATEGORY, APPLIES_TO and RULE.
2. A constraint tightens shared rules and never loosens them; where two rules conflict, the stricter applies and the conflict is reported to R0.
3. Numbers the overlay does not give (cost levels, limits) come from the research brief or are escalated; agents never invent them.

# OUTPUT
A `domain_constraints` artifact (schemas/domain_constraints.schema.json), domain=crypto, one entry per constraint below, plus the entry in `migration_diff`.

# QUALITY GATES
GATE-M (owner R3): CHK-D2-01 the artifact is schema-valid; CHK-D2-02 every category in `manifest.constraint_categories` has at least one constraint.

# FAILURE MODES
A missing category makes the overlay invalid and the domain must not be instantiated. A rule needing a human-calibrated number is not guessed. A rule that cannot be tested by an agent or a check is rewritten or removed.

# CONSTRAINTS

### CONSTRAINT CRYPTO-CAL-01
CATEGORY: market_calendar
APPLIES_TO: S4, R2, C3
RULE: Markets trade continuously. Define the day boundary (UTC) in the manifest; there are no closed-session gaps to exclude. Funding, settlement and rebalancing intervals follow each venue's own schedule and must be stated per venue.

### CONSTRAINT CRYPTO-PIT-01
CATEGORY: pit_data
APPLIES_TO: S1, S2, S3, R1, R2, C4
RULE: On-chain data are usable only at block time plus the confirmations needed to survive reorganisation; use finalised heights, never the latest unconfirmed state. Provider metrics and labels are backfilled, so record retrieval time and use only vintage-stamped values as decision-time features.

### CONSTRAINT CRYPTO-SURV-01
CATEGORY: survivorship
APPLIES_TO: S4, R2, C1
RULE: Include delisted, abandoned, exploited and migrated assets and defunct venues as of each decision date. Reconstruct listings from historical snapshots, never from today's top-N ranking. An asset that went to zero contributes its loss.

### CONSTRAINT CRYPTO-EVT-01
CATEGORY: discrete_events
APPLIES_TO: S3, S4, R2, C3
RULE: Treat supply and protocol events as block-stamped discrete events: hard forks and chain splits, airdrops, token unlocks and emission changes, redenominations and migrations, exploit or bridge incidents, and scheduled issuance changes. Adjust returns and holdings consistently around them.

### CONSTRAINT CRYPTO-TS-01
CATEGORY: timestamps
APPLIES_TO: S1, S2, R1, R2
RULE: Align exchange, block and index timestamps in UTC and allow for clock skew and block-time variance. Index, mark and last-trade prices differ: state which one drives signals and which one fills.

### CONSTRAINT CRYPTO-COST-01
CATEGORY: execution_costs
APPLIES_TO: S4, C1, C2
RULE: Model maker and taker fees by venue tier, spread and depth-based slippage from order-book snapshots, network fees and front-running exposure on decentralised venues, and transfer costs and delays between venues. A zero-cost result is invalid.

### CONSTRAINT CRYPTO-VENUE-01
CATEGORY: venue_data_quality
APPLIES_TO: S1, R2, R3, C2, C4
RULE: Treat venue data as unreliable by default: test for wash trading and inflated volume, outages and maintenance gaps, API revisions, stablecoin depegs and symbol remapping. Require cross-venue checks; pin venue, endpoint and version.

### CONSTRAINT CRYPTO-LEV-01
CATEGORY: leverage_financing
APPLIES_TO: S4, S5, C2
RULE: Perpetual and margin positions carry funding payments, liquidation and auto-deleveraging risk under the venue's margin mode. Apply funding at actual intervals, test liquidation on stressed price paths, and treat counterparty and custody risk as a modelled haircut or a hard limit.

### CONSTRAINT CRYPTO-REG-01
CATEGORY: regulatory_compliance
APPLIES_TO: R0, S5, C2
RULE: Check jurisdiction-specific rules on asset classification, licensing, sanctions screening of addresses and venues, tax reporting, market abuse and anti-money-laundering duties. Unresolved questions go to human legal review, never assumed permitted.

### CONSTRAINT CRYPTO-REGIME-01
CATEGORY: regime_definitions
APPLIES_TO: S3, S5, C1, C3
RULE: Define regimes from outcome-independent state variables (volatility, funding or basis level, liquidity or stablecoin-flow state, protocol-cycle indicators) with thresholds fixed on the training window before freeze. Treat structural breaks such as venue collapses as separately documented periods.
