# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The body below is a snapshot of GitHub label state as of the last merged docs-maintenance PR — it may lag live labels until the next one merges. The `_Generated:` stamp at the top of the generated region dates the snapshot; `git log -1 -- WORK_PLAN.md` finds the merge that wrote it.

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->

<!-- guide:plan-body:start -->
_Generated: 2026-12-01T03:59:50Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#79**: docs(spec): ratify decision 0002 as V2A and strike the V2B row *(held: champion ratification hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#64**: Track ratification of spec decision 0002 (VRO operating window) before the December 9 freeze

## Important

`loom:important`; taken before unlabelled work.

- **#2**: Harness bootstrap: gLayout structure generators + ngspice characterization sweeps
- **#4**: Tape-out: precheck-clean GDS on the wafer.space template by 2026-12-16 *(held)*
- **#90**: Lay out the analog selection switches and route the force/sense buses to the nine analog pads
- **#91**: Run die-level DRC and LVS on the populated chip_top and keep both clean at every integration

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#64**: Track ratification of spec decision 0002 (VRO operating window) before the December 9 freeze
- **#90**: Lay out the analog selection switches and route the force/sense buses to the nine analog pads
- **#91**: Run die-level DRC and LVS on the populated chip_top and keep both clean at every integration
- **#93**: Five-macro filled die fails the wafer.space precheck: 418 KLayout DRC errors, 12 antenna
- **#127**: Reconcile spec/structure-map.md and bus-interface.json with the meander cut of codes 468, 474, 481
- **#142**: A Cut-prefixed structure-map row is labelled dropped by the contract and refused by the meander generator
- **#150**: Dummy density fill covers the declared Metal2 pins and landing windows of sw_bank_00..sw_bank_62
- **#159**: Die-check gate ratchets on 'any record exists', so committing a failing die-check record reds main
- **#160**: design/meanders recorded reports: host-absolute leaves remain, and normalise() silently depends on klt's JSON writer format

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#124**: feat: add complementary bank and member enable outputs to the selector

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#79**: docs(spec): ratify decision 0002 as V2A and strike the V2B row — closes #64, #80 *(held: champion ratification hold)*

## Proposed

Issues carrying `loom:curated`.

- **#2**: Harness bootstrap: gLayout structure generators + ngspice characterization sweeps *(curated)*
- **#4**: Tape-out: precheck-clean GDS on the wafer.space template by 2026-12-16 *(curated)* *(held)*
- **#64**: Track ratification of spec decision 0002 (VRO operating window) before the December 9 freeze *(curated)*
- **#90**: Lay out the analog selection switches and route the force/sense buses to the nine analog pads *(curated)*
- **#91**: Run die-level DRC and LVS on the populated chip_top and keep both clean at every integration *(curated)*
- **#93**: Five-macro filled die fails the wafer.space precheck: 418 KLayout DRC errors, 12 antenna *(curated)*
- **#119**: Decoder must supply the switch banks' complementary controls: bank_enable_b and member_enable_b *(curated)* *(held)*
- **#127**: Reconcile spec/structure-map.md and bus-interface.json with the meander cut of codes 468, 474, 481 *(curated)*
- **#137**: Consolidate duplicated klt helpers (sha, run, KLT, native_options) across design/*/verify.py *(curated)*
- **#142**: A Cut-prefixed structure-map row is labelled dropped by the contract and refused by the meander generator *(curated)*
- **#150**: Dummy density fill covers the declared Metal2 pins and landing windows of sw_bank_00..sw_bank_62 *(curated)*
- **#159**: Die-check gate ratchets on 'any record exists', so committing a failing die-check record reds main *(curated)*
- **#160**: design/meanders recorded reports: host-absolute leaves remain, and normalise() silently depends on klt's JSON writer format *(curated)*

## Proposed (Architect / Hermit)

- **#55**: Simplify sim/: generic sim/harness has no consumer besides its own synthetic test *(hermit)* *(held)*
- **#137**: Consolidate duplicated klt helpers (sha, run, KLT, native_options) across design/*/verify.py *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 1 |
| Important | 4 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 9 |
| Held, no other bucket | 6 |
| PRs awaiting review | 1 |
| Approved PRs awaiting merge | 1 |
| Curated | 13 |
| Architect / Hermit proposals | 2 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
