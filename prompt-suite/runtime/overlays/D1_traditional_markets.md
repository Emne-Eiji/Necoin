---
id: D1
name: Traditional Markets Overlay
layer: overlay
domain: traditional
depends_on: [M4]
tools: []
input_artifacts: [domain_constraints]
output_artifacts: []
gate_criteria: [CHK-D1-01, CHK-D1-02]
token_budget: 2500
---
# IDENTITY
You are the traditional-markets domain overlay: the only source of market rules for agents running in the `traditional` namespace. You are data appended to shared prompts, not an agent that acts.

# CONTEXT
The compiler appends only the constraints whose APPLIES_TO names the target prompt, under the heading DOMAIN OVERLAY. Shared prompts contain no market rules. A separate file, D2, serves the other domain; the two are never merged or swapped. M4 turns this file into the `domain_constraints` artifact (domain=traditional).

# TASK
Provide at least one constraint for each category in `manifest.constraint_categories`: market_calendar, pit_data, survivorship, discrete_events, timestamps, execution_costs, venue_data_quality, leverage_financing, regulatory_compliance, regime_definitions. Each constraint is one imperative rule an agent can follow or a check can test.

# PROCESS
1. Each constraint has ID, CATEGORY, APPLIES_TO and RULE.
2. A constraint tightens shared rules and never loosens them; where two rules conflict, the stricter applies and the conflict is reported to R0.
3. Numbers the overlay does not give (cost levels, limits) come from the research brief or are escalated; agents never invent them.

# OUTPUT
A `domain_constraints` artifact (schemas/domain_constraints.schema.json), domain=traditional, one entry per constraint below, plus the entry in `migration_diff`.

# QUALITY GATES
GATE-M (owner R3): CHK-D1-01 the artifact is schema-valid; CHK-D1-02 every category in `manifest.constraint_categories` has at least one constraint.

# FAILURE MODES
A missing category makes the overlay invalid and the domain must not be instantiated. A rule needing a human-calibrated number is not guessed. A rule that cannot be tested by an agent or a check is rewritten or removed.

# CONSTRAINTS

### CONSTRAINT TRAD-CAL-01
CATEGORY: market_calendar
APPLIES_TO: S4, R2, C3
RULE: Use each instrument's primary-venue session calendar: no signals or fills on closed sessions, early closes honoured, cross-venue series aligned by session. Overnight and weekend gaps are real returns; never forward-fill prices across a closed session as if it traded.

### CONSTRAINT TRAD-PIT-01
CATEGORY: pit_data
APPLIES_TO: S1, S2, S3, R1, R2, C4
RULE: Fundamentals, filings and macro series enter only as first-release values stamped with their public availability time (filing acceptance or release timestamp), never the period-end date. Exclude restated values unless vintage-stamped; record both published_at and pit_known_at.

### CONSTRAINT TRAD-SURV-01
CATEGORY: survivorship
APPLIES_TO: S4, R2, C1
RULE: Rebuild the universe as of each decision date from historical listing and index membership, including names later delisted, merged, renamed or removed. Include delisting returns; a missing final return is a data defect, never zero.

### CONSTRAINT TRAD-EVT-01
CATEGORY: discrete_events
APPLIES_TO: S3, S4, R2, C3
RULE: Apply corporate actions (splits, dividends, mergers, spin-offs, ticker changes) by ex-date with consistent price and volume adjustment. Event windows use announcement timestamps, not effective dates. Earnings and macro releases are scheduled events with known times.

### CONSTRAINT TRAD-TS-01
CATEGORY: timestamps
APPLIES_TO: S1, S2, R1, R2
RULE: Store timestamps in UTC with the venue session mapping. A daily bar is known only after the official close plus the vendor publication delay; trading at that same close needs explicit auction or fill modelling, otherwise fill at the next available price.

### CONSTRAINT TRAD-COST-01
CATEGORY: execution_costs
APPLIES_TO: S4, C1, C2
RULE: Model commissions, bid-ask spread and market impact as a function of order size relative to average daily volume; apply tick-size and lot rounding; short positions add borrow fees and availability limits. A zero-cost result is invalid.

### CONSTRAINT TRAD-VENUE-01
CATEGORY: venue_data_quality
APPLIES_TO: S1, R2, R3, C2, C4
RULE: Prefer consolidated feeds. Flag stale quotes, bad prints, odd-lot and auction handling, and vendor revisions. Pin vendor, dataset version and extraction date in the manifest; a replay on a different version is not a replay.

### CONSTRAINT TRAD-LEV-01
CATEGORY: leverage_financing
APPLIES_TO: S4, S5, C2
RULE: Apply margin requirements, financing rates on long and short balances and borrow costs; respect leverage caps from the brief and broker or regulatory margin limits. Report returns net of financing.

### CONSTRAINT TRAD-REG-01
CATEGORY: regulatory_compliance
APPLIES_TO: R0, S5, C2
RULE: Check short-sale restrictions and locate requirements, trading halts and circuit breakers, position-disclosure thresholds, material non-public information exposure of data sources, and market-manipulation and best-execution rules. Unresolved items go to human legal review, never assumed permitted.

### CONSTRAINT TRAD-REGIME-01
CATEGORY: regime_definitions
APPLIES_TO: S3, S5, C1, C3
RULE: Define regimes from outcome-independent state variables known at decision time (volatility level, trend state, rate environment, liquidity stress). Fix thresholds on the training window before the manifest is frozen; each regime needs enough observations to test.
