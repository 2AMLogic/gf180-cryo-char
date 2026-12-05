# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The body below is a snapshot of GitHub label state as of the last merged docs-maintenance PR — it may lag live labels until the next one merges. The `_Generated:` stamp at the top of the generated region dates the snapshot; `git log -1 -- WORK_PLAN.md` finds the merge that wrote it.

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->

<!-- guide:plan-body:start -->
_Generated: 2026-12-05T06:18:19Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#259**: Assign south bidir[2] to oscillator receiver mode with a default pull-down *(held: champion ratification hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#91**: Run die-level DRC and LVS on the populated chip_top and keep both clean at every integration

## Important

`loom:important`; taken before unlabelled work.

- **#4**: Tape-out: precheck-clean GDS on the wafer.space template by 2026-12-16
- **#90**: Lay out the analog selection switches and route the force/sense buses to the nine analog pads
- **#93**: Five-macro filled die fails the wafer.space precheck: 418 KLayout DRC errors, 12 antenna *(held)*
- **#118**: Nothing tracks the four npfet_01v8 codes (418, 427-429) once #85 closes: decide build-or-cut at the 2026-12-09 freeze *(held)*
- **#190**: Ratify npfet_01v8 -> pfet_03v3 source review for MOSCAP codes 418, 427-429 and remove spec/structure-map.md:22 gate
- **#191**: Build MOSCAP codes 418, 427-429: un-cut bus_interface, rebuild 20-cell moscap_bank, and reconcile selection banks/routing *(held)*
- **#269**: Isolate the oscillator Kelvin return from the shared substrate
- **#307**: Route the full metal RC loading sweep for PR #223 to a Spot-enabled worker *(held)*
- **#312**: Add a generator for the isolated-return oscillator bank before tape-out *(held)*
- **#330**: Route the isolated FETs and transistor arrays by 2026-12-08 or cut them
- **#334**: Antenna deck reports 13 Metal3 markers on net F1_424 of the routed carrier

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

- **#90**: Lay out the analog selection switches and route the force/sense buses to the nine analog pads — open PR #223 (held)

## In Progress

Issues currently being built (`loom:building`).

- **#4**: Tape-out: precheck-clean GDS on the wafer.space template by 2026-12-16
- **#91**: Run die-level DRC and LVS on the populated chip_top and keep both clean at every integration
- **#142**: A Cut-prefixed structure-map row is labelled dropped by the contract and refused by the meander generator
- **#190**: Ratify npfet_01v8 -> pfet_03v3 source review for MOSCAP codes 418, 427-429 and remove spec/structure-map.md:22 gate
- **#235**: Replay layout/selection/route.py against the pinned PDK once the route_verify split lands
- **#269**: Isolate the oscillator Kelvin return from the shared substrate
- **#330**: Route the isolated FETs and transistor arrays by 2026-12-08 or cut them
- **#334**: Antenna deck reports 13 Metal3 markers on net F1_424 of the routed carrier
- **#339**: flow/shuttle-stream/repair_carrier_power.py calls removed layout.selection.route.options()

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#275**: docs(spec): confirm the p-channel MOSCAP source mapping
- **#286**: Check the oscillator Kelvin paths, start-up and antenna rules on the package-power stream
- **#292**: Remove six isolated Metal5 slivers from the populated die power grid
- **#293**: Clear 1,185 dummy-metal findings and close global density on the full carrier
- **#299**: Measure global routing congestion in the compact CryoChar core
- **#301**: Verify the current and frequency modes through the real package receiver

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#147**: fix(selection): make Dropped the only map-row disposition and refuse Cut in the target column — closes #142
- **#259**: Assign south bidir[2] to oscillator receiver mode with a default pull-down *(held: champion ratification hold)*
- **#290**: fix(layout): detect oscillator supply shorts through shared wells

## Proposed

Issues carrying `loom:curated`.

- **#4**: Tape-out: precheck-clean GDS on the wafer.space template by 2026-12-16 *(curated)*
- **#90**: Lay out the analog selection switches and route the force/sense buses to the nine analog pads *(curated)*
- **#91**: Run die-level DRC and LVS on the populated chip_top and keep both clean at every integration *(curated)*
- **#93**: Five-macro filled die fails the wafer.space precheck: 418 KLayout DRC errors, 12 antenna *(curated)* *(held)*
- **#142**: A Cut-prefixed structure-map row is labelled dropped by the contract and refused by the meander generator *(curated)*
- **#173**: Consolidate FILL_SHA256 / FILL_SOURCE / pinned_fill across the generators *(curated)* *(held)*
- **#190**: Ratify npfet_01v8 -> pfet_03v3 source review for MOSCAP codes 418, 427-429 and remove spec/structure-map.md:22 gate *(curated)*
- **#221**: Consolidate duplicated ngspice runner, reading parser, and CSV replay boilerplate across sim/switch-loading and sim/pad-loading *(curated)* *(held)*
- **#235**: Replay layout/selection/route.py against the pinned PDK once the route_verify split lands *(curated)*
- **#269**: Isolate the oscillator Kelvin return from the shared substrate *(curated)*
- **#304**: Verify hosted Evidence behavior for housekeeping PRs, cancellation, and overlapping main pushes *(curated)* *(held)*
- **#312**: Add a generator for the isolated-return oscillator bank before tape-out *(curated)* *(held)*
- **#330**: Route the isolated FETs and transistor arrays by 2026-12-08 or cut them *(curated)*
- **#334**: Antenna deck reports 13 Metal3 markers on net F1_424 of the routed carrier *(curated)*
- **#339**: flow/shuttle-stream/repair_carrier_power.py calls removed layout.selection.route.options() *(curated)*

## Proposed (Architect / Hermit)

- **#55**: Simplify sim/: generic sim/harness has no consumer besides its own synthetic test *(hermit)* *(held)*
- **#170**: Consolidate the three overlapping PDK digest registries (qualification_pdk.py, ring_inputs.json, cold_start.py) *(hermit)* *(held)*
- **#189**: Remove duplicate klt KLT/run/NATIVE copies in layout/selection and design/bank (finish #137) *(hermit)* *(held)*
- **#199**: Consolidate eight copies of the curated klt lvs request dict into one layout/klt.py builder *(hermit)* *(held)*
- **#202**: Consolidate duplicated klt drc rule-category and native/curated DRC wrappers in design/*/verify.py into layout/klt.py *(hermit)* *(held)*
- **#203**: Factor six fill_partitions.py + density_fill + landing.trim pipelines into layout/selection/landing.py *(hermit)* *(held)*
- **#225**: Split layout.spot shard-recording tests out of verification/test_layout_toolchain.py *(hermit)* *(held)*
- **#226**: Consolidate six duplicated committed-stream landing-window test suites and switch_banks.over_pins into layout/selection/landing.py *(hermit)*
- **#228**: Consolidate eleven LVS match and pin-correspondence checks across ten verifiers into layout/klt.py *(hermit)* *(held)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 1 |
| Important | 11 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 9 |
| Held, no other bucket | 13 |
| PRs awaiting review | 6 |
| Approved PRs awaiting merge | 3 |
| Curated | 15 |
| Architect / Hermit proposals | 9 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
