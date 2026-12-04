# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The body below is a snapshot of GitHub label state as of the last merged docs-maintenance PR — it may lag live labels until the next one merges. The `_Generated:` stamp at the top of the generated region dates the snapshot; `git log -1 -- WORK_PLAN.md` finds the merge that wrote it.

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->

<!-- guide:plan-body:start -->
_Generated: 2026-12-04T13:22:13Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#29**: Generate four GF180D MIM specimens for the cryo characterization map *(held: Market requested an operator ruling on the eight standalone density findings for each of specimens 454 and 455 at 9f5765b. The ruling in #238 names cabc29d.)*
- **#220**: refactor(gds): share deterministic GDS save helper in layout.gds *(held: Issue #217 specifies landing this refactor after these overlapping PRs)*
- **#259**: Assign south bidir[2] to oscillator receiver mode with a default pull-down *(held: champion ratification hold)*
- **#275**: docs(spec): confirm the p-channel MOSCAP source mapping *(held: champion merge-risk hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#237**: Move the klt pin in layout/toolchain.json past klayout-tools#8460 so die-scale LVS can finish

## Important

`loom:important`; taken before unlabelled work.

- **#2**: Harness bootstrap: gLayout structure generators + ngspice characterization sweeps
- **#4**: Tape-out: precheck-clean GDS on the wafer.space template by 2026-12-16 *(held)*
- **#90**: Lay out the analog selection switches and route the force/sense buses to the nine analog pads
- **#91**: Run die-level DRC and LVS on the populated chip_top and keep both clean at every integration *(held)*
- **#93**: Five-macro filled die fails the wafer.space precheck: 418 KLayout DRC errors, 12 antenna *(held)*
- **#118**: Nothing tracks the four npfet_01v8 codes (418, 427-429) once #85 closes: decide build-or-cut at the 2026-12-09 freeze *(held)*
- **#190**: Ratify npfet_01v8 -> pfet_03v3 source review for MOSCAP codes 418, 427-429 and remove spec/structure-map.md:22 gate
- **#191**: Build MOSCAP codes 418, 427-429: un-cut bus_interface, rebuild 20-cell moscap_bank, and reconcile selection banks/routing *(held)*
- **#269**: Isolate the oscillator Kelvin return from the shared substrate

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#304**: Verify hosted Evidence behavior for housekeeping PRs, cancellation, and overlapping main pushes

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

- **#90**: Lay out the analog selection switches and route the force/sense buses to the nine analog pads — open PR #223 (unlabeled)
- **#192**: Consolidate ~10 duplicated structure-map table parsers in generators into one reader — open PR #196 (approved)

## In Progress

Issues currently being built (`loom:building`).

- **#142**: A Cut-prefixed structure-map row is labelled dropped by the contract and refused by the meander generator
- **#190**: Ratify npfet_01v8 -> pfet_03v3 source review for MOSCAP codes 418, 427-429 and remove spec/structure-map.md:22 gate
- **#213**: Consolidate seven klt.socket/1 descriptor builders into layout/klt.py
- **#214**: Consolidate four klt socket-check / lef-abstract callers into layout/klt.py
- **#217**: Consolidate 15 deterministic GDS SaveLayoutOptions copies into layout.gds
- **#222**: Consolidate duplicated KLT envelope normalisation and replay storage (array-banks, diodes) into layout/klt.py
- **#234**: Split verification, extraction, DRC, and loading analysis out of layout/selection/route.py
- **#237**: Move the klt pin in layout/toolchain.json past klayout-tools#8460 so die-scale LVS can finish
- **#269**: Isolate the oscillator Kelvin return from the shared substrate
- **#276**: Replace hand-rolled hashlib.sha256(read_bytes()) at 13 sites with layout.records.sha256_file

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#268**: feat(layout): route oscillator and four-terminal Kelvin signals on the full die
- **#286**: Integrate the isolated oscillator Kelvin return into the full carrier
- **#292**: Remove six isolated Metal5 slivers from the populated die power grid
- **#293**: Clear 1,185 dummy-metal findings and close global density on the full carrier
- **#296**: Connect the first isolated-FET signals on the full carrier
- **#299**: Measure global routing congestion in the compact CryoChar core
- **#301**: Verify the current and frequency modes through the real package receiver

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#29**: Generate four GF180D MIM specimens for the cryo characterization map *(held: Market requested an operator ruling on the eight standalone density findings for each of specimens 454 and 455 at 9f5765b. The ruling in #238 names cabc29d.)*
- **#147**: fix(selection): make Dropped the only map-row disposition and refuse Cut in the target column — closes #142
- **#196**: refactor(spec): consolidate the structure-map table parsers into one reader
- **#215**: refactor(klt): consolidate seven klt.socket/1 envelope builders into layout/klt.py — closes #213
- **#216**: refactor(klt): consolidate socket-check and lef-abstract callers — closes #214
- **#220**: refactor(gds): share deterministic GDS save helper in layout.gds — closes #217 *(held: Issue #217 specifies landing this refactor after these overlapping PRs)*
- **#224**: refactor: share KLT envelope rendering and replay storage in layout/klt.py — closes #222
- **#236**: refactor: extract the selection routing's post-build checks into layout/selection/route_verify.py — closes #234
- **#259**: Assign south bidir[2] to oscillator receiver mode with a default pull-down *(held: champion ratification hold)*
- **#265**: Connect 250 static pad controls on the full CryoChar carrier
- **#271**: Route and verify the 103 passive-bank carrier signals
- **#275**: docs(spec): confirm the p-channel MOSCAP source mapping — closes #190 *(held: champion merge-risk hold)*
- **#283**: Close the 428-signal carrier’s native metal and via checks
- **#285**: refactor: use layout.records.sha256_file at 8 unpinned digest sites — closes #276
- **#290**: fix(layout): detect oscillator supply shorts through shared wells

## Proposed

Issues carrying `loom:curated`.

- **#2**: Harness bootstrap: gLayout structure generators + ngspice characterization sweeps *(curated)*
- **#4**: Tape-out: precheck-clean GDS on the wafer.space template by 2026-12-16 *(curated)* *(held)*
- **#90**: Lay out the analog selection switches and route the force/sense buses to the nine analog pads *(curated)*
- **#91**: Run die-level DRC and LVS on the populated chip_top and keep both clean at every integration *(curated)* *(held)*
- **#93**: Five-macro filled die fails the wafer.space precheck: 418 KLayout DRC errors, 12 antenna *(curated)* *(held)*
- **#142**: A Cut-prefixed structure-map row is labelled dropped by the contract and refused by the meander generator *(curated)*
- **#173**: Consolidate FILL_SHA256 / FILL_SOURCE / pinned_fill across the generators *(curated)* *(held)*
- **#190**: Ratify npfet_01v8 -> pfet_03v3 source review for MOSCAP codes 418, 427-429 and remove spec/structure-map.md:22 gate *(curated)*
- **#221**: Consolidate duplicated ngspice runner, reading parser, and CSV replay boilerplate across sim/switch-loading and sim/pad-loading *(curated)* *(held)*
- **#237**: Move the klt pin in layout/toolchain.json past klayout-tools#8460 so die-scale LVS can finish *(curated)*
- **#269**: Isolate the oscillator Kelvin return from the shared substrate *(curated)*
- **#304**: Verify hosted Evidence behavior for housekeeping PRs, cancellation, and overlapping main pushes *(curated)*

## Proposed (Architect / Hermit)

- **#55**: Simplify sim/: generic sim/harness has no consumer besides its own synthetic test *(hermit)* *(held)*
- **#170**: Consolidate the three overlapping PDK digest registries (qualification_pdk.py, ring_inputs.json, cold_start.py) *(hermit)* *(held)*
- **#189**: Remove duplicate klt KLT/run/NATIVE copies in layout/selection and design/bank (finish #137) *(hermit)* *(held)*
- **#199**: Consolidate eight copies of the curated klt lvs request dict into one layout/klt.py builder *(hermit)* *(held)*
- **#202**: Consolidate duplicated klt drc rule-category and native/curated DRC wrappers in design/*/verify.py into layout/klt.py *(hermit)* *(held)*
- **#203**: Factor six fill_partitions.py + density_fill + landing.trim pipelines into layout/selection/landing.py *(hermit)* *(held)*
- **#219**: Consolidate eight hand-rolled LEF macro and pin parsers into layout.lef *(hermit)* *(held)*
- **#225**: Split layout.spot shard-recording tests out of verification/test_layout_toolchain.py *(hermit)* *(held)*
- **#226**: Consolidate six duplicated committed-stream landing-window test suites and switch_banks.over_pins into layout/selection/landing.py *(hermit)* *(held)*
- **#228**: Consolidate eleven LVS match and pin-correspondence checks across ten verifiers into layout/klt.py *(hermit)* *(held)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 4 |
| Very important | 1 |
| Important | 9 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 1 |
| In Progress (`loom:building`) | 10 |
| Held, no other bucket | 14 |
| PRs awaiting review | 7 |
| Approved PRs awaiting merge | 15 |
| Curated | 12 |
| Architect / Hermit proposals | 10 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
