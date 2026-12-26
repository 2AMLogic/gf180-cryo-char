# Work Log

Chronological record of merged PRs and closed issues, maintained by the Guide role.
Older days rotate into `work_log/` once they pass the archive cutoff.

## Archives

_None yet._

## Entries

### 2026-12-25

- **PR #481**: test: verify the routed controller with fast and slow SDF delays
- **PR #458**: docs: record A.5 delivery of the RO_READ route in Decision 0005
- **Issue #476** (closed): Re-run the selector and ring-readout benches on the routed controller with SDF timing (digital T1 item 7)
- **Issue #457** (closed): spec/0005 still calls the shared-die ro_read_o route open after A.5 wired it
- **PR #479**: signoff: bind the controller DRC report as digital T1 item 3, with coverage limits
- **Issue #477** (closed): Bind the routed controller's clean DRC report as digital T1 item 3, with its coverage limits stated

### 2026-12-23

- **PR #474**: refactor: consolidate the density-fill pin into layout/fill_pin.py
- **Issue #173** (closed): Consolidate FILL_SHA256 / FILL_SOURCE / pinned_fill across the generators
- **PR #466**: Bump Repo Skills 0.29.20 -> 0.29.29

### 2026-12-22

- **PR #470**: refactor: share archived carrier route fixtures across replay tests
- **Issue #468** (closed): Share the archived carrier route replay setup across three verification modules
- **PR #465**: refactor: share one block controller RTL emitter between v1 and v2
- **Issue #464** (closed): Share the block controller RTL emitter between v1 and v2

### 2026-12-21

- **PR #463**: fix: stop build_v1 main() from shadowing the v1_contract helper
- **Issue #462** (closed): Compact v1 block generator exits before routing because main shadows v1_contract
- **Issue #401** (closed): flow/shuttle-stream carrier Kelvin drivers reach two removed helpers: route.options (on main) and switch_banks.matched (arriving with #386)
- **PR #393**: refactor(selection): share the klt DRC, extract and category calls
- **Issue #388** (closed): Remove the private klt DRC, extract and rule-category copies in layout/selection (finish #189, #202, #208)
- **PR #386**: fix(klt): share one LVS match check and close four pin-check gaps
- **Issue #228** (closed): Consolidate eleven LVS match and pin-correspondence checks across ten verifiers into layout/klt.py
- **PR #456**: fix: align oscillator contracts with delivered wiring
- **Issue #454** (closed): v2 block contract lists delivered oscillator routes as open
- **PR #453**: docs: write the roadmap
- **PR #451**: docs: point the README layout preview at the shared Run 3 A.5 die
- **Issue #326** (closed): Point the README layout preview at the published shared Run 3 die
- **PR #450**: feat(flow): feed the generated oscillator bank to carrier placement
- **PR #449**: feat(sim): drive the pad-loading experiment through sim/harness
- **Issue #312** (closed): Use the generated isolated-return oscillator bank in carrier placement
- **Issue #300** (closed): Route the sixteen controller signals to the package pads on the full carrier
- **Issue #55** (closed): Simplify sim/: generic sim/harness has no consumer besides its own synthetic test

### 2026-12-19

- **PR #447**: test(block): hold the delivered v2 block to the 1,040 array nets
- **Issue #330** (closed): Route the isolated FETs and transistor arrays by 2026-12-08 or cut them

### 2026-12-17

- **PR #445**: Bump Repo Skills 0.27.8 -> 0.29.20

### 2026-12-15

- **PR #443**: refactor(sim): consolidate the PDK digest pins into one registry
- **Issue #170** (closed): Consolidate the three overlapping PDK digest registries (qualification_pdk.py, ring_inputs.json, cold_start.py)
- **PR #440**: feat(array-banks): convert 13 array_nnative cells to thin-oxide native-Vt NMOS (Decision 0007)

### 2026-12-13

- **PR #437**: refactor(sim): share ngspice runner, reading parser, and CSV replay
- **PR #438**: refactor: share GF180 fill_stream pipeline in landing.py
- **Issue #221** (closed): Consolidate duplicated ngspice runner, reading parser, and CSV replay boilerplate across sim/switch-loading and sim/pad-loading
- **Issue #203** (closed): Factor six fill_partitions.py + density_fill + landing.trim pipelines into layout/selection/landing.py
- **Issue #4** (closed): Tape-out: precheck-clean GDS on the wafer.space template by 2026-12-16
- **Issue #274** (closed): Record the December 9 design freeze so post-freeze work can start

### 2026-12-11

- **PR #413**: feat(flow): read the isolated FETs back per terminal with an open-branch control
- **Issue #295** (closed): Route and read back the isolated and native MOS specimen contacts on the full carrier

### 2026-12-10

- **Issue #391** (closed): Drop the 14 analog-bench entries from the item 10 hygiene inventory so bench edits stop staling the attestation
- **PR #408**: chore(signoff): drop the 14 analog-bench entries from item 10 so bench edits stop staling it

### 2026-12-08

- **Issue #257** (closed): Assign and route the oscillator receiver mode control for frequency and current measurements
- **PR #432**: fix(block-v2): wire sw_bank_26 MOScap codes 418/427-429 + enables and sw_bank_31 CAL-SHORT 511
- **PR #431**: feat(block): deliver 100% wired 45-macro cryo_char_block v2 restoring all 5 array banks and perimeter MIMs
- **PR #429**: feat(block): bind RO_READ into cryo_char_block with the controller-supply read_b inverter
- **PR #426**: feat(block): deliver 100% wired 38-macro cryo_char_block v1 with CUT_PATHS and RO_READ
- **Issue #405** (closed): Deliver the device characterization structures as one clean, compact block for the shared Run 3 die
- **Issue #396** (closed): Record a selector bench with the controller driving the routed enable nets, and qualify the switched F2/S2 package current on it
- **PR #425**: feat(flow): record the controller-driven oscillator Kelvin bench
- **PR #416**: feat(layout): deliver cryo_char_block, the device characterization block for the shared Run 3 die
- **Issue #288** (closed): Clear inherited dummy metal around routed carrier signals and verify die-level fill
- **PR #402**: feat(flow): clear shared-master dummy metal at every placement and record the carrier census

### 2026-12-07

- **PR #422**: feat(receiver): propose Decision 0005 for the register-driven oscillator receiver mode and rework the benches
- **PR #423**: feat(flow): route the ruled array stages with the decoder's member enables
- **Issue #269** (closed): Isolate the oscillator Kelvin return from the shared substrate
- **PR #421**: fix(flow): replay the oscillator Kelvin bench with the selector controls as routed
- **PR #415**: feat(flow): open Metal1 and Metal2 under the perimeter MIMs and measure the three ruled array stages on it
- **Issue #397** (closed): check_ring_controls.py pulls in KLayout only for the CODES constant, so the documented replay needs the extraction stack it says it does not
- **PR #395**: feat(flow): check the routed enable nets of the eight oscillator Kelvin addresses
- **Issue #417** (closed): test(verification): carrier stage-selection failure diff is slow when net order differs
- **PR #418**: test(verification): check carrier net order before comparing route entries
- **Issue #403** (closed): Guard carrier stage net selection against drift
- **PR #414**: test(verification): one net selection for router input and validators
- **Issue #399** (closed): Read the carrier GDS once in the oscillator-return probe
- **PR #412**: perf(flow): open the carrier GDS once in the oscillator-return probe
- **Issue #390** (closed): Reuse the validated GDS readback in two carrier repairs
- **Issue #409** (closed): Correct the middle VDD fragment coordinate in the shuttle-stream README
- **PR #411**: docs(flow): correct the middle VDD fragment coordinate in the shuttle-stream README
- **Issue #407** (closed): verification/test_shard_runner.py cannot be selected by its dotted name: bare `import run_sharded`
- **PR #410**: fix: import run_sharded by package name in test_shard_runner
- **Issue #289** (closed): Clear subminimum Metal5 mesh islands on the routed carrier
- **PR #406**: feat(flow): remove subminimum Metal5 grid fragments from the carrier
- **Issue #392** (closed): Share the replay stand-ins and the carrier_record refusals of the three repair-stage test modules
- **PR #404**: test(verification): share repair-stage record fixtures and refusals
- **Issue #381** (closed): Share the DEF-to-stream read preamble across the carrier repair stages
- **Issue #118** (closed): Nothing tracks the four npfet_01v8 codes (418, 427-429) once #85 closes: decide build-or-cut at the 2026-12-09 freeze
- **Issue #387** (closed): Share the record checks and the build/record command line across isofet_antenna, isofet_windows and decoder_antenna
- **PR #400**: refactor(flow): reuse the installer's saved-stream readback in two carrier repairs
- **Issue #382** (closed): Avoid running four compact-carrier geometry tests twice during discovery
- **Issue #191** (closed): Build MOSCAP codes 418, 427-429: un-cut bus_interface, rebuild 20-cell moscap_bank, and reconcile selection banks/routing
- **Issue #398** (closed): CI never runs the Python verification suite, so a test-only change merges on an all-green status with zero tests executed
- **PR #389**: refactor(flow): share record checks and command line of repair stages
- **PR #286**: Check the oscillator Kelvin paths, start-up and antenna rules on the package-power stream
- **PR #385**: refactor(flow): share DEF mask reads across three carrier repair stages

### 2026-12-06

- **PR #384**: test: collect compact-carrier geometry tests only once
- **PR #380**: feat: build MOSCAP codes 418 and 427-429, re-place bank 26
- **PR #379**: feat(flow): trial-route the transistor arrays on the installed carrier
- **PR #376**: refactor(flow): share the stage checks of both isolated-FET records
- **Issue #375** (closed): Share the stream, probe and metal/via checks in the two isolated-FET repair records
- **Issue #202** (closed): Consolidate duplicated klt drc rule-category and native/curated DRC wrappers in design/*/verify.py into layout/klt.py
- **PR #377**: refactor(klt): share the design verifiers' rule-category and DRC calls
- **PR #372**: feat(flow): repair the antenna on the twelve bank_enable nets of the decoder-routed carrier
- **Issue #190** (closed): Ratify npfet_01v8 -> pfet_03v3 source review for MOSCAP codes 418, 427-429 and remove spec/structure-map.md:22 gate
- **PR #275**: docs(spec): confirm the p-channel MOSCAP source mapping
- **Issue #93** (closed): Five-macro filled die fails the wafer.space precheck: 418 KLayout DRC errors, 12 antenna
- **Issue #199** (closed): Consolidate eight copies of the curated klt lvs request dict into one layout/klt.py builder
- **Issue #304** (closed): Verify hosted Evidence behavior for housekeeping PRs, cancellation, and overlapping main pushes
- **Issue #331** (closed): Use the shared structure-map reader in six verification tests
- **Issue #345** (closed): Share build and stream-install code between repair_carrier_power and repair_carrier_antenna
- **PR #371**: feat(flow): route the decoder on the carrier with the north dummy of MIM 452 cut back
- **PR #370**: feat(flow): cut windows in the bank's Metal4 dummy and clear the isolated-FET antenna deck

### 2026-12-05

- **Issue #368** (closed): Share the fixed-route blockage step between fixture_routes and trial_route
- **PR #369**: refactor(flow): fixture_routes uses trial_route's BLOCKAGES rewrite
- **PR #367**: feat(flow): break the antenna on eight isolated-FET gates with Metal4 jumpers
- **PR #366**: feat(flow): route the isolated FETs on the opened carrier
- **Issue #176** (closed): Consolidate the nine map_rows() copies behind a (lo, hi) parameter
- **PR #364**: feat(flow): open the isolated-FET bank on the installed carrier
- **PR #363**: feat(flow): trial both stage orders on two pairs of exit layers
- **PR #362**: refactor(selection): replay route_verify's native DRC options through klt.native_options
- **PR #360**: refactor(klt): route four flow/ record scripts through layout.klt
- **PR #358**: feat(flow): trial the decoder and the isolated FETs with the MIM corridor closed
- **PR #357**: refactor(klt): build the curated LVS requests through one builder
- **PR #356**: test(flow): keep both isolated-FET exit layers on a measured route
- **PR #147**: fix(selection): make Dropped the only map-row disposition and refuse Cut in the target column
- **Issue #361** (closed): refactor: route_verify.native_drc inlines klt.native_options twice
- **Issue #359** (closed): Route four flow/ klt record scripts through layout/klt.py run()
- **Issue #142** (closed): A Cut-prefixed structure-map row is labelled dropped by the contract and refused by the meander generator
- **PR #354**: refactor(klt): route the MIM verifier's klt calls through layout.klt
- **PR #353**: docs(readme): state the promoted die's stage and measured area
- **PR #351**: feat(flow): open Metal3 and Metal4 through the isolated-FET bank so its 64 terminals can route
- **PR #352**: feat(layout): promote the repaired five-macro die and record its fill as a build stage
- **PR #350**: feat(layout): check, stage and verify the tape-out delivery
- **PR #348**: refactor(flow): share build and install between the carrier repair stages
- **PR #347**: refactor(selection): use layout.klt's run, KLT and native_options
- **PR #290**: fix(layout): detect oscillator supply shorts through shared wells
- **PR #346**: refactor(gds): write MIM and trial-grid streams through layout.gds
- **PR #344**: feat(diecheck): CUP census on the precheck's deck set
- **PR #342**: refactor: consolidate the landing-window replay into landing.py
- **PR #338**: Clear the antenna deck on the 428-signal carrier with a Metal4 jumper on F1_424
- **PR #341**: fix(flow): write carrier power repair GDS via layout.gds.write_gds
- **Issue #349** (closed): Replace layout/mim/verify.py's private klt run, KLT and native-deck list with layout.klt
- **Issue #324** (closed): README status block and layout/die.json still describe the 2026-11-26 template build
- **Issue #189** (closed): Remove duplicate klt KLT/run/NATIVE copies in layout/selection and design/bank (finish #137)
- **Issue #343** (closed): Migrate layout/mim and trial_grid deterministic GDS options to layout.gds (finish #217)
- **Issue #91** (closed): Run die-level DRC and LVS on the populated chip_top and keep both clean at every integration
- **Issue #226** (closed): Consolidate six duplicated committed-stream landing-window test suites and switch_banks.over_pins into layout/selection/landing.py
- **Issue #334** (closed): Antenna deck reports 13 Metal3 markers on net F1_424 of the routed carrier
- **Issue #339** (closed): flow/shuttle-stream/repair_carrier_power.py calls removed layout.selection.route.options()
- **Issue #235** (closed): Replay layout/selection/route.py against the pinned PDK once the route_verify split lands
- **PR #216**: refactor(klt): consolidate socket-check and lef-abstract callers
- **PR #236**: refactor: extract the selection routing's post-build checks into layout/selection/route_verify.py
- **PR #283**: Close the 428-signal carrier’s native metal and via checks
- **PR #224**: refactor: share KLT envelope rendering and replay storage in layout/klt.py
- **PR #335**: Commit the build flow of the isolated-return oscillator bank
- **PR #220**: refactor(gds): share deterministic GDS save helper in layout.gds
- **PR #337**: docs: index characterization evidence by NIST structure ID
- **PR #336**: fix(layout): redact cloud identifiers from new Spot records
- **PR #333**: test: use the shared structure-map reader in eight tests
- **PR #29**: Generate four GF180D MIM specimens for the cryo characterization map
- **Issue #214** (closed): Consolidate four klt socket-check / lef-abstract callers into layout/klt.py
- **Issue #234** (closed): Split verification, extraction, DRC, and loading analysis out of layout/selection/route.py
- **Issue #280** (closed): Clear the populated carrier’s pad-finger and core-mesh metal/via findings
- **Issue #222** (closed): Consolidate duplicated KLT envelope normalisation and replay storage (array-banks, diodes) into layout/klt.py
- **Issue #217** (closed): Consolidate 15 deterministic GDS SaveLayoutOptions copies into layout.gds
- **Issue #2** (closed): Harness bootstrap: gLayout structure generators + ngspice characterization sweeps
- **Issue #321** (closed): Cloud account and resource identifiers are present in committed records and issue/PR text
- **Issue #249** (closed): Confirm whether the MIM density exception in #238 covers PR #29 at 9f5765b
- **PR #271**: Route and verify the 103 passive-bank carrier signals
- **PR #318**: Render the populated selection block in the layout preview
- **PR #268**: feat(layout): route oscillator and four-terminal Kelvin signals on the full die
- **PR #329**: fix(layout): open the selector-bank escapes so Kelvin site 481 routes
- **PR #320**: refactor: consolidate hand-rolled LEF parsers into layout.lef
- **PR #328**: test(verification): resolve the PCell fixture root and skip precheck.sh off Linux
- **PR #327**: docs(layout): link the December 3 precheck figure from the README
- **PR #319**: feat(diecheck): record repaired five-macro die check under klt 7ccd868
- **Issue #270** (closed): Route the 103 passive-bank signals on the full carrier
- **Issue #267** (closed): Route the oscillator and twelve Kelvin interfaces on the 45-macro carrier
- **Issue #219** (closed): Consolidate eight hand-rolled LEF macro and pin parsers into layout.lef
- **Issue #325** (closed): Five tests fail on macOS on main while CI passes
- **Issue #323** (closed): layout/precheck/figures/five-macro-aed69119.png is tracked but referenced nowhere
- **Issue #192** (closed): Consolidate ~10 duplicated structure-map table parsers in generators into one reader
- **PR #316**: refactor(spec): use shared structure_map in check_isolated_bodies

### 2026-12-04

- **Issue #237** (closed): Move the klt pin in layout/toolchain.json past klayout-tools#8460 so die-scale LVS can finish
- **PR #308**: feat(diecheck): record five-macro die check under klt 7ccd868
- **PR #196**: refactor(spec): consolidate the structure-map table parsers into one reader
- **PR #314**: docs(verification): record the hosted Evidence runs and PR cancellation for #304
- **PR #315**: test(flow): exercise the oscillator-bank placement comparison with a changed polygon
- **PR #265**: Connect 250 static pad controls on the full CryoChar carrier
- **PR #260**: Restore all Kelvin sites and route the oscillator measurement-mode input
- **PR #256**: Place all eleven device banks inside the CryoChar shuttle carrier
- **PR #311**: docs: bring the repo-layout tree in line with the repository
- **PR #309**: chore: install Repo Skills v0.27.8
- **Issue #213** (closed): Consolidate seven klt.socket/1 descriptor builders into layout/klt.py
- **PR #215**: refactor(klt): consolidate seven klt.socket/1 envelope builders into layout/klt.py
- **Issue #276** (closed): Replace hand-rolled hashlib.sha256(read_bytes()) at 13 sites with layout.records.sha256_file
- **PR #285**: refactor: use layout.records.sha256_file at 8 unpinned digest sites
- **Issue #227** (closed): Split shard recording and die-pointer management out of layout/spot.py
- **PR #231**: refactor: extract shard recording into layout/spot_record.py
- **Issue #198** (closed): Split Evidence's serial chain into parallel jobs, add PR concurrency, and skip housekeeping-only changes
- **PR #303**: ci: skip Evidence setup on housekeeping-only PRs and cancel superseded runs
- **PR #250**: fix(layout): clear the five-macro die’s two antenna nets with Metal4 jumpers
- **Issue #277** (closed): Prevent load_cells from silently returning PCells from a different PDK root
- **PR #281**: fix(layout): reject PCell imports from a different PDK root
- **PR #298**: Load the same carrier geometry with relative and absolute LEF paths
- **Issue #194** (closed): meanders verify.py: recorded reports carry the host PDK path, and streams are not byte-reproducible on macOS
- **PR #200**: fix(meanders): spell the PDK's deck path stable in recorded reports and state the Linux-only reproduction
- **Issue #197** (closed): Evidence run time grew from 40 s to 317 s in three days: find the slow tests and parallelise
- **PR #278**: ci: shard Evidence tests by module and report the slowest tests
- **Issue #272** (closed): Reconcile oscillator-bank placement clearance with the current trial controller
- **PR #279**: fix(bank): move trial origin 5 um north to clear routed controller
- **PR #255**: Place the powered 34-macro core in the shuttle frame and prepare the carrier route
- **Issue #291** (closed): Align Pen.label with the documented bare-layer shorthand
- **PR #294**: fix: accept bare layer numbers in Pen.label
- **Issue #284** (closed): Correct the December 4 precheck summary to 737 KLayout DRC rule categories
- **PR #287**: docs(layout): correct the December 4 KLayout DRC category count
- **Issue #205** (closed): Consolidate four duplicated Pen/Drawer geometry-drawing classes into one shared layout module
- **PR #207**: refactor: consolidate Pen/Drawer drawing classes into layout.drawing
- **Issue #240** (closed): Match the rebuilt five-macro GDS to its pinned wafer.space DRC precheck
- **PR #282**: feat(layout): record passing precheck for repaired five-macro GDS
- **Issue #127** (closed): Reconcile spec/structure-map.md and bus-interface.json with the meander cut of codes 468, 474, 481
- **PR #261**: Restore the three MetalTop Kelvin specimens with mixed-metal LVS
- **Issue #195** (closed): CI runs the unit suite twice back to back: npm test, then item 10's attest runs the same command
- **PR #273**: ci: run the unit suite once through the item 10 attestation
- **Issue #209** (closed): Consolidate four duplicated GF180D PCell bootstrap, coercion-guard, and shape-copy blocks into layout.pcell
- **PR #211**: refactor(pcell): consolidate four foundry PCell bootstrap, guard and copy blocks
- **Issue #181** (closed): fold isolated-fets' per-pad over_pins variant into layout/selection/landing.py
- **PR #204**: refactor: accept a pad-name mapping in landing.over_pins and drop isolated-fets' local helper
- **Issue #208** (closed): Consolidate five klt extract calls and ro-crossing's subprocess.run bypass into layout/klt.py
- **PR #210**: refactor(klt): add layout.klt.extract and route five verifiers through it
- **Issue #263** (closed): Preserve the north-analog pad plan when recording a build from another checkout
- **PR #266**: fix(layout): recover a build's pad plan from its collected shard
- **Issue #242** (closed): fix(diecheck): pass --timeout-s to klt drc so --engine klayout does not abort at 300s default
- **PR #245**: fix(layout): pass the die-check DRC budget to KLayout
- **PR #254**: Connect all 87 selection-bank supply contacts to the readout controller power mesh
- **PR #244**: fix(layout): run die checks with the verified layout klt commit
- **Issue #123** (closed): Re-route the GF180D readout macro for the complementary switch controls and refresh the layout evidence
- **PR #229**: chore(layout): commit the readout macro's --reroute replay record
- **Issue #262** (closed): Restore direct file invocation of the netlist CLI after carrier refactor
- **PR #264**: fix: resolve layout imports when running netlist.py by path
- **PR #243**: feat: record 20261201b die-check shard and gate populated dies
- **Issue #239** (closed): Die-check budgets: bound the sum against the cap, treat a forced kill (137) as a timeout, fix the stale header
- **PR #241**: fix(layout): enforce die-check budgets and record forced timeouts
- **PR #248**: feat(padframe-power): record broker-backed V*.2b deck replay and M4.2a reconciliation
- **PR #43**: Build and verify the proposed nine-analog-pad shuttle frame
- **Issue #246** (closed): Consolidate shuttle-carrier constants, LayoutDiff cell comparison, and LEF/DEF loader into layout.carrier
- **PR #247**: refactor: consolidate carrier constants and helpers in layout.carrier
- **PR #251**: Record passing wafer.space precheck for the five-macro full-slot die
- **Issue #258** (closed): Correct the compact F1 route length and build-only checks in the selection README
- **PR #253**: Connect the 29-bank selection block to four physical MIM capacitors
- **PR #252**: Compact the 29-bank routed selection layout to 4.84% open area
- **Issue #218** (closed): Deduplicate ro-isolation measure-1p8v.py bench deck and waveform reducer onto measure.py
- **Issue #193** (closed): Re-measure the ring-capture, dual-rail and isolation benches against the re-routed clock trees
- **PR #230**: Remeasure oscillator isolation and clock capture after the controller reroute

### 2026-12-03

- **Issue #82** (closed): Append the ratified disposition to the #2 exceeded-allocation record for RO VRO current
- **Issue #80** (closed): design/ro-isolation/README.md:33 still calls decision 0002 'the proposed window decision'
- **Issue #64** (closed): Track ratification of spec decision 0002 (VRO operating window) before the December 9 freeze
- **PR #79**: docs(spec): ratify decision 0002 as V2A and strike the V2B row
- **Issue #238** (closed): Decide the standalone density exceptions for MIM specimens 454 and 455 in PR #29
- **Issue #212** (closed): README: show the layout, regenerated as it changes (commit and DRC state stated)
- **PR #155**: fix(padframe-power): land the pad-finger straps and tie-bank stacks inside the precheck deck's rules
- **PR #188**: feat(layout): bound each die-check verdict so a timeout becomes a record
- **PR #232**: ci: publish a rolling preview of the routed analog selection path

### 2026-12-02

- **Issue #233** (closed): Recover the batch run for PR #230 on a worker with the submit profile
- **PR #201**: feat(readout): replay the readout macro's route and verification on the Spot fleet for the 652-cell controller

### 2026-12-01

- **Issue #161** (closed): meanders: confirm a full verify.py --record on klt 0.9.2 leaves all 13 runset reports byte-identical
- **PR #124**: feat: add complementary bank and member enable outputs to the selector
- **Issue #119** (closed): Decoder must supply the switch banks' complementary controls: bank_enable_b and member_enable_b
- **PR #187**: refactor(landing): consolidate five landing_evidence tails into landing.py
- **Issue #186** (closed): Consolidate five landing_evidence tails into layout/selection/landing.py
- **PR #184**: refactor: point 11 sha/digest helpers at layout.records.sha256_file
- **Issue #174** (closed): Consolidate the remaining sha/digest helper copies outside design/*/verify.py
- **PR #180**: fix(layout): place package terminals on rotated pads
- **PR #183**: fix: make the rings and array-banks replays independent of the host
- **PR #182**: refactor(landing): consolidate four over_pins copies into landing.py
- **PR #179**: refactor: move the klt replay helpers into layout/klt.py
- **PR #175**: fix(isolated-fets): cut the pin landing window out of isofet_bank's dummy fill
- **PR #172**: feat(layout): route the selection switch banks to the analog pads and the four MIM specimens
- **PR #169**: docs: list area_diode_bank as landing-trimmed, leave only isofet_bank awaiting
- **PR #168**: fix: give the failing die-check fixture a coherent DRC summary
- **PR #167**: fix(verification): name the passing die-check record when die.json points at none
- **PR #163**: fix: die-check gate keys on the die, not on record existence
- **PR #162**: fix: make meanders normalise() refuse a report klt wrote in another JSON form
- **PR #157**: fix(selection): cut the pin landing window out of the switch banks' dummy fill
- **Issue #178** (closed): rings and array-banks replays fail on the pinned klt 0.9.2 / klayout 0.30.14 (anonymous PEX net numbering; host toolchain in verification.json)
- **Issue #177** (closed): Move the four over_pins() copies into layout/selection/landing.py
- **Issue #171** (closed): isofet_bank's Metal2 supply pins never get the pin landing window cut out of its dummy fill
- **Issue #166** (closed): layout/selection/README.md still lists area_diode_bank as awaiting the pin landing step
- **Issue #165** (closed): Die-check gate tells you to 'fix the findings' when the die's record already passed but die.json does not name it
- **Issue #164** (closed): diecheck-fail fixture records 418 violations with drc.status clean and exit_code 0
- **Issue #160** (closed): design/meanders recorded reports: host-absolute leaves remain, and normalise() silently depends on klt's JSON writer format
- **Issue #159** (closed): Die-check gate ratchets on 'any record exists', so committing a failing die-check record reds main
- **Issue #150** (closed): Dummy density fill covers the declared Metal2 pins and landing windows of sw_bank_00..sw_bank_62
- **Issue #137** (closed): Consolidate duplicated klt helpers (sha, run, KLT, native_options) across design/*/verify.py
- **PR #158**: fix(meanders): spell runset LVS report input paths stable on --record
- **PR #154**: docs(bank): record the 7t/9t full-code cut smoke run behind the 12t controls
- **PR #140**: feat(layout): generate the chip_top reference netlist and run die-level LVS and DRC on Spot
- **PR #153**: fix(diodes): cut the pin landing window out of every stream's dummy fill
- **PR #156**: fix(selection): regenerate switch banks without the dropped n-channel F4 pins
- **PR #146**: fix(meanders): write the KLT reports to scratch on a replay and copy them in only under --record
- **PR #152**: fix(diodes): render lvs.json from the LVS request verify.py actually sent
- **PR #149**: fix(layout): keep the array n-channel body off the selection buses with a fet_substrate class
- **PR #122**: feat(layout): generate the analog selection switch banks from the spec's transmission-gate reference
- **PR #134**: fix(array-banks): compare KLT envelopes on replay instead of rewriting them
- **PR #144**: fix(bank): cut the pin landing window out of ro_bank's dummy fill
- **PR #141**: fix(meanders): emit a klt.socket/1 descriptor and draw the LEF obstructions from the metal
- **PR #136**: feat(ro-isolation): append the 1.8 V VRO supply-current qualification record
- **PR #138**: fix(diodes): compare the KLT envelopes on replay, not only under --record
- **PR #129**: fix(resistors,meanders): cut a bus landing window out of the dummy fill at every pin
- **PR #128**: fix(layout): keep the moscap p-substrate off the selection buses, record the four cut codes, and emit the bank socket
- **PR #102**: feat(design): build the 16 isolated transistors and their bank from the structure map
- **PR #132**: feat(array-banks): emit contract-named klt.socket/1 descriptors
- **PR #107**: feat(layout): generate the Kelvin meander and via-chain bank with DRC, LVS and fault evidence
- **PR #126**: fix: dedup moscap bank .subckt ports for the strapped PFET
- **PR #121**: fix(diodes): align README fill densities with the receipts and make --cut CLI-only
- **PR #106**: feat(design): generate the MOS and overlap capacitor bank from the structure map
- **PR #105**: feat(array-banks): generate the five GF180D array-transistor banks with per-device DRC and LVS evidence
- **Issue #145** (closed): design/meanders: the 13 runset-engine LVS reports embed absolute worktree and tempdir paths (layout, reference), so a recorded run never reproduces them byte for byte
- **Issue #114** (closed): Bank: only the 12t full-code cut is built end-to-end; the other three are layout-only
- **Issue #148** (closed): Dummy density fill still covers the Metal2 pins of area_diode_bank and its specimens
- **Issue #151** (closed): Switch-bank artifacts (PR #122) still name F4 pins for the 176 n-channel array codes the contract drops
- **Issue #130** (closed): design/meanders/verify.py overwrites committed DRC/LVS reports on a plain replay
- **Issue #139** (closed): design/diodes lvs.json is a hand-rebuilt mirror of the real lvs() request, so comparing it cannot detect a change to the real LVS options
- **Issue #133** (closed): bus-interface.json assigns F4 to the p-substrate body of all 176 n-channel array-FET codes
- **Issue #120** (closed): array-banks verify.py rewrites its 17 committed envelopes on a replay instead of comparing them
- **Issue #125** (closed): Dummy density fill covers the Metal2 pins of ro_bank and the ring and readout cells
- **Issue #115** (closed): Reconcile design/meanders bank LEF obstructions, socket descriptor and cut codes with layout/selection/bus-interface.json
- **Issue #81** (closed): Qualify oscillator VRO supply-current budget at 1.8 V (decision 0002 V2A follow-up)
- **Issue #135** (closed): design/diodes/verify.py gates its envelope writes on --record but never compares them on a replay
- **Issue #113** (closed): Dummy density fill covers the Metal2 Kelvin pins of both structure banks, on the layers #90's Metal3 trunk and Via2 stubs have to land through
- **Issue #110** (closed): Reconcile design/moscap bank pins, CUT set, and p-substrate terminals with layout/selection/bus-interface.json
- **Issue #131** (closed): Run design/array-banks generate.py --check against the pinned PDK to confirm the new socket descriptors replay
- **Issue #84** (closed): Generate the 16 isolated transistors with their DNWELL and body connections
- **Issue #108** (closed): Reconcile design/array-banks pin naming and interface file with #90's klt.socket contract
- **Issue #88** (closed): Generate the 13 metal meanders and 5 via chains with Kelvin terminals
- **Issue #117** (closed): moscap bank .subckt repeats a port name when the gated strapped PFET (418) is built
- **Issue #116** (closed): design/diodes: align README fill percentages with verification.json and allow Cut map rows in specimens()
- **Issue #85** (closed): Generate the MOS capacitor and overlap-capacitor structures (28 variants)
- **Issue #83** (closed): Generate the array-transistor banks (400 devices) as DRC-clean, LVS-matched macros

### 2026-11-30

- **PR #111**: feat: build four GF180D area-diode specimens and their bank
- **PR #112**: fix(bank): record cut reasons, mark fully cut codes, refuse emptied groups
- **PR #104**: fix(resistors): state the Kelvin head's drawn island pitch and contact clearance
- **PR #100**: feat(design): assemble the ring specimens into a placeable oscillator bank
- **PR #99**: fix(layout): enforce the three-digit selection pin address bound
- **PR #98**: feat(design): generate the Kelvin precision-resistor bank for codes 456-463
- **PR #96**: feat(layout): derive the analog selection bus interface from the spec and probe its topology
- **PR #94**: layout: record the populated-die precheck verdicts and the reclaim policy
- **PR #73**: feat: assert macro outlines and carrier layers in the shuttle stream and gate the fill readback
- **PR #77**: test(flow): bind recorded core_dbu to CORE_AREA so edits fail CI
- **PR #76**: test(padframe-power): cover the replay.sh supplement-record check with negative controls
- **PR #72**: feat(flow): bind controller-integration evidence to floorplan inputs and record probed geometry
- **PR #69**: feat(padframe-power): pin the review archive and map field coverage
- **PR #51**: Stream the controller and four MIM specimens into the configured cryo shuttle frame
- **PR #48**: Connect and physically verify all 18 cryo shuttle supply bonds
- **PR #44**: Connect the cryo controller to the five-macro shuttle power grid
- **PR #67**: fix: report an unsupported ring-clock PDK source as a usage error
- **PR #66**: docs(readout): record why the routed-tree 82/82 supersedes the direct-load 0/8
- **PR #68**: fix(flow): scope the item-11 layer disclosure to the measured layers and guard the ERC coverage list
- **PR #65**: chore: pin the Icarus Verilog package the evidence workflow installs
- **PR #63**: feat: record ring VRO current per VRO and propose the window decision
- **PR #28**: Isolate the physical ring readout and measure its VRO current error
- **PR #27**: Route and characterize all three GF180D cryo oscillator core layouts
- **PR #23**: Recover low-voltage ring captures with the routed GF180 level shifter
- **PR #22**: Route all nine cryo readout clocks and verify GF180D power delivery
- **PR #57**: fix: require anchored top-level pins in check_lvs.verify and state LVS reference scope
- **PR #19**: Verify GF180D readout signal and rail connectivity against the routed layout
- **PR #18**: Deliver the routed GF180D readout macro and measure its clock limits
- **Issue #86** (closed): Generate the 7 area diodes
- **Issue #103** (closed): Oscillator bank: --cut records a fully cut code as "built" and with no reason
- **Issue #109** (closed): Friction protocol: the 'klt drc has no batch backend' gap found in #83 was never filed upstream
- **Issue #101** (closed): design/resistors/README.md: two Kelvin-head dimensions in the construction paragraph do not match the drawn geometry
- **Issue #89** (closed): Build the oscillator banks from the committed ring layouts and connect them to the dividers
- **Issue #97** (closed): layout/selection: pin-grammar address width and a stale _render docstring
- **Issue #87** (closed): Generate the 8 precision resistors with Kelvin terminals
- **Issue #95** (closed): Recovered precheck submit records make the "job prechecked a different GDS" guard tautological
- **Issue #92** (closed): Get an official precheck verdict on the populated die and point die.json at it
- **Issue #70** (closed): Stale untracked .loom/.judge-43-started is not gitignored and makes check-main-clean exit 3
- **Issue #75** (closed): flow/shuttle-stream: assert the dropped frame top-cell geometry is actually replaced by the routed DEF
- **Issue #52** (closed): flow/shuttle-stream: assert the LEF/GDS outline and frame top-cell invariants, and gate the fill comparison
- **Issue #78** (closed): Record dbu_per_um in controller-integration evidence.json at the next legitimate regeneration
- **Issue #74** (closed): Bind evidence.json's core_dbu to verify.py's CORE_AREA so a core-area edit is CI-detectable
- **Issue #71** (closed): flow/padframe-power: the supplement-record check in replay.sh has no CI coverage
- **Issue #45** (closed): Bind controller-integration evidence.json to its floorplan.tcl and floorplan.v hashes
- **Issue #49** (closed): flow/padframe-power: no in-repo check re-derives evidence.json's named_probes, and no CI test covers the new scripts
- **Issue #50** (closed): Integrate the routed controller and four MIM specimens into one verifiable shuttle GDS
- **Issue #61** (closed): Three small cleanups in the readout flow records and bench (from PR #22 review)
- **Issue #60** (closed): Macro record: say why the routed-tree capture verdict supersedes the direct-load 0/8 at the same PVT
- **Issue #59** (closed): Macro record: scope the item-11 layer disclosure to what was measured, and guard it against drift
- **Issue #54** (closed): Pin the Icarus Verilog version used by the evidence workflow
- **Issue #62** (closed): Oscillator VRO supply-current residual exceeds the proposed 100 nA budget on all three ring families
- **Issue #17** (closed): Route the GF180D digital readout macro and account for all nine clock inputs
- **Issue #56** (closed): Readout LVS evidence: pin top-level pin anchoring in check_lvs.verify, and tie the as-built reference to item 1's netlist in-repo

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
