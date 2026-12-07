# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The body below is a snapshot of GitHub label state as of the last merged docs-maintenance PR — it may lag live labels until the next one merges. The `_Generated:` stamp at the top of the generated region dates the snapshot; `git log -1 -- WORK_PLAN.md` finds the merge that wrote it.

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->

<!-- guide:plan-body:start -->
_Generated: 2026-12-07T11:49:30Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#408**: chore(signoff): drop the 14 analog-bench entries from item 10 so bench edits stop staling it *(held: champion merge-risk hold)*
- **#413**: feat(flow): read the isolated FETs back per terminal with an open-branch control *(held: champion merge-risk hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#330**: Route the isolated FETs and transistor arrays by 2026-12-08 or cut them

## Important

`loom:important`; taken before unlabelled work.

- **#4**: Tape-out: precheck-clean GDS on the wafer.space template by 2026-12-16 *(held)*
- **#90**: Lay out the analog selection switches and route the force/sense buses to the nine analog pads
- **#269**: Isolate the oscillator Kelvin return from the shared substrate
- **#274**: Record the December 9 design freeze so post-freeze work can start *(held)*
- **#288**: Clear inherited dummy metal around routed carrier signals and verify die-level fill
- **#295**: Route and read back the isolated and native MOS specimen contacts on the full carrier
- **#300**: Route the sixteen controller signals to the package pads on the full carrier *(held)*
- **#307**: Route the full metal RC loading sweep for PR #223 to a Spot-enabled worker *(held)*
- **#312**: Add a generator for the isolated-return oscillator bank before tape-out *(held)*
- **#405**: Deliver the device characterization structures as one clean, compact block for the shared Run 3 die

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

- **#90**: Lay out the analog selection switches and route the force/sense buses to the nine analog pads — open PR #223 (held)

## In Progress

Issues currently being built (`loom:building`).

- **#228**: Consolidate eleven LVS match and pin-correspondence checks across ten verifiers into layout/klt.py
- **#269**: Isolate the oscillator Kelvin return from the shared substrate
- **#288**: Clear inherited dummy metal around routed carrier signals and verify die-level fill
- **#295**: Route and read back the isolated and native MOS specimen contacts on the full carrier
- **#330**: Route the isolated FETs and transistor arrays by 2026-12-08 or cut them
- **#388**: Remove the private klt DRC, extract and rule-category copies in layout/selection (finish #189, #202, #208)
- **#391**: Drop the 14 analog-bench entries from the item 10 hygiene inventory so bench edits stop staling the attestation
- **#396**: Record a selector bench with the controller driving the routed enable nets, and qualify the switched F2/S2 package current on it
- **#405**: Deliver the device characterization structures as one clean, compact block for the shared Run 3 die
- **#417**: test(verification): carrier stage-selection failure diff is slow when net order differs

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#402**: feat(flow): clear shared-master dummy metal at every placement and record the carrier census
- **#416**: feat(layout): deliver cryo_char_block, the device characterization block for the shared Run 3 die
- **#418**: test(verification): check carrier net order before comparing route entries

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#393**: refactor(selection): share the klt DRC, extract and category calls
- **#408**: chore(signoff): drop the 14 analog-bench entries from item 10 so bench edits stop staling it — closes #391 *(held: champion merge-risk hold)*
- **#413**: feat(flow): read the isolated FETs back per terminal with an open-branch control — closes #295 *(held: champion merge-risk hold)*

## Proposed

Issues carrying `loom:curated`.

- **#4**: Tape-out: precheck-clean GDS on the wafer.space template by 2026-12-16 *(curated)* *(held)*
- **#90**: Lay out the analog selection switches and route the force/sense buses to the nine analog pads *(curated)*
- **#173**: Consolidate FILL_SHA256 / FILL_SOURCE / pinned_fill across the generators *(curated)* *(held)*
- **#203**: Factor six fill_partitions.py + density_fill + landing.trim pipelines into layout/selection/landing.py *(curated)* *(held)*
- **#221**: Consolidate duplicated ngspice runner, reading parser, and CSV replay boilerplate across sim/switch-loading and sim/pad-loading *(curated)* *(held)*
- **#228**: Consolidate eleven LVS match and pin-correspondence checks across ten verifiers into layout/klt.py *(curated)*
- **#269**: Isolate the oscillator Kelvin return from the shared substrate *(curated)*
- **#288**: Clear inherited dummy metal around routed carrier signals and verify die-level fill *(curated)*
- **#295**: Route and read back the isolated and native MOS specimen contacts on the full carrier *(curated)*
- **#312**: Add a generator for the isolated-return oscillator bank before tape-out *(curated)* *(held)*
- **#330**: Route the isolated FETs and transistor arrays by 2026-12-08 or cut them *(curated)*
- **#396**: Record a selector bench with the controller driving the routed enable nets, and qualify the switched F2/S2 package current on it *(curated)*
- **#405**: Deliver the device characterization structures as one clean, compact block for the shared Run 3 die *(curated)*
- **#417**: test(verification): carrier stage-selection failure diff is slow when net order differs *(curated)*

## Proposed (Architect / Hermit)

- **#55**: Simplify sim/: generic sim/harness has no consumer besides its own synthetic test *(hermit)* *(held)*
- **#170**: Consolidate the three overlapping PDK digest registries (qualification_pdk.py, ring_inputs.json, cold_start.py) *(hermit)* *(held)*
- **#225**: Split layout.spot shard-recording tests out of verification/test_layout_toolchain.py *(hermit)* *(held)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 2 |
| Very important | 1 |
| Important | 10 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 10 |
| Held, no other bucket | 7 |
| PRs awaiting review | 3 |
| Approved PRs awaiting merge | 3 |
| Curated | 14 |
| Architect / Hermit proposals | 3 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
