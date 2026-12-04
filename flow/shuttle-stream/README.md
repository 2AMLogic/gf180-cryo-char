# Cryo controller and four MIM specimens in the configured shuttle frame

This integration replaces the diagnostic core and its two SRAMs with the routed cryo controller, four GF180D MIM specimens (addresses 452–455), 257 pad-control tie cells and 47 well taps. It uses the nine-analog-pad frame from PR #43 and the pad-to-core power routes from PR #48 with the #93 padframe and antenna repairs. It preserves the 1,140 I/O and filler placements, seal, five identification marks and all 74 package terminals in the 3,932 × 5,122 µm outline.

## Rebuild and inspect the unfilled GDS

Run `flow/padframe-power/replay.sh /path/to/power`. Supply the printed `run.*` directory to the stream builder. The optional third argument is a local copy of the configured frame GDS. Without it, the builder fetches the pinned frame from the KLT artifact broker.

```sh
flow/shuttle-stream/replay.sh /path/to/power/run.XXXXXXXX /path/to/output
```

The builder checks the source digests, places the GDS masters, and maps the routed DEF to physical metal and cut layers. A round-trip polygon comparison rejects geometry that changes on the 1 nm stream grid. A GDS master is placed only when its outline spans exactly the LEF `SIZE` the router reserved for its DEF master, so the `mim_45N_kelvin` to `mim_45N` substitution cannot hide a resized macro, and any carrier instance that is an array or carries magnification is rejected. A fresh read of the saved file compares the 25 complete master hierarchies, including geometry and instance properties, to the respective source GDS files. It also rejects a carrier top cell that draws on anything but the copied `0/0` and `81/10` and the routing layers the DEF replaces: the configured frame's top cell carries the replaced core's rails, straps and 74 terminal pin boxes on `34/0`, `36/0`, `42/0`, `46/0` and `81/0`, which the stream drops because the routed DEF supplies that metal instead. The replay checks the final stream SHA-256 and the per-layer route measurements against `reference.json`.

The baseline evidence archive contains the original unfilled GDS, both net-probe reports, the probe script and instructions for repeating the rail-bridge fault. Its baseline positive run resolved 91,036 named probes, all 16 digital connections and all 18 supply bonds. A 0.6 µm-wide Metal4 bridge joined the two supply components and the same verifier rejected that stream.

The four MIM cells are placed. Switched Kelvin wiring, the remaining characterization structures and oscillators, pad/ESD qualification, full-die LVS and official shuttle acceptance remain open under issue #4. The stream serves as an integration candidate for those checks.

Fetch the review archive with the project KLT pin and verify its digest on retrieval.

```sh
uvx --from klayout-tools==0.9.2 klt artifact get \
    flow/shuttle-stream/evidence.artifacts.json --repo 2AMLogic/gf180-cryo-char -o five-macro-stream.tar.gz
```

The archived `probe.sh` accepts the same power-run directory, a physical GDS and the output JSON path. The archive README gives both positive and fault-control commands.

## Repaired five-macro candidate

The original filled stream, SHA-256 `cf71b5a8…`, failed the official precheck with 418 DRC and 12 antenna markers. The 418 DRC findings trace to the original padframe-power special-net geometry in the unfilled stream. Replaying the GF180D antenna deck on the original filled GDS identified seven markers on `addr[0]` and five on `addr[5]`. The deck reports polygons on Metal3 and Poly2. One polygon spans both layers. The locations in `findings-93-five-macro-precheck.json` are bounding boxes in chip-top nanometres. The original marker outlines and electrical ratios are in the regenerated `baseline-93-antenna.lyrdb`.

To reproduce the attribution, fetch and unpack the original `filled.artifacts.json` archive. Use the `run.*` directory from the power replay for the technology, LEFs and the baseline routed DEF in its review supplement. `map_antenna.py` checks both input digests, probes named DEF wires in the GDS and requires every marker polygon to be covered by exactly one traced net.

```sh
cp "$power/review/records/routed.def" "$power/static/baseline.def"
uv run --no-project --python 3.12 --with klayout==0.30.14 python flow/shuttle-stream/map_antenna.py \
  "$baseline/filled/chip_top.gds" "$power/static/baseline.def" \
  "$power/reference/inputs/technology/gf180mcu.lyt" flow/shuttle-stream/baseline-93-antenna.lyrdb
```

The router places a Metal4 jog near the controller on each of the two affected routes. The unfilled stream readback matches all 1,449 DEF placements and the 25 source hierarchies. The original 1,140 I/O placements, 257 ties, 47 taps and five macros account for every component.

The fill used KLayout 0.30.12, open_pdks `792ef67037d74c8c51811eab3ce23cf793491296` and the baseline archive's `invoke-fill.rb` with eight threads and `Metal2_ignore_active=true`. To repeat the fill, set `pdk` to that release's `gf180mcuD` directory and `unfilled` to the rebuilt stream. Retrieve the saved GDS and DEF from `repaired.artifacts.json` to compare the refill byte for byte and run the antenna check on the saved candidate.

```sh
klayout -b -r "$baseline/invoke-fill.rb" -rd deck="$pdk/libs.tech/klayout/tech/scripts/fill_all.rb" \
  -rd input="$unfilled" -rd output="$PWD/refilled.gds"

klt artifact get flow/shuttle-stream/repaired.artifacts.json#five-macro-repaired.gds -o repaired.gds
klt artifact get flow/shuttle-stream/repaired.artifacts.json#five-macro-repaired.def -o repaired.def
uv run --no-project --python 3.12 --with klayout==0.30.14 python flow/shuttle-stream/check_fill.py \
  "$unfilled" refilled.gds readback.json --reference flow/shuttle-stream/fill-reference.json
cmp refilled.gds repaired.gds
klayout -b -r "$pdk/libs.tech/klayout/tech/drc/gf180mcu.drc" -rd input=repaired.gds \
  -rd report=antenna.klayout.lyrdb -rd topcell=chip_top -rd variant=gf180mcuD \
  -rd decks=antenna -rd workers=2 -rd threads=1
```

The filled candidate is 169,841,162 bytes, SHA-256 `b7d9956a6028427a4d05a774179bfd4df812e250bf9fabf51ecbcfc21eeae125`. Its seven dummy layers passed the fill readback and its standalone pinned antenna deck reported zero violations. The selected metal and via checks also returned zero markers across 18 rules, including all five that failed in the original record. All 91,036 named connectivity probes resolved on the filled GDS. The artifact `five-macro-repaired-reports.tar.gz` contains the input identities, both antenna reports, the selected DRC report, OpenROAD log, placement and fill readbacks, and connectivity results.

The repaired GDS (`b7d9956a…`, 169,841,162 bytes) passed the official wafer.space precheck on December 4. All five violation counts were zero. The December 3 run passed on the earlier `aed69119…` GDS (170,913,636 bytes). Promotion still requires a passing die-level DRC/LVS record under #91 for the repaired GDS. `layout/die.json` currently selects the empty template. [December 4 precheck record](../../layout/precheck/records/20261204-101055-8eace96-five-macro-integration/record.md) · [December 3 precheck record](../../layout/precheck/records/20261204-054224-9da807a-five-macro-integration/record.md)

## Compact selection block with physical capacitors

The saved selection block contains all 29 switch banks and the four physical MIM capacitor masters. Its top cell is `selection_top`. Read the block and its measured plate contacts directly. [Compressed GDS](populated-selection.gds.gz) · [Readback record](populated-selection.json)

For a replay from the original masks, use the unfilled carrier supplied as `input.gds` in the source archive of project runner job `cryo93-fill-m23-20261203T054004Z-s00`. Its SHA-256 is `fb05be24ebf03255545a5cebf3b7f456ae85864df4f221178fa3cbc9f407c106`. Run the builder with the pinned KLayout Python package at version 0.30.14.

```sh
python flow/shuttle-stream/populate_selection.py layout/selection/routing.gds \
    /path/to/input.gds /tmp/selection-populated.gds /tmp/selection-populated.json
cmp /tmp/selection-populated.json flow/shuttle-stream/populated-selection.json
```

The builder accounts for each physical capacitor's local origin. After writing the stream it checks the 29 bank hierarchies, four capacitor hierarchies, placements and parent wiring. On the eight device nets of bank 28 it traces the parent metal and vias from the labelled bank pin to the force and sense access areas. Each of the 16 accesses overlaps its labelled physical electrode over 3.2 µm². A regression opens the wire to the sense contact on capacitor 452 and requires readback to identify that contact.

The next full-die route must use these compact placements when generating the power grid and routing the carrier signals. The previous carrier's Metal3 wiring intersects the selection routing at ten locations, and its upper-metal power grid crosses the relocated capacitor footprints. Controller-to-bank wiring, bank power, other device families and full-die signoff are tracked in [#90](https://github.com/2AMLogic/gf180-cryo-char/issues/90) and [#91](https://github.com/2AMLogic/gf180-cryo-char/issues/91).

## Powering the compact selection block

The routed readout controller and all 29 switch banks share a core power mesh. On a fresh read of the saved `powered_selection` stream, KLayout traces the two controller VDD stripes and three VSS stripes to all 87 bank supply contacts. All 2,479 other labelled bank contacts remain clear of the supply rails. Removing one Via2 disconnects only bank 3's VDD contact. Adding a Metal5 bridge joins the rails. [Physical readback](selection-power/record.json)

The mesh uses the compact capacitor placements and the 249.47 µm controller. Moving the vertical VDD stripes 0.1 µm east gives capacitor 455 at least 2 µm of clearance to its existing dummy metal. The VSS stripe positions are preserved. The builder opens windows in 15 banks' dummy fill around the new power connections and checks the 2 µm clearance on Metal2 through Metal5 after serialization. [Bank power routes](selection-power/connections.csv)

Fourteen bank straps land on an existing same-rail Via4. The generator reuses those cuts and checks cut dimensions and minimum spacing on the serialized block. The foundry deck independently checked V2.1, V2.2a, V2.2b, V3.1, V3.2a, V3.2b, V4.1, V4.2a and V4.2b on GDS `88eea0748ee37ee515bfeb6a7600a4c4b35e5bf55f59963057771cd96e3b4e15`. All nine categories are present with zero findings, including array spacing. [Native report](selection-power/via-drc.lyrdb) · [Foundry rules](https://gf180mcu-pdk.readthedocs.io/en/latest/physical_verification/design_manual/drm_07_15.html)

```sh
klayout -b -r "$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc" \
    -rd input=/tmp/powered.gds -rd report=/tmp/vias.lyrdb -rd variant=D \
    -rd run_mode=tiling -rd threads=8 \
    -rd decks=V2.1,V2.2a,V2.2b,V3.1,V3.2a,V3.2b,V4.1,V4.2a,V4.2b
```

Rebuild the physical block with KLayout Python 0.30.14 from the repository root.

```sh
python flow/shuttle-stream/selection_power.py build \
    flow/shuttle-stream/populated-selection.gds.gz flow/readout/cryo_char_ctrl.gds \
    flow/shuttle-stream/selection-power/core-mesh.gds.gz /tmp/powered.gds /tmp/power.json
cmp /tmp/power.json flow/shuttle-stream/selection-power/record.json
```

To regenerate the mesh and its routed DEF in OpenROAD, use the project route PDK's nominal technology LEF and the original Kelvin capacitor LEF. The physical-model replay above uses the checked-in mesh directly.

```sh
git show 1275dfcb3f0a96c07dca6ea689ccc814293e0424:layout/mim/mim_kelvin.lef > /tmp/kelvin.lef
python flow/shuttle-stream/selection-power/replay_grid.py \
    "$PDK_ROOT/gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0/techlef/gf180mcu_fd_sc_mcu7t5v0__nom.tlef" \
    /tmp/kelvin.lef /tmp/selection-grid
python flow/shuttle-stream/selection_power.py mesh /tmp/selection-grid/core-shapes.txt /tmp/core-mesh.gds
gzip -dc flow/shuttle-stream/selection-power/core-mesh.gds.gz | cmp - /tmp/core-mesh.gds
```

This block is ready for carrier routing. Full-die pad hookups, the detailed decoder signal routes, remaining specimens and density after final fill are part of the integrated chip's verification.

## Full-slot compact carrier

The placement preview puts the 29 physical selection banks, four capacitor specimens and the 249.47 µm readout controller inside the original 1,140-instance I/O frame. OpenROAD imports nine pad buses and eight capacitor nets with 217 terminals, 90 decoder nets with 822 bank inputs, and the 273 pad and static-control nets. [Placement image](figures/compact-carrier-placement.png) · [Saved GDS measurements](selection-carrier/placement.json) · [Routing input](selection-carrier/carrier-input.def.gz)

The original north and west pad-control rows overlapped the compact blocks. Ten tie groups moved together with their taps, followpin rails and via stacks. All 65 moved cells remain on the placement grid. The streamer compares all 34 macro hierarchies with their physical sources and rejects a static tie or tap overlapping a macro.

The archived placement and connectivity reports describe the preview before the package strap repair (DEF `7f08419c…`, GDS `1c2e32b4…`). Its full-die metal connectivity check traced the nine analog pads to all 184 bank bus contacts, and the eight VDD and ten VSS bonds to all 87 bank supply contacts. It found eight separate capacitor plates at the 16 force and sense accesses. All 363 digital signal nets remain open in this placement preview. KLayout repeated this check on the GDS with the corrected supply vias from #254. Spot group `cryo90-moved-ties-carrier-probe-20261204c` checked the preceding layout. The earlier official five-macro precheck applies to the GDS in #251. [Full-die connectivity report](selection-carrier/physical-interfaces.json)

The current routing input extends all 108 Metal2 straps 0.45 µm past their ring landing centers. Finger 2 on pads 2 and 3 keeps its pad contact and moves the via stack 5 nm along the Metal5 ring. Two-cut Via3 and Via4 arrays fit the compact Metal4 stripe gap at both sites. On the decompressed DEF, V2.3b fell from 216 to zero, M4.2a from two to zero, and V4.2b from eight to zero. All 24 checks in the padframe-power deck replay returned zero. [DEF hashes and rule counts](selection-carrier/pad-strap-drc.json)

Reading the saved GDS gives **4.84% open area** in the 2,886.8 × 1,240.2 µm bounding rectangle of the 29 banks and four capacitors. Including the separately placed controller gives a 2,886.8 × 2,760.0 µm rectangle with **56.46% open area**. Both measurements use the union of the physical macro footprints.

The die-level SPICE generator maps both force and sense accesses for each capacitor plate to its GDS terminal. For specimen 452, for example, the `bot` and `top` pins connect to `F2_452` and `F1_452`. Separate DEF nets assigned to one physical plate produce an error.

### Reproduce the preview and route

Start with the powered GDS, Kelvin capacitor LEF and `core.def` from the preceding section. The carrier baseline is `layout/diecheck/in/five-macro.def` in the original `cryo4-diecheck-five-macro-20261203a-s00` job input. The unfilled frame is `input.gds` in the `cryo93-fill-m23-20261203T054004Z-s00` job input. Both input checksums are in the records above. Use the same pinned route PDK for the technology and I/O LEFs.

```sh
python flow/shuttle-stream/selection-carrier/stage_lefs.py \
    "$PDK_ROOT/gf180mcuD" /tmp/kelvin.lef /tmp/carrier-lefs
python flow/shuttle-stream/prepare_carrier.py /tmp/five-macro.def /tmp/selection-grid/core.def \
    /tmp/powered.gds /tmp/carrier-input.def /tmp/carrier-input.json
cmp /tmp/carrier-input.json flow/shuttle-stream/selection-carrier/preparation.json
python flow/shuttle-stream/stream_carrier.py /tmp/input.gds /tmp/powered.gds /tmp/carrier-input.def \
    /tmp/carrier-lefs "$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt" \
    /tmp/carrier-placement.gds /tmp/placement.json --placement-preview
python flow/shuttle-stream/probe_carrier.py /tmp/carrier-placement.gds /tmp/carrier-input.def \
    /tmp/carrier-lefs /tmp/physical-interfaces.json --placement-preview
```

To repeat the strap checks directly on the committed routing input, use the staged LEFs above.

```sh
gzip -dc flow/shuttle-stream/selection-carrier/carrier-input.def.gz > /tmp/carrier-input.def
python flow/padframe-power/check_deck.py /tmp/carrier-input.def /tmp/strap-counts.json \
    --lef-dir /tmp/carrier-lefs --technology "$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
jq -e -s '.[0].counts == .[1].after.counts' /tmp/strap-counts.json \
    flow/shuttle-stream/selection-carrier/pad-strap-drc.json
```

The full detailed router runs on the Spot pool. Set `CARRIER_INPUT`, `CARRIER_LEFS` and `CARRIER_OUTPUT` before invoking `openroad -no_init -exit flow/shuttle-stream/selection-carrier/route.tcl`. Stream its routed DEF with the same command and omit `--placement-preview`. Run `probe_carrier.py chip_top.gds routed.def /tmp/carrier-lefs probe.json` to trace the package bonds, all bank contacts, capacitor isolation and digital endpoints on the resulting GDS. It applies the GF180D deck's FUSEtop exclusion to ordinary via connectivity over the MIM dielectric. It also cuts the metal under the Kelvin-resistor markers (110/11–15) so a resistor body is a device and not a wire, and a second, substrate-aware extraction joins every contact on P+ active outside NWELL and DNWELL through the common p-substrate. The probe rejects an oscillator return that reaches a package rail, an analog bus or another specimen's grounded contact that way, in a placement preview as in a routed run. It then removes the oscillator bank's isolating wells and requires the same trace to report the bypass. The result is recorded under `oscillator_return`. The die-level LVS, native DRC and official wafer.space precheck still apply to the final artifact.

## Carrier with the eleven specimen banks

The next placement contains 45 core macros. It brings the five transistor-array banks, isolated transistors, MOS capacitors, area diodes, precision resistors, metal and via chains, and ring oscillators into the same die as the controller, selection banks and MIM capacitors. The 11 added bank footprints total 0.531395 mm². All 45 macros occupy 4.000445 mm² in the same 2,886.8 × 2,760.0 µm bounding rectangle. Its open fraction is 49.79%. [Annotated placement](figures/specimen-carrier-placement.png) · [Full-die KLayout rendering](figures/specimen-carrier-masks.png) · [Placement manifest](device-carrier/placement.json) · [Input DEF](device-carrier/input.def.gz)

Each added master retains the source GDS as a child. Its routing view brings the published contact names to the top of the macro and checks each pin window against actual metal. This includes the 64 Metal3 labels inside the isolated-FET bank's sixteen children. Reading back the saved GDS checks each new hierarchy and every earlier pad, bank, controller, tie and marker against its source. The placement search uses specimen-to-selector pin distance, keeps the fixed analog wiring clear and interrupts the upper metal supply grid around each new block. Twelve fixed routes attach ten specimen bias terminals and two substrate-connected diode selector terminals to stripes with a continuous Metal4–Via4–Metal5 path to the corresponding outer ring. Their metal and via geometries match an independent DEF readback on each routing layer.

### Oscillator return

The oscillator bank is the isolated-return mask recorded for [issue #269](https://github.com/2AMLogic/gf180-cryo-char/issues/269), SHA-256 `87600d0f…`. Its eight rings and level shifters sit in local P-wells inside deep Nwell, so the local return `vss` has no contact to the common substrate. The substrate guards leave on a separate contact, `vsub`. The placement straps `vsub` to package VSS and the shifter supply `vprog` to package VDD. The DEF assigns `vss` only to `ring_vss` with the eight pair-2 force terminals, and `vro` to `ring_vro` with the eight pair-1 terminals. The bank keeps the placement origin and the 21 contact positions of the bank it replaces. Its outline grows to 310.41 × 421.56 µm. The mask is taken as recorded and checked against its digest. Its generator is not in this repository. [Bank record](../../design/ro-isolation/return-trial/bank/README.md)

The four contacts `vss`, `vro`, `vprog` and `vsub` lie 18 µm inside the mask, under its dummy metal. The view adds a Metal2 lead from each contact straight to the north edge and cuts the bank's own Metal2 dummy back to 2 µm from the leads, removing 128.22 µm². It applies the same cut to the comparison source, so the readback still compares every other mask of the bank. The foundry GF180D deck reports zero findings in 763 categories on this view. Without the cut it reports four DM2.3 findings. [Native report](device-carrier/oscillator-view-drc.lyrdb)

The probe extracts the saved die a second time with every contact on P+ active outside Nwell and deep Nwell joined through the common substrate. On that extraction the local return reaches no package rail, no analog bus and none of the seven specimen banks' grounded VSS contacts. A window around the placed bank repeats the bank's own check. Its 1,188 local pickups stay on the return, its 4,208 guard pickups stay on substrate and all 30 deep Nwells keep their recorded bias and oxide class. The probe then deletes the bank's deep Nwell and P-well masks and repeats both traces. The return now reaches package VSS and all seven grounded contacts, and all 5,396 pickups join the substrate. The selector switches themselves are not extracted in this check. [Physical interface report](device-carrier/physical-interfaces.json)

### Routing input

The device DEF is built on the committed parent `selection-carrier/carrier-input.def.gz` (SHA-256 `5e737b5c…`), and the generator refuses any other parent. It keeps all 8,730 inherited dummy-metal blockages. A LEF obstruction ends at its macro outline, so the 2 µm clearance around dummy metal near a bank edge extends beyond it. Six banks have such clearance: isolated FETs, MOS capacitors, area diodes, precision resistors, metal and via chains, and oscillators. The DEF carries it as 352 further die-level blockages on Metal1 to Metal5, for 9,082 in total.

The input describes 1,636 signal nets, including 1,273 for this integration. It includes independent force and sense paths for both placements of every precision resistor and connects the eight oscillator enable/clock pairs in controller port order. The diode bank joins the anodes of 445 and 450 to its substrate rail. The meander bank on main carries all twelve Kelvin sites, including the MetalTop devices at 468, 474 and 481, so no selector contact is left without a specimen. The oscillator receiver controls `read` and `read_b` still need a pad assignment ([issue #257](https://github.com/2AMLogic/gf180-cryo-char/issues/257)). The saved placement passed a conductor-level check against the package rails and analog buses. All twelve intended device-bias terminals, 87 selector supply contacts, 184 bank-to-bus contacts, eight isolated MIM plates and 1,287 device terminals were checked. Its 1,636 declared signal nets still require routing. Full-chip fill, DRC, LVS and the wafer.space precheck also remain open.

To reproduce, start with the 34-macro placement GDS, the committed input DEF and the technology/LEF directory from the preceding section. Run from the repository root with KLayout Python 0.30.14. The probe takes about 20 minutes.

```sh
export PYTHONPATH="$PWD"
gzip -dc flow/shuttle-stream/selection-carrier/carrier-input.def.gz > /tmp/carrier-input.def
python flow/shuttle-stream/specimen_banks.py /tmp/device-views.gds /tmp/carrier-lefs /tmp/device-contacts.json
python flow/shuttle-stream/place_specimens.py /tmp/carrier-input.def /tmp/carrier-placement.gds \
    /tmp/device-views.gds /tmp/device-contacts.json /tmp/carrier-lefs \
    "$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt" \
    /tmp/device-carrier.def /tmp/device-carrier.gds /tmp/device-placement.json
cmp /tmp/device-placement.json flow/shuttle-stream/device-carrier/placement.json
python flow/shuttle-stream/probe_carrier.py /tmp/device-carrier.gds /tmp/device-carrier.def \
    /tmp/carrier-lefs /tmp/device-interfaces.json --placement-preview
cmp /tmp/device-interfaces.json flow/shuttle-stream/device-carrier/physical-interfaces.json
```

The oscillator view's native check uses KLayout 0.30.12 and the GF180D deck from open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`.

```sh
klayout -b -r "$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc" \
    -rd input=/tmp/device-views.gds -rd report=/tmp/oscillator-view.lyrdb \
    -rd topcell=dut_ro_bank -rd variant=D -rd run_mode=deep -rd threads=2
```

### Footprint packing experiment (superseded)

These packing measurements were made on the receiver die at `d2ca553` (GDS SHA-256 `56d70846…`), where the oscillator bank outline was 201.32 × 403.86 µm and the 45 macros left 50.41% of the bounding rectangle open. The isolated-return bank now placed has a 310.06 × 421.56 µm drawn outline, so `check_packing.py` rejects both coordinate files on the current die with `Incorrect or duplicated placed footprint dut_ro_bank`. The other 44 footprints are unchanged. The search that produced the packings is not in this repository and was not repeated. The record below stays as measured and does not describe the current placement.

A separate geometry-only placement fitted those 45 unrotated footprints into **1,591.98 × 2,556.12 µm, with 2.91% open area**. A MaxRects search supplied the initial arrangement. CP-SAT then moved subsets of the rectangles and compacted the rest. KLayout independently checked dimensions against that full-die GDS and all 990 pairs for at least 4 µm clearance. The packing allows the controller, capacitors and banks to move, and reserves no tracks for signal escape, analog buses or the power grid. [Both arrangements at the same scale](figures/packing-comparison.png) · [45 coordinates](device-carrier/packed-footprints.csv)

A second arrangement retained the 4 µm clearance and the same 2.91% open area while reducing the summed half-perimeter wirelength of 1,363 core-to-core signal nets. Using 3,472 GDS pin positions of that die, the integrated floorplan measured 2.380 m, the first area-only packing 1.655 m, and the placement after swapping blocks 1.559 m, 34.5% below the integrated floorplan. The estimate omits nets to the package, the power network, fixed analog routes, congestion and routing detours. [Alternative placements](device-carrier/packed-low-wirelength.csv) · [Pin-to-pin estimates](device-carrier/packing-wirelength.json)

### Oscillator measurement mode

The south `bidir_PAD[2]` bond drives RO_READ. The GF180 input pad enables its receiver and weak pull-down. A floating or low fixture input selects supply-current measurement. A high input selects frequency readout. Keep RO_EN low during mode changes. Both controls retain independent nets. The interface record for this assignment, `spec/0004-oscillator-receiver-mode.md` in [#259](https://github.com/2AMLogic/gf180-cryo-char/pull/259), is not ratified or merged. The die plan on main still lists south `bidir[2]` as unconnected with its pull-down disabled, so this receiver does not match the ratified spec until that record merges.

The next stage reuses the powered tap row beside pad802 for one 7-track inverter. It fixes the two receiver paths and all seven pad-control ties in the full DEF. The router input is the committed placement DEF with its 9,082 blockages and only these nine nets left open. OpenROAD detailed routing finished them with zero violations on Metal1, Via1 and Metal2, and a second run gave the same routes. The route differs from the one fixed before the isolated-return bank was placed in the last 0.6 µm of the complement's approach to the bank's `read_b` contact. [Router input and result](device-carrier/receiver-route.json) The manufacturer cell models, wired from the emitted full-die SPICE reference, pass an initially released input, drive high, release from high and drive low. The saved-mask probe reaches the bond and pad, both bank gates, all seven tie outputs and both supply rails at each of the eight standard cells. A 0.8 µm break in the complement's Metal2 trunk at (1,809.92 µm, 1,350.4 µm) makes the probe stop with `Open or misconnected receiver signal ro_read_b`. `open_receiver_trunk.py /tmp/receiver.gds /tmp/receiver-open.gds` writes that copy. [Route geometry and hashes](device-carrier/receiver-routing.json) · [Saved-mask connectivity](device-carrier/receiver-interfaces.json)

The candidate has 1,490 placed instances, of which 45 are core macros. Nine of its 1,638 regular nets pass the conductor check at this stage. The other 1,629 require full-carrier routing. Full-die fill, DRC, LVS and wafer.space precheck remain open. The receiver GDS, DEF, SPICE reference and wire parasitics were regenerated on the placement with the isolated-return bank. The reference, SHA-256 `f46b02b8…`, now carries the bank's 22nd pin `vsub` on VSS and `vprog` on VDD. The earlier records at `d2ca553` described GDS `56d70846…` and reference `ec0fec76…`. They are superseded because that die placed the previous oscillator bank and its DEF lacked the parent's keepouts. A nominal transient uses the complete foundry pad, actual high and low ties, inverter, the nine routed nets' distributed resistance and capacitance, one extracted 7T oscillator and shifter, and the loaded divider clock tree. The bench checks the pad bond and cell supply assignments in the SPICE reference, then matches every routed endpoint to its SPEF net. At 25 °C with the controller driving the enable to 3.3 V and VRO at 1.8 V, the oscillator ran at 13.198 MHz with the pin high, low or released. The first divider stage toggled once in each of four complete cycles with the pin high. It made zero transitions over the same four-cycle observation window with the pin low or released. The released case drew 23.37282 µA from VRO, 0.02994 µA above the paired bare oscillator. This point models one oscillator and omits the other seven gate loads, the external fixture, package parasitics and coupling to future routes. The oscillator netlists in this bench and in the eight-ring bench below are the extracted ring cells in `design/ro-isolation`, which predate the isolated-return bank. The rings of the placed bank were not re-extracted for them. Only the bank-loaded release bench extracts the placed mask. [Nominal receiver measurements](device-carrier/receiver-measurements.json) · [Nominal interconnect SPEF](device-carrier/receiver.spef) · [Separate oscillator corner and mismatch measurements](../../design/ro-isolation/README.md)

```sh
export PYTHONPATH="$PWD"
d=flow/shuttle-stream
pdk="$PDK_ROOT/gf180mcuD"
python "$d/route_receiver.py" input /tmp/device-carrier.gds /tmp/device-carrier.def /tmp/carrier-lefs \
    /tmp/receiver-router.def
CARRIER_INPUT=/tmp/receiver-router.def CARRIER_LEFS=/tmp/carrier-lefs CARRIER_OUTPUT=/tmp/receiver-route \
    openroad -no_init -exit "$d/device-carrier/receiver-route.tcl"
python "$d/route_receiver.py" routes /tmp/device-carrier.def /tmp/receiver-router.def /tmp/receiver-route \
    /tmp/receiver-routes.def /tmp/receiver-route.json \
    --image sha256:80baaa1948a240f8d394f03d80ff1762e86dd3810205dac2b9ce41896df94774
cmp /tmp/receiver-routes.def "$d/device-carrier/receiver-routes.def"
cmp /tmp/receiver-route.json "$d/device-carrier/receiver-route.json"
python "$d/receiver_mode.py" /tmp/device-carrier.gds /tmp/device-carrier.def /tmp/carrier-lefs \
    /tmp/receiver.gds /tmp/receiver.def /tmp/receiver-routing.json \
    --tech "$pdk/libs.tech/klayout/tech/gf180mcu.lyt"
cmp /tmp/receiver-routing.json "$d/device-carrier/receiver-routing.json"
python "$d/probe_carrier.py" /tmp/receiver.gds /tmp/receiver.def /tmp/carrier-lefs \
    /tmp/receiver-interfaces.json --placement-preview
cmp /tmp/receiver-interfaces.json "$d/device-carrier/receiver-interfaces.json"
python -m layout.netlist pins /tmp/receiver.gds --out /tmp/receiver-pins.json
python -m layout.netlist emit /tmp/receiver.def --pins /tmp/receiver-pins.json --out /tmp/receiver.spice
python "$d/check_receiver_mode.py" /tmp/receiver.spice --pdk "$pdk"
python "$d/measure_receiver_mode.py" /tmp/receiver.spice /tmp/receiver-nominal.json \
    --pdk "$pdk" --ngspice /path/to/ngspice-46
```

The route ran in the OpenROAD container with the image ID above, and `--image` records it. The ngspice records in this section and the next were written by ngspice 46 on macOS arm64 with the GF180D models of open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`. Replaying the earlier single-ring deck on this host agreed with its Linux record to eight significant digits and differed after that, so compare an ngspice report from another host numerically, not with `cmp`.


To regenerate the wire parasitics, import the assembled receiver DEF and its LEFs into OpenROAD, run the following commands with the published GF180D nominal rules, and pass the result to the bench with `--spef`. The recorded extractor image ID is `sha256:80baaa1948a240f8d394f03d80ff1762e86dd3810205dac2b9ce41896df94774`. OpenRCX reported 42 resistance segments, 42 capacitance nodes and 29 coupling capacitances. The SPEF header includes the extraction time.

```tcl
extract_parasitics -ext_model_file $::env(PDK_ROOT)/gf180mcuD/libs.tech/librelane/rules.openrcx.gf180mcuD.nom
write_spef /tmp/receiver.spef
```

At 3.3 V, the pad, ties, inverter and extracted receiver wires were also simulated against a 100 pF fixture with a 10 Ω driver and 100 nA of leakage into the released pin. With the GF180 typical, slow and fast MOS models at −40, 25 and 125 °C and nominal passives, all nine cases selected current measurement through 0.9599 V input and frequency readout from 1.2000 V. The DC sweep used 10 mV steps and required both internal controls to reach 10% or 90% of the logic supply. After the driver released from high, the slowest return to valid current mode was 16.711 µs. These simulations describe this load and model range. Physical fixture impedance, colder operation and package behavior still need qualification. Run `measure_pad_release.py /tmp/receiver.spice /tmp/release.json --pdk "$PDK_ROOT/gf180mcuD" --ngspice /path/to/ngspice-46` and compare with the saved results. [Nine fixture simulations](device-carrier/fixture-release.json)

### Oscillator bank current and frequency

The eight-ring bench drives the enable for address 482 from the 3.3 V controller rail and leaves the other seven enables low. All eight level shifters draw from the modeled supplies. The selected branch drives the extracted divider clock tree and the other seven branches see their own output capacitances in femtofarads from the controller SPEF. At 25 °C, 1.8 V VRO and 3.3 V logic, releasing the mode pin gave 23.3719 µA with the selected ring running and 0.00217 µA with every ring stopped. The 23.3698 µA increase shows that enabling the ring changes the load. A sustained current increase alone can also come from a stalled stage. In a matched run with the active ring disconnected from its receiver, the same bank drew 23.3420 µA. The released bank therefore drew 29.9 nA more than the matched control at this operating point. Both runs keep all eight shifters powered. Their ring-side supply draw is part of both totals, at 15.8 pA released and 15.3 pA in the control, so it changes the difference by 0.5 pA. The divider made zero transitions over four complete cycles with the pin released and one per cycle with it high. The stopped and stalled controls also had zero divider transitions from 250 to 500 ns. These nominal simulations assume an ideal local return and use the ring netlists that predate the isolated-return bank. The placed bank keeps its return off the common substrate in the mask check above. The switched F2/S2 return still has to be qualified at the package with the selector extracted. [Substrate return investigation](https://github.com/2AMLogic/gf180-cryo-char/issues/269) · [Bank current and activity measurements](device-carrier/bank-receiver-measurements.json)

```sh
python flow/shuttle-stream/measure_bank_receiver.py /tmp/receiver.spice /tmp/bank.json \
    --measurements-report /tmp/bank-current.json \
    --pdk "$PDK_ROOT/gf180mcuD" --ngspice /path/to/ngspice-46
# Exact on the recording host only. See the host note above.
cmp /tmp/bank.json flow/shuttle-stream/device-carrier/bank-current-spectrum.json
cmp /tmp/bank-current.json flow/shuttle-stream/device-carrier/bank-receiver-measurements.json
```


An enabled-ring fault control holds the feedback input of its NAND at 0.9 V. The ring output stays still while the bank draws 0.7786 µA, above the 0.00217 µA stopped baseline. To test for periodic activity during current measurement, the bench measures the AC supply current at the frequency from the preceding readout and its second harmonic. With the mode pin released, the second-harmonic current at 26.40 MHz measures 0.392–0.393 µA peak in three successive cycles. The fault control stays below 0.000033 µA peak at that frequency. These amplitudes are at the simulated VRO source. Calibrate the fixture's frequency response and noise floor with stopped and running controls before using a spectral line as evidence of oscillation. Report the whole-bank DC current with restart inconclusive when the package measurement provides only mean current and a quiet divided output. [Current spectra and fault control](device-carrier/bank-current-spectrum.json)

The bank-loaded release bench uses the same pad, ties, inverter, routed receiver SPEF and 100 pF fixture. It adds the 2,400 transistors extracted from the recorded mask of the placed isolated-return bank, SHA-256 `87600d0f…`, with distributed RC wiring on both receiver controls. The local return and the substrate guard `vsub` are both at ground. The placed view differs from that mask only by its four Metal2 leads and the dummy cut around them. With all enables low, the simulation checks all eight pass-gate and eight clamp-gate terminals after drive-high/release. The slowest of nine process and temperature combinations reached valid current mode at all sixteen gates 16.711 µs after release, sampled at 20 ns. The DC input thresholds above were measured only at the bank boundary. Package, fixture and cryogenic timing still need qualification. Reproduce the bank-loaded release with KLayout Tools 0.9.2 and ngspice 46. [Gate-level release times](device-carrier/bank-fixture-release.json)

```sh
python flow/shuttle-stream/measure_bank_release.py /tmp/receiver.spice /tmp/bank-release.json \
    --pdk "$PDK_ROOT/gf180mcuD" --ngspice /path/to/ngspice-46
# Exact on the recording host only. See the host note above.
cmp /tmp/bank-release.json flow/shuttle-stream/device-carrier/bank-fixture-release.json
```

## Static pad-control routing

The receiver stage fixes nine of the die's 1,638 regular signal nets. The next build routes the other 250 static pad controls with all 1,490 instances, all special nets and all 9,082 routing blockages present. Its parent is the committed receiver stage, GDS SHA-256 `3526de64…` and DEF `2648dfe1…`, and every command of `fixture_routes.py` refuses another parent. OpenROAD finished with zero detailed-router violations on Metal1 to Metal3, and a second run gave the same routed DEF. Reinstalling those paths on the complete DEF gives 259 connected regular nets and leaves 1,379 for subsequent routing. The build compares the top-level metal it added with every blockage of the DEF and found none of it inside one. KLayout reads back the saved masks and traces the 184 bank bus contacts, 87 bank supply contacts, 1,287 specimen terminals, twelve bias contacts, eight capacitor plates, the oscillator return and both RO_READ paths. Each of the 259 fixed nets is one conductor that reaches no terminal of any other declared net. [Router input and result](pad-control-routing/route.json) · [Route geometry and hashes](pad-control-routing/routing.json) · [Mask connectivity](pad-control-routing/interfaces.json)

The earlier record of this stage described GDS `af8df737…` on parent GDS `56d70846…` and DEF `60fb2d7e…`. It is superseded because that parent placed the previous oscillator bank and its DEF carried 5,569 blockages instead of 9,082. The 250 pad-control routes came out the same on the new input. The archive differs from the earlier one only in the fixed `ro_read_b` route it carries over from the receiver stage.

After building the receiver stream above, reproduce the pad-control stage with KLayout Python 0.30.14. The route takes about 20 seconds in the OpenROAD image recorded above and ran on the workstation. `CARRIER_OUTPUT` must exist.

```sh
export PYTHONPATH="$PWD"
d=flow/shuttle-stream
p="$d/pad-control-routing"
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
python "$d/fixture_routes.py" prepare /tmp/receiver.def /tmp/pad-router.def
mkdir -p /tmp/pad-route
CARRIER_INPUT=/tmp/pad-router.def CARRIER_LEFS=/tmp/carrier-lefs CARRIER_OUTPUT=/tmp/pad-route \
    openroad -no_init -exit "$p/route.tcl"
python "$d/fixture_routes.py" routes /tmp/receiver.def /tmp/pad-router.def /tmp/pad-route \
    /tmp/pad-routes.def.gz /tmp/pad-route.json \
    --image sha256:80baaa1948a240f8d394f03d80ff1762e86dd3810205dac2b9ce41896df94774
cmp /tmp/pad-routes.def.gz "$p/routes.def.gz"
cmp /tmp/pad-route.json "$p/route.json"
python "$d/fixture_routes.py" apply /tmp/receiver.def /tmp/receiver.gds /tmp/carrier-lefs \
    "$tech" "$p/routes.def.gz" /tmp/pad-control.def /tmp/pad-control.gds /tmp/pad-control.json
cmp /tmp/pad-control.json "$p/routing.json"
python "$d/probe_carrier.py" /tmp/pad-control.gds /tmp/pad-control.def /tmp/carrier-lefs \
    /tmp/pad-interfaces.json --placement-preview
cmp /tmp/pad-interfaces.json "$p/interfaces.json"
```

The checked-in compressed DEF contains the NETS section of the router output. `routes` requires the router input to be the one `prepare` writes from the parent, an unchanged blockage count, an empty violation report, the original terminals and the exact fixed geometry on the nine receiver nets. A 0.8 µm break in the Metal2 route of `static_pad1016_A` at (2,538.48 µm, 470.00 µm) makes the probe stop with `Open fixed carrier signal static_pad1016_A`. `open_pad_control.py /tmp/pad-control.gds /tmp/pad-control-open.gds` writes that copy.

## Oscillator and Kelvin signal routing

The next stage routes the oscillator bank's eighteen open signals and the Kelvin connections of the metal and via specimens. Its parent is the committed pad-control stage, GDS SHA-256 `a9889a18…` and DEF `85b3dcf5…`, with 259 nets fixed, and `fixture_routes.py` refuses another parent for either build below. The eighteen oscillator signals are the eight enables, the eight clock returns, the metered supply `ring_vro` and the local return `ring_vss`. Each of the last two joins one bank contact to its own force terminal at all eight oscillator addresses.

Two streams are recorded on that parent. The oscillator-only stream fixes the eighteen signals and has 277 connected regular nets. [Router input and result](oscillator-routing/route.json) · [Route geometry and hashes](oscillator-routing/routing.json) · [Mask connectivity](oscillator-routing/interfaces.json)

The joint stream is the one the following stages build on. It routes the same eighteen signals together with 44 Kelvin connections, because the oscillator supplies and the Kelvin sites 480 and 481 leave selector bank 30 through the same escapes. It has 321 connected regular nets of 1,638 and leaves 1,317 open. Both routes finished with zero detailed-router violations, and a second run of each gave the same routed DEF. The 250 pad-control routes and the nine receiver routes are unchanged in both. Neither stream draws metal inside any of the DEF's 9,082 blockages. [Router input and result](meander-routing/route.json) · [Route geometry and hashes](meander-routing/routing.json) · [Mask connectivity](meander-routing/interfaces.json)

### Kelvin site 481 is not connected

Eleven of the twelve four-terminal specimens are connected. The four connections of address 481, a MetalTop specimen, stay open. Its selector pins lie on the north edge of bank 30 between x = 1,667.75 and 1,670.65 µm. North of that edge the DEF's keepouts leave a minimum-width wire no way out of the 2 µm pocket above the pins on Metal1, Metal2, Metal3 or Metal5. On Metal4 the only gap runs west and ends at the VSS strap at x = 1,659.72 to 1,664.72 µm. `test_kelvin_carrier_routes.py` measures this from the committed input DEF, and finds the Metal3 exit that site 480 uses with the same measurement. Given the 259 fixed nets and only these four to route, the detailed router ended with eight shorts against those keepouts and that strap after 64 iterations, and a second run gave the same findings. [Recorded attempt](meander-routing/site-481.json)

The earlier record of this stage connected all twelve sites. It was routed on a DEF with 5,569 blockages that lacked these keepouts, so it does not show that the site can be reached on this die. Connecting site 481 needs a change to the selector-bank keepouts or the power strap in the placement stage, or a decision to drop the specimen. Neither is made here.

### Probe

The probe traces the saved masks of both streams as in the stages before: the package bonds, 184 bank bus contacts, 87 bank supply contacts, 1,287 specimen terminals, twelve bias contacts, eight capacitor plates, the oscillator return with its well-removal control, and both RO_READ paths. Every fixed net is one conductor that reaches no terminal of another declared net. `ring_vro` and `ring_vss` each reach their nine terminals and are two conductors.

The extraction cuts the metal under the Kelvin-resistor markers, so the four connections of a specimen are four conductors up to its body. The probe requires that for all eleven routed sites. It then reads the specimen bank's uncut metal and requires twelve conductors that each join the four labelled contacts of one address, with all 48 router pin windows on labelled metal. The earlier record compared a second full-die trace that replaced the bank's metal with its 48 pin windows. The marker cut now separates the terminals in the one extraction, so that second trace is no longer made.

`route_faults.py` writes four faulty copies of the joint stream and requires the probe to refuse each. The selector-contact check refuses both bridges before the probe reaches its Kelvin-site and supply checks, which the unit tests exercise on their own. [Fault controls](meander-routing/fault-controls.json)

| Fault | Probe refusal |
|---|---|
| 0.8 µm cut in the Metal2 trunk of `F1_465` at (543.20 µm, 3,350.00 µm) | `Open fixed carrier signal F1_465` |
| Metal2 bridge from `F1_465` to `S1_465` at y = 3,300.00 µm, ahead of the specimen | `DUT contact sw_bank_29.F1_465 expects sw_bank_29.F1_465 on its component, found sw_bank_29.F1_465, sw_bank_29.S1_465` |
| Metal2 bridge from `ring_vro` to `ring_vss` at y = 3,000.00 µm | `DUT contact sw_bank_30.F1_482 expects` the eight `F1` contacts of `ring_vro` and finds the eight `F2` contacts of `ring_vss` with them |
| 0.8 µm cut in the pad-control route `static_pad1016_A` | `Open fixed carrier signal static_pad1016_A` |

### Superseded records

The earlier oscillator-only record described GDS `76cdf42f…` on the pad-control GDS `af8df737…`. The earlier joint record described GDS `81917517…` with 325 connected nets on the receiver GDS `56d70846…` and routed the 250 pad controls again alongside the oscillator and Kelvin signals. Both are superseded because their parents placed the previous oscillator bank and carried 5,569 blockages instead of 9,082. The joint stream now keeps the committed pad-control routes fixed.

### Reproduction

Build the pad-control stream above first. The routes take about 40 seconds each in the OpenROAD image recorded above and ran on the workstation. Each probe takes about 20 minutes. Global routing reports congestion at the selector pins, where the keepouts leave a global cell no capacity, so `oscillator-routing/route.tcl` passes `-allow_congestion`. The detailed router decides, and `routes` refuses any finding.

```sh
export PYTHONPATH="$PWD"
d=flow/shuttle-stream
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
image=sha256:80baaa1948a240f8d394f03d80ff1762e86dd3810205dac2b9ce41896df94774
for stage in oscillators oscillators-and-kelvin; do
    case "$stage" in
        oscillators) p="$d/oscillator-routing" ;;
        oscillators-and-kelvin) p="$d/meander-routing" ;;
    esac
    python "$d/fixture_routes.py" prepare /tmp/pad-control.def "/tmp/$stage-router.def" --stage "$stage"
    mkdir -p "/tmp/$stage-route"
    CARRIER_INPUT="/tmp/$stage-router.def" CARRIER_LEFS=/tmp/carrier-lefs CARRIER_OUTPUT="/tmp/$stage-route" \
        openroad -no_init -exit "$d/oscillator-routing/route.tcl"
    python "$d/fixture_routes.py" routes /tmp/pad-control.def "/tmp/$stage-router.def" "/tmp/$stage-route" \
        "/tmp/$stage-routes.def.gz" "/tmp/$stage-route.json" --image "$image" --stage "$stage"
    cmp "/tmp/$stage-routes.def.gz" "$p/routes.def.gz"
    cmp "/tmp/$stage-route.json" "$p/route.json"
    python "$d/fixture_routes.py" apply /tmp/pad-control.def /tmp/pad-control.gds /tmp/carrier-lefs \
        "$tech" "$p/routes.def.gz" "/tmp/$stage.def" "/tmp/$stage.gds" "/tmp/$stage.json" --stage "$stage"
    cmp "/tmp/$stage.json" "$p/routing.json"
    python "$d/probe_carrier.py" "/tmp/$stage.gds" "/tmp/$stage.def" /tmp/carrier-lefs \
        "/tmp/$stage-interfaces.json" --placement-preview
    cmp "/tmp/$stage-interfaces.json" "$p/interfaces.json"
done
```

The attempt on site 481 uses the same parent and route script. The script ends with an error because the route has findings. `record` reads the router's report.

```sh
p="$d/meander-routing"
python "$d/route_attempt.py" input /tmp/pad-control.def /tmp/site-481-router.def --stage oscillators-and-kelvin
mkdir -p /tmp/site-481-route
CARRIER_INPUT=/tmp/site-481-router.def CARRIER_LEFS=/tmp/carrier-lefs CARRIER_OUTPUT=/tmp/site-481-route \
    openroad -no_init -exit "$d/oscillator-routing/route.tcl" || true
python "$d/route_attempt.py" record /tmp/pad-control.def /tmp/site-481-router.def /tmp/site-481-route \
    /tmp/site-481.json --image "$image" --stage oscillators-and-kelvin
cmp /tmp/site-481.json "$p/site-481.json"
python "$d/route_faults.py" record /tmp/oscillators-and-kelvin.gds /tmp/fault-controls.json \
    --probe /tmp/oscillators-and-kelvin.def /tmp/carrier-lefs
cmp /tmp/fault-controls.json "$p/fault-controls.json"
```
