# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The body below is a snapshot of GitHub label state as of the last merged docs-maintenance PR — it may lag live labels until the next one merges. The `_Generated:` stamp at the top of the generated region dates the snapshot; `git log -1 -- WORK_PLAN.md` finds the merge that wrote it.

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->

<!-- guide:plan-body:start -->
_Generated: 2026-11-30T01:30:00Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#42**: chore: resync installed Loom surfaces *(held)*
- **#44**: Connect the cryo controller to the five-macro shuttle power grid *(held)*
- **#48**: Connect and physically verify all 18 cryo shuttle supply bonds *(held)*
- **#51**: Stream the controller and four MIM specimens into the configured cryo shuttle frame *(held)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

_None._

## Important

`loom:important`; taken before unlabelled work.

- **#2**: Harness bootstrap: gLayout structure generators + ngspice characterization sweeps
- **#4**: Tape-out: precheck-clean GDS on the wafer.space template by 2026-12-16 *(held)*
- **#50**: Integrate the routed controller and four MIM specimens into one verifiable shuttle GDS

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#56**: Readout LVS evidence: pin top-level pin anchoring in check_lvs.verify, and tie the as-built reference to item 1's netlist in-repo

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#23**: Recover low-voltage ring captures with the routed GF180 level shifter
- **#27**: Route and characterize all three GF180D cryo oscillator core layouts
- **#28**: Isolate the physical ring readout and measure its VRO current error
- **#57**: fix: require anchored top-level pins in check_lvs.verify and state LVS reference scope

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#42**: chore: resync installed Loom surfaces *(held)*
- **#44**: Connect the cryo controller to the five-macro shuttle power grid *(held)*
- **#48**: Connect and physically verify all 18 cryo shuttle supply bonds *(held)*
- **#51**: Stream the controller and four MIM specimens into the configured cryo shuttle frame *(held)*

## Proposed

Issues carrying `loom:curated`.

- **#2**: Harness bootstrap: gLayout structure generators + ngspice characterization sweeps *(curated)*
- **#4**: Tape-out: precheck-clean GDS on the wafer.space template by 2026-12-16 *(curated)* *(held)*
- **#54**: Pin the Icarus Verilog version used by the evidence workflow *(curated)*
- **#56**: Readout LVS evidence: pin top-level pin anchoring in check_lvs.verify, and tie the as-built reference to item 1's netlist in-repo *(curated)*

## Proposed (Architect / Hermit)

- **#17**: Route the GF180D digital readout macro and account for all nine clock inputs *(architect)* *(held)*
- **#55**: Simplify sim/: generic sim/harness has no consumer besides its own synthetic test *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 4 |
| Very important | 0 |
| Important | 3 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 1 |
| Held, no other bucket | 5 |
| PRs awaiting review | 4 |
| Approved PRs awaiting merge | 4 |
| Curated | 4 |
| Architect / Hermit proposals | 2 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
