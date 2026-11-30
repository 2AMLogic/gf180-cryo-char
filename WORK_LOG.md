# Work Log

Chronological record of merged PRs and closed issues, maintained by the Guide role.

## Archives

_None yet._

## Entries

### 2026-11-30

- **PR #19**: Verify GF180D readout signal and rail connectivity against the routed layout
- **PR #18**: Deliver the routed GF180D readout macro and measure its clock limits

### 2026-11-29

- **PR #47**: feat: ratify the GF180 port of the NIST MPW-5 characterization tile
- **PR #39**: refactor: drive both record writers from STAGES and route artifact_put through klt
- **PR #16**: Deliver the eight ring dividers and synthesized GF180D controller
- **PR #14**: Reproduce analog pad and switch measurements against the shuttle PDK
- **PR #12**: Implement the characterization selector and verify all 1,024 addresses
- **PR #9**: Ratify the GF180 port of the NIST MPW-5 characterization tile
- **Issue #15** (closed): Implement the eight ring dividers and synthesize the GF180D digital controller
- **Issue #13** (closed): Ship the analog pad and switch reference benches against the shuttle PDK
- **Issue #11** (closed): Implement and verify the characterization address selector
- **Issue #53** (closed): Define the minimum demo-size shuttle variant of the characterization tile
- **Issue #1** (closed): Ratify the target spec
- **Issue #46** (closed): Open the independently submitted freeze-spec PR at the operator-ratified commit
- **Issue #38** (closed): Simplify layout/spot.py and layout/records.py: deduplicate shard recording, klt wrapper, and dead helpers

### 2026-11-28

- **PR #33**: Generate and extract a power mesh around the four Kelvin specimens
- **PR #41**: refactor: return the pins from toolchain_pin's check report
- **Issue #40** (closed): check_pins() reads layout/toolchain.json twice: have toolchain_pin report and return the pins together

### 2026-11-27

- **PR #36**: refactor: share layout job bootstrap and extract summary.py helper
- **Issue #35** (closed): Consolidate duplicated bootstrap and inline Python summary builders in layout/jobs/
- **Issue #37** (closed): config-resolver still exceeds jq's single-argument limit: defaults.json is 208 KB again (recurrence of #25)

### 2026-11-26

- **PR #32**: Measure where the prechecked template power grid blocks all four MIM macros
- **PR #31**: Provide four-wire routing access to all four GF180D MIM specimens
- **PR #30**: docs: add the test sha-literal step to the pin-bump recipe
- **PR #24**: fix: fail the die gate when a precheck or PDK pin moves without a new record
- **PR #20**: feat: build the wafer.space template on the Spot fleet and record its precheck evidence
- **PR #8**: Exercise harness evidence in CI and attest mixed-signal T1 item 10
- **PR #6**: Establish the mixed-signal T1 signoff baseline
- **Issue #26** (closed): layout/README.md pin-bump recipe omits the hardcoded pin shas in test_committed_pins_validate
- **Issue #21** (closed): Die gate does not re-require precheck when only the toolchain pin moves
- **Issue #25** (closed): create-pr.sh exits 126: config-resolver passes a 208 KB defaults.json to jq as one argument
- **Issue #7** (closed): Check the simulation harness and evidence format in CI for T1 item 10
- **Issue #5** (closed): Establish the mixed-signal T1 baseline with the pinned signoff grader
