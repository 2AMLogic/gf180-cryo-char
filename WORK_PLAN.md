# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The body below is a snapshot of GitHub label state as of the last merged docs-maintenance PR — it may lag live labels until the next one merges. The `_Generated:` stamp at the top of the generated region dates the snapshot; `git log -1 -- WORK_PLAN.md` finds the merge that wrote it.

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->

<!-- guide:plan-body:start -->
_Generated: 2026-12-04T11:14:35Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#29**: Generate four GF180D MIM specimens for the cryo characterization map *(held: Market requested an operator ruling on the eight standalone density findings for each of specimens 454 and 455 at 9f5765b. The ruling in #238 names cabc29d.)*
- **#220**: refactor(gds): share deterministic GDS save helper in layout.gds *(held: Issue #217 specifies landing this refactor after these overlapping PRs)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#237**: Move the klt pin in layout/toolchain.json past klayout-tools#8460 so die-scale LVS can finish

## Important

`loom:important`; taken before unlabelled work.

- **#2**: Harness bootstrap: gLayout structure generators + ngspice characterization sweeps
- **#4**: Tape-out: precheck-clean GDS on the wafer.space template by 2026-12-16 *(held)*
- **#90**: Lay out the analog selection switches and route the force/sense buses to the nine analog pads
- **#91**: Run die-level DRC and LVS on the populated chip_top and keep both clean at every integration *(held)*
- **#93**: Five-macro filled die fails the wafer.space precheck: 418 KLayout DRC errors, 12 antenna
- **#118**: Nothing tracks the four npfet_01v8 codes (418, 427-429) once #85 closes: decide build-or-cut at the 2026-12-09 freeze *(held)*
- **#190**: Ratify npfet_01v8 -> pfet_03v3 source review for MOSCAP codes 418, 427-429 and remove spec/structure-map.md:22 gate
- **#191**: Build MOSCAP codes 418, 427-429: un-cut bus_interface, rebuild 20-cell moscap_bank, and reconcile selection banks/routing *(held)*
- **#269**: Isolate the oscillator Kelvin return from the shared substrate

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

- **#90**: Lay out the analog selection switches and route the force/sense buses to the nine analog pads — open PR #223 (unlabeled)
- **#192**: Consolidate ~10 duplicated structure-map table parsers in generators into one reader — open PR #196 (approved)

## In Progress

Issues currently being built (`loom:building`).

- **#93**: Five-macro filled die fails the wafer.space precheck: 418 KLayout DRC errors, 12 antenna
- **#142**: A Cut-prefixed structure-map row is labelled dropped by the contract and refused by the meander generator
- **#190**: Ratify npfet_01v8 -> pfet_03v3 source review for MOSCAP codes 418, 427-429 and remove spec/structure-map.md:22 gate
- **#194**: meanders verify.py: recorded reports carry the host PDK path, and streams are not byte-reproducible on macOS
- **#197**: Evidence run time grew from 40 s to 317 s in three days: find the slow tests and parallelise
- **#213**: Consolidate seven klt.socket/1 descriptor builders into layout/klt.py
- **#214**: Consolidate four klt socket-check / lef-abstract callers into layout/klt.py
- **#217**: Consolidate 15 deterministic GDS SaveLayoutOptions copies into layout.gds
- **#222**: Consolidate duplicated KLT envelope normalisation and replay storage (array-banks, diodes) into layout/klt.py
- **#227**: Split shard recording and die-pointer management out of layout/spot.py
- **#234**: Split verification, extraction, DRC, and loading analysis out of layout/selection/route.py
- **#237**: Move the klt pin in layout/toolchain.json past klayout-tools#8460 so die-scale LVS can finish
- **#269**: Isolate the oscillator Kelvin return from the shared substrate
- **#272**: Reconcile oscillator-bank placement clearance with the current trial controller
- **#276**: Replace hand-rolled hashlib.sha256(read_bytes()) at 13 sites with layout.records.sha256_file
- **#277**: Prevent load_cells from silently returning PCells from a different PDK root
- **#291**: Align Pen.label with the documented bare-layer shorthand

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#215**: refactor(klt): consolidate seven klt.socket/1 envelope builders into layout/klt.py
- **#216**: refactor(klt): consolidate socket-check and lef-abstract callers
- **#255**: Place the powered 34-macro core in the shuttle frame and prepare the carrier route
- **#268**: feat(layout): route oscillator and four-terminal Kelvin signals on the full die
- **#286**: Integrate the isolated oscillator Kelvin return into the full carrier
- **#294**: fix: accept bare layer numbers in Pen.label
- **#296**: Connect the first isolated-FET signals on the full carrier

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#29**: Generate four GF180D MIM specimens for the cryo characterization map *(held: Market requested an operator ruling on the eight standalone density findings for each of specimens 454 and 455 at 9f5765b. The ruling in #238 names cabc29d.)*
- **#147**: fix(selection): make Dropped the only map-row disposition and refuse Cut in the target column — closes #142
- **#196**: refactor(spec): consolidate the structure-map table parsers into one reader
- **#220**: refactor(gds): share deterministic GDS save helper in layout.gds — closes #217 *(held: Issue #217 specifies landing this refactor after these overlapping PRs)*
- **#224**: refactor: share KLT envelope rendering and replay storage in layout/klt.py — closes #222
- **#231**: refactor: extract shard recording into layout/spot_record.py — closes #227
- **#236**: refactor: extract the selection routing's post-build checks into layout/selection/route_verify.py — closes #234
- **#250**: fix(layout): clear the five-macro die’s two antenna nets with Metal4 jumpers
- **#265**: Connect 250 static pad controls on the full CryoChar carrier
- **#271**: Route and verify the 103 passive-bank carrier signals
- **#275**: docs(spec): confirm the p-channel MOSCAP source mapping — closes #190
- **#278**: ci: shard Evidence tests by module and report the slowest tests — closes #197
- **#279**: fix(bank): move trial origin 5 um north to clear routed controller — closes #272
- **#281**: fix(layout): reject PCell imports from a different PDK root — closes #277
- **#283**: Close the 428-signal carrier’s native metal and via checks
- **#285**: refactor: use layout.records.sha256_file at 8 unpinned digest sites — closes #276
- **#290**: fix(layout): detect oscillator supply shorts through shared wells

## Proposed

Issues carrying `loom:curated`.

- **#2**: Harness bootstrap: gLayout structure generators + ngspice characterization sweeps *(curated)*
- **#4**: Tape-out: precheck-clean GDS on the wafer.space template by 2026-12-16 *(curated)* *(held)*
- **#90**: Lay out the analog selection switches and route the force/sense buses to the nine analog pads *(curated)*
- **#91**: Run die-level DRC and LVS on the populated chip_top and keep both clean at every integration *(curated)* *(held)*
- **#93**: Five-macro filled die fails the wafer.space precheck: 418 KLayout DRC errors, 12 antenna *(curated)*
- **#142**: A Cut-prefixed structure-map row is labelled dropped by the contract and refused by the meander generator *(curated)*
- **#173**: Consolidate FILL_SHA256 / FILL_SOURCE / pinned_fill across the generators *(curated)* *(held)*
- **#190**: Ratify npfet_01v8 -> pfet_03v3 source review for MOSCAP codes 418, 427-429 and remove spec/structure-map.md:22 gate *(curated)*
- **#194**: meanders verify.py: recorded reports carry the host PDK path, and streams are not byte-reproducible on macOS *(curated)*
- **#197**: Evidence run time grew from 40 s to 317 s in three days: find the slow tests and parallelise *(curated)*
- **#221**: Consolidate duplicated ngspice runner, reading parser, and CSV replay boilerplate across sim/switch-loading and sim/pad-loading *(curated)* *(held)*
- **#227**: Split shard recording and die-pointer management out of layout/spot.py *(curated)*
- **#237**: Move the klt pin in layout/toolchain.json past klayout-tools#8460 so die-scale LVS can finish *(curated)*
- **#269**: Isolate the oscillator Kelvin return from the shared substrate *(curated)*
- **#272**: Reconcile oscillator-bank placement clearance with the current trial controller *(curated)*
- **#277**: Prevent load_cells from silently returning PCells from a different PDK root *(curated)*
- **#291**: Align Pen.label with the documented bare-layer shorthand *(curated)*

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
| Operator merge-risk holds | 2 |
| Very important | 1 |
| Important | 9 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 17 |
| Held, no other bucket | 13 |
| PRs awaiting review | 7 |
| Approved PRs awaiting merge | 17 |
| Curated | 17 |
| Architect / Hermit proposals | 10 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
