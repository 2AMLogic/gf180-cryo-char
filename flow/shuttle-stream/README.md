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

The fill used KLayout 0.30.12, open_pdks `792ef67037d74c8c51811eab3ce23cf793491296` and the baseline archive's `invoke-fill.rb` with eight threads and `Metal2_ignore_active=true`. To repeat the fill, set `pdk` to that release's `gf180mcuD` directory and `unfilled` to the rebuilt stream. Retrieve the saved GDS and DEF from `repaired.artifacts.json` to compare the refill by `geometry_digest` and run the antenna check on the saved candidate. The digest has to be the same in both; the bytes need not be. A re-run reproduces the stream's geometry and not its bytes, because a GDS carries its write time and the fill threads write their polygons in an order that changes from run to run: the replay on the Spot fleet on December 5 ([build record](../../layout/build/records/20261205-092228-18dca38-five-macro-repaired/record.md)) gave `3ef34468…` for this stream, with this candidate's geometry digest and polygon counts.

```sh
klayout -b -r "$baseline/invoke-fill.rb" -rd deck="$pdk/libs.tech/klayout/tech/scripts/fill_all.rb" \
  -rd input="$unfilled" -rd output="$PWD/refilled.gds"

klt artifact get flow/shuttle-stream/repaired.artifacts.json#five-macro-repaired.gds -o repaired.gds
klt artifact get flow/shuttle-stream/repaired.artifacts.json#five-macro-repaired.def -o repaired.def
uv run --no-project --python 3.12 --with klayout==0.30.14 python flow/shuttle-stream/check_fill.py \
  "$unfilled" refilled.gds readback.json --reference flow/shuttle-stream/fill-reference.json
klt stats --format json --geometry-digest refilled.gds > refilled.stats.json
klt stats --format json --geometry-digest repaired.gds > repaired.stats.json
klayout -b -r "$pdk/libs.tech/klayout/tech/drc/gf180mcu.drc" -rd input=repaired.gds \
  -rd report=antenna.klayout.lyrdb -rd topcell=chip_top -rd variant=gf180mcuD \
  -rd decks=antenna -rd workers=2 -rd threads=1
```

The filled candidate is 169,841,162 bytes, SHA-256 `b7d9956a6028427a4d05a774179bfd4df812e250bf9fabf51ecbcfc21eeae125`. Its seven dummy layers passed the fill readback and its standalone pinned antenna deck reported zero violations. The selected metal and via checks also returned zero markers across 18 rules, including all five that failed in the original record. All 91,036 named connectivity probes resolved on the filled GDS. The artifact `five-macro-repaired-reports.tar.gz` contains the input identities, both antenna reports, the selected DRC report, OpenROAD log, placement and fill readbacks, and connectivity results.

The repaired GDS (`b7d9956a…`, 169,841,162 bytes) passed the official wafer.space precheck on December 4. All five violation counts were zero. The December 3 run passed on the earlier `aed69119…` GDS (170,913,636 bytes). It passed its die-level DRC and LVS on December 5 under #91 (record `20261205-073811-f5aba51-five-macro-repaired`), and `layout/die.json` has named it since December 5 (#93). Its build record is this fill replayed on the Spot fleet, [layout/build/records/20261205-092228-18dca38-five-macro-repaired](../../layout/build/records/20261205-092228-18dca38-five-macro-repaired/record.md): the replay reproduces the stream's geometry digest and polygon counts, and not its bytes, because a GDS carries its write time and the order its fill threads wrote in. [December 4 precheck record](../../layout/precheck/records/20261204-101055-8eace96-five-macro-integration/record.md) · [December 3 precheck record](../../layout/precheck/records/20261204-054224-9da807a-five-macro-integration/record.md)

## Compact selection block with physical capacitors

The saved selection block contains all 29 switch banks and the four physical MIM capacitor masters. Its top cell is `selection_top`. Read the block and its measured plate contacts directly. [Compressed GDS](populated-selection.gds.gz) · [Readback record](populated-selection.json)

The readback record names the saved block by the SHA-256 of its GDS, and `python -m layout.stored path selection` prints a verified copy of the file that holds it. LEF staging (`selection-carrier/stage_lefs.py`) checks the `sw_bank_26` abstract against that revision before it writes any file, and the replays below stop when it refuses.

**Earlier selection.** #191 rebuilt the selection path after the carrier records in this directory were made: codes 418 and 427–429 are built, `sw_bank_26` has twelve members and sits at the east column, and the MOS-capacitor master has twenty cells. Every record here still describes the earlier selection and is left as recorded, with its pins and hashes. The three selection outputs the trials consumed that the rebuild replaced are kept under [earlier-selection/](earlier-selection/inputs.json) with the digests the records cite: the bus interface, the routing stream, the 187 µm `sw_bank_26` abstract and the sixteen-cell MOS-capacitor master with its socket. `earlier_selection.py` resolves them, so a replay of a saved record reads those copies and never the current tree. **Every replay command in this README needs `CRYO_EARLIER_SELECTION=1` in its environment**, and each block below exports it. The one switch makes `stage_lefs.py` stage the kept bank abstract (and check its size against the saved block, refusing the rebuilt one), `specimen_banks.py` and the drivers built on it (`exit_layers.py`, `decoder_first.py`, `isofet_exits.py`) cut their views from the kept masters, and `place_specimens.py`, `probe_carrier.py` and `route_faults.py` read the kept bus interface. [`verification/test_earlier_selection.py`](../../verification/test_earlier_selection.py) runs those entry points and compares them with the records; the same test shows that the kept masters differ from the current ones in that bank alone. Regenerating the carrier on the rebuilt selection remains [#90](https://github.com/2AMLogic/gf180-cryo-char/issues/90)'s integration.

For a replay from the original masks, use the unfilled carrier supplied as `input.gds` in the source archive of project runner job `cryo93-fill-m23-20261203T054004Z-s00`. Its SHA-256 is `fb05be24ebf03255545a5cebf3b7f456ae85864df4f221178fa3cbc9f407c106`. Run the builder with the pinned KLayout Python package at version 0.30.14.

```sh
gzip -dc flow/shuttle-stream/earlier-selection/layout/selection/routing.gds.gz > /tmp/earlier-routing.gds
python flow/shuttle-stream/populate_selection.py /tmp/earlier-routing.gds \
    /path/to/input.gds /tmp/selection-populated.gds /tmp/selection-populated.json
cmp /tmp/selection-populated.json flow/shuttle-stream/populated-selection.json
```

The builder accounts for each physical capacitor's local origin. After writing the stream it checks the 29 bank hierarchies, four capacitor hierarchies, placements and parent wiring. On the eight device nets of bank 28 it traces the parent metal and vias from the labelled bank pin to the force and sense access areas. Each of the 16 accesses overlaps its labelled physical electrode over 3.2 µm². A regression opens the wire to the sense contact on capacitor 452 and requires readback to identify that contact.

The next full-die route must use these compact placements when generating the power grid and routing the carrier signals. The previous carrier's Metal3 wiring intersects the selection routing at ten locations, and its upper-metal power grid crosses the relocated capacitor footprints. Controller-to-bank wiring, bank power, other device families and full-die signoff are tracked in [#90](https://github.com/2AMLogic/gf180-cryo-char/issues/90) and [#91](https://github.com/2AMLogic/gf180-cryo-char/issues/91).

## Powering the compact selection block

The routed readout controller and all 29 switch banks share a core power mesh. On a fresh read of the saved `powered_selection` stream, KLayout traces the two controller VDD stripes and three VSS stripes to all 87 bank supply contacts. All 2,479 other labelled bank contacts remain clear of the supply rails. Removing one Via2 disconnects only bank 3's VDD contact. Adding a Metal5 bridge joins the rails. [Physical readback](selection-power/record.json)

The mesh uses the compact capacitor placements and the 249.47 µm controller. Moving the vertical VDD stripes 0.1 µm east gives capacitor 455 at least 2 µm of clearance to its existing dummy metal. The VSS stripe positions are preserved. The builder opens windows in 15 banks' dummy fill around the new power connections and checks the 2 µm clearance on Metal2 through Metal5 after serialization. [Bank power routes](selection-power/connections.csv)

The block leaves Metal2 and Metal3 of every bank free of dummy fill. Carrier signals leave the bank pins on Metal2 and cross the bank rows on Metal3, and the rows sit 4 µm apart. With 2 µm of clearance reserved around each bank's own fill, those two layers closed the channel wherever fill faced a pin. After cutting the power windows the builder removes 221,952.66 µm² of Metal2 and 148,755.45 µm² of Metal3 dummy from the 29 fill cells and records the area per bank. It keeps the Metal1, Metal4 and Metal5 fill and refuses a saved block with dummy left on either cleared layer. The density recorded for each standalone bank in `layout/selection` describes the bank before this cut. On the placed die the two layers' drawn and dummy metal falls from 24.31% to 23.20% (Metal2) and from 30.38% to 29.64% (Metal3) of the die area, which the die fill that runs after routing has to close. [Area removed per bank](selection-power/record.json)

Fourteen bank straps land on an existing same-rail Via4. The generator reuses those cuts and checks cut dimensions and minimum spacing on the serialized block. The foundry deck independently checked V2.1, V2.2a, V2.2b, V3.1, V3.2a, V3.2b, V4.1, V4.2a and V4.2b on GDS `1a74e0974271cea1f336900408c9f31985cc813af205fbda3c9bdf4c656b55fb`. All nine categories are present with zero findings, including array spacing. [Native report](selection-power/via-drc.lyrdb) · [Foundry rules](https://gf180mcu-pdk.readthedocs.io/en/latest/physical_verification/design_manual/drm_07_15.html)

```sh
klayout -b -r "$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc" \
    -rd input=/tmp/powered.gds -rd report=/tmp/vias.lyrdb -rd variant=D \
    -rd run_mode=tiling -rd threads=8 \
    -rd decks=V2.1,V2.2a,V2.2b,V3.1,V3.2a,V3.2b,V4.1,V4.2a,V4.2b
```

Rebuild the physical block with KLayout Python 0.30.14 from the repository root.

```sh
selection="$(python -m layout.stored path power-selection)" &&
mesh="$(python -m layout.stored path power-mesh)" &&
python flow/shuttle-stream/selection_power.py build \
    "$selection" flow/readout/cryo_char_ctrl.gds "$mesh" /tmp/powered.gds /tmp/power.json &&
cmp /tmp/power.json flow/shuttle-stream/selection-power/record.json
```

`layout.stored path` prints a verified copy of the file the power record names: today the bytes of `populated-selection.gds.gz` and `selection-power/core-mesh.gds.gz`, which the record binds by their gzip digests. A later selection or mesh over the 5 MB tracked-layout limit is held by the artifact store, and the same command fetches it under custody (a broker-backed `klt artifact verify`, then a hash-checked `klt artifact get`) and stops the replay when that fails. The saved gzip streams and this record stay as they are. [Rule](../../layout/README.md#layouts-over-5-mb-issue-488)

To regenerate the mesh and its routed DEF in OpenROAD, use the project route PDK's nominal technology LEF and the original Kelvin capacitor LEF. The physical-model replay above uses the checked-in mesh directly.

```sh
git show 1275dfcb3f0a96c07dca6ea689ccc814293e0424:layout/mim/mim_kelvin.lef > /tmp/kelvin.lef &&
python flow/shuttle-stream/selection-power/replay_grid.py \
    "$PDK_ROOT/gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0/techlef/gf180mcu_fd_sc_mcu7t5v0__nom.tlef" \
    /tmp/kelvin.lef /tmp/selection-grid &&
python flow/shuttle-stream/selection_power.py mesh /tmp/selection-grid/core-shapes.txt /tmp/core-mesh.gds &&
python -m layout.stored reproduce power-mesh /tmp/core-mesh.gds
```

`reproduce` compares the regenerated bytes by SHA-256 with the mesh the power record names, decompressed when it is the saved gzip. It needs no artifact broker and does not claim custody of a stored revision.

This block is ready for carrier routing. Full-die pad hookups, the detailed decoder signal routes, remaining specimens and density after final fill are part of the integrated chip's verification.

## Full-slot compact carrier

The placement preview puts the 29 physical selection banks, four capacitor specimens and the 249.47 µm readout controller inside the original 1,140-instance I/O frame. OpenROAD imports nine pad buses and eight capacitor nets with 217 terminals, 90 decoder nets with 822 bank inputs, and the 273 pad and static-control nets. [Placement image](figures/compact-carrier-placement.png) · [Saved GDS measurements](selection-carrier/placement.json) · [Routing input](selection-carrier/carrier-input.def.gz)

The original north and west pad-control rows overlapped the compact blocks. Ten tie groups moved together with their taps, followpin rails and via stacks. All 65 moved cells remain on the placement grid. The streamer compares all 34 macro hierarchies with their physical sources and rejects a static tie or tap overlapping a macro.

The archived placement and connectivity reports describe the preview before the package strap repair (DEF `7f08419c…`, GDS `1c2e32b4…`). Its full-die metal connectivity check traced the nine analog pads to all 184 bank bus contacts, and the eight VDD and ten VSS bonds to all 87 bank supply contacts. It found eight separate capacitor plates at the 16 force and sense accesses. All 363 digital signal nets remain open in this placement preview. KLayout repeated this check on the GDS with the corrected supply vias from #254. Spot group `cryo90-moved-ties-carrier-probe-20261204c` checked the preceding layout. The earlier official five-macro precheck applies to the GDS in #251. [Full-die connectivity report](selection-carrier/physical-interfaces.json)

The current routing input extends all 108 Metal2 straps 0.45 µm past their ring landing centers. Finger 2 on pads 2 and 3 keeps its pad contact and moves the via stack 5 nm along the Metal5 ring. Two-cut Via3 and Via4 arrays fit the compact Metal4 stripe gap at both sites. On the decompressed DEF, V2.3b fell from 216 to zero, M4.2a from two to zero, and V4.2b from eight to zero. All 24 checks in the padframe-power deck replay returned zero. The record keeps that repair on the DEF it was made on (`5e737b5c…`). Its `current` entry replays the same deck on the committed input (`ac927582…`), which differs only in its dummy-metal blockages, and again returns zero on all 24. [DEF hashes and rule counts](selection-carrier/pad-strap-drc.json)

Reading the saved GDS gives **4.84% open area** in the 2,886.8 × 1,240.2 µm bounding rectangle of the 29 banks and four capacitors. Including the separately placed controller gives a 2,886.8 × 2,760.0 µm rectangle with **56.46% open area**. Both measurements use the union of the physical macro footprints.

The die-level SPICE generator maps both force and sense accesses for each capacitor plate to its GDS terminal. For specimen 452, for example, the `bot` and `top` pins connect to `F2_452` and `F1_452`. Separate DEF nets assigned to one physical plate produce an error.

### Reproduce the preview and route

Start with the powered GDS, Kelvin capacitor LEF and `core.def` from the preceding section. The carrier baseline is `layout/diecheck/in/five-macro.def` in the original `cryo4-diecheck-five-macro-20261203a-s00` job input. The unfilled frame is `input.gds` in the `cryo93-fill-m23-20261203T054004Z-s00` job input. Both input checksums are in the records above. Use the same pinned route PDK for the technology and I/O LEFs.

```sh
export CRYO_EARLIER_SELECTION=1
python flow/shuttle-stream/selection-carrier/stage_lefs.py \
    "$PDK_ROOT/gf180mcuD" /tmp/kelvin.lef /tmp/carrier-lefs &&
python flow/shuttle-stream/prepare_carrier.py /tmp/five-macro.def /tmp/selection-grid/core.def \
    /tmp/powered.gds /tmp/carrier-input.def /tmp/carrier-input.json &&
cmp /tmp/carrier-input.json flow/shuttle-stream/selection-carrier/preparation.json &&
python flow/shuttle-stream/stream_carrier.py /tmp/input.gds /tmp/powered.gds /tmp/carrier-input.def \
    /tmp/carrier-lefs "$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt" \
    /tmp/carrier-placement.gds /tmp/placement.json --placement-preview &&
python flow/shuttle-stream/probe_carrier.py /tmp/carrier-placement.gds /tmp/carrier-input.def \
    /tmp/carrier-lefs /tmp/physical-interfaces.json --placement-preview
```

To repeat the strap checks directly on the committed routing input, use the staged LEFs above.

```sh
gzip -dc flow/shuttle-stream/selection-carrier/carrier-input.def.gz > /tmp/carrier-input.def
python flow/padframe-power/check_deck.py /tmp/carrier-input.def /tmp/strap-counts.json \
    --lef-dir /tmp/carrier-lefs --technology "$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
jq -e -s '.[0].counts == .[1].current.counts' /tmp/strap-counts.json \
    flow/shuttle-stream/selection-carrier/pad-strap-drc.json
```

The full detailed router runs on the Spot pool. Set `CARRIER_INPUT`, `CARRIER_LEFS` and `CARRIER_OUTPUT` before invoking `openroad -no_init -exit flow/shuttle-stream/selection-carrier/route.tcl`. Stream its routed DEF with the same command and omit `--placement-preview`. Run `probe_carrier.py chip_top.gds routed.def /tmp/carrier-lefs probe.json` to trace the package bonds, all bank contacts, capacitor isolation and digital endpoints on the resulting GDS. It applies the GF180D deck's FUSEtop exclusion to ordinary via connectivity over the MIM dielectric. It also cuts the metal under the Kelvin-resistor markers (110/11–15) so a resistor body is a device and not a wire, and a second, substrate-aware extraction joins every contact on P+ active outside NWELL and DNWELL through the common p-substrate. The probe rejects an oscillator return that reaches a package rail, an analog bus or another specimen's grounded contact that way, in a placement preview as in a routed run. It then removes the oscillator bank's isolating wells and requires the same trace to report the bypass. The result is recorded under `oscillator_return`. The die-level LVS, native DRC and official wafer.space precheck still apply to the final artifact.

## Carrier with the eleven specimen banks

The next placement contains 45 core macros. It brings the five transistor-array banks, isolated transistors, MOS capacitors, area diodes, precision resistors, metal and via chains, and ring oscillators into the same die as the controller, selection banks and MIM capacitors. The 11 added bank footprints total 0.531395 mm². All 45 macros occupy 4.000445 mm² in the same 2,886.8 × 2,760.0 µm bounding rectangle. Its open fraction is 49.79%. [Annotated placement](figures/specimen-carrier-placement.png) · [Full-die KLayout rendering](figures/specimen-carrier-masks.png) · [Placement manifest](device-carrier/placement.json) · [Input DEF](device-carrier/input.def.gz)

Each added master retains the source GDS as a child. Its routing view brings the published contact names to the top of the macro and checks each pin window against actual metal. This includes the 64 Metal3 labels inside the isolated-FET bank's sixteen children. Reading back the saved GDS checks each new hierarchy and every earlier pad, bank, controller, tie and marker against its source. The placement search uses specimen-to-selector pin distance, keeps the fixed analog wiring clear and interrupts the upper metal supply grid around each new block. Twelve fixed routes attach ten specimen bias terminals and two substrate-connected diode selector terminals to stripes with a continuous Metal4–Via4–Metal5 path to the corresponding outer ring. Their metal and via geometries match an independent DEF readback on each routing layer.

### Oscillator return

The oscillator bank is the isolated-return mask recorded for [issue #269](https://github.com/2AMLogic/gf180-cryo-char/issues/269), SHA-256 `87600d0f…`. Its eight rings and level shifters sit in local P-wells inside deep Nwell, so the local return `vss` has no contact to the common substrate. The substrate guards leave on a separate contact, `vsub`. The placement straps `vsub` to package VSS and the shifter supply `vprog` to package VDD. The DEF assigns `vss` only to `ring_vss` with the eight pair-2 force terminals, and `vro` to `ring_vro` with the eight pair-1 terminals. The bank keeps the placement origin and the 21 contact positions of the bank it replaces. Its outline grows to 310.41 × 421.56 µm. The carrier takes the mask from the generator: `mask_path()` in `specimen_banks.py` reads the `ro_bank.gds` that `RO_BANK_GDS` names, the output of `generate.py` beside the mask, and checks its uncompressed SHA-256 against `evidence.json` before any view is cut, refusing a stream of any other digest. Unset, it reads the committed archive, which the generator's replay holds equal to that output. Either way the views are the same bytes, so the saved placement stands ([supplying the generator's output](#routing-input)). [Bank record](../../design/ro-isolation/return-trial/bank/README.md)

The four contacts `vss`, `vro`, `vprog` and `vsub` lie 18 µm inside the mask, under its dummy metal. The view adds a Metal2 lead from each contact straight to the north edge and cuts the bank's own Metal2 dummy back to 2 µm from the leads, removing 128.22 µm². It applies the same cut to the comparison source, so the readback still compares every other mask of the bank. The regression test moves one drawn polygon of that source outside the four lead keepouts and checks that the comparison rejects the placed bank against it. The foundry GF180D deck reports zero findings in 763 categories on this view. Without the cut it reports four DM2.3 findings. [Native report](device-carrier/oscillator-view-drc.lyrdb)

The probe extracts the saved die a second time with every contact on P+ active outside Nwell and deep Nwell joined through the common substrate. On that extraction the local return reaches no package rail, no analog bus and none of the seven specimen banks' grounded VSS contacts. A window around the placed bank repeats the bank's own check. Its 1,188 local pickups stay on the return, its 4,208 guard pickups stay on substrate and all 30 deep Nwells keep their recorded bias and oxide class. The probe then deletes the bank's deep Nwell and P-well masks and repeats both traces. The return now reaches package VSS and all seven grounded contacts, and all 5,396 pickups join the substrate. The selector switches themselves are not extracted in this check. [Physical interface report](device-carrier/physical-interfaces.json)

### Routing input

The device DEF is built on the committed parent `selection-carrier/carrier-input.def.gz` (SHA-256 `ac927582…`), and the generator refuses any other parent. It keeps all 5,910 inherited dummy-metal blockages. The parent had 8,730 before the selection banks gave up their Metal2 and Metal3 fill. A LEF obstruction ends at its macro outline, so the 2 µm clearance around dummy metal near a bank edge extends beyond it. Six banks have such clearance: isolated FETs, MOS capacitors, area diodes, precision resistors, metal and via chains, and oscillators. The DEF carries it as 352 further die-level blockages on Metal1 to Metal5, for 6,262 in total. The router adds one wire spacing to every blockage, so dummy exactly 2 µm from a pin leaves no room to land on it. The view builder cuts a bank's dummy back wherever it lies within 2 µm plus one wire spacing of a pin window on the pin's layer, and refuses a view that still has dummy that close. Four views are cut: 0.0904 µm² of Metal2 in the area-diode bank, 0.16 µm² of Metal2 in the precision-resistor bank, 10.56 µm² of Metal3 in the MOS-capacitor bank and 48.89 µm² of Metal3 in the isolated-FET bank. The oscillator view is not touched.

The input describes 1,636 signal nets, including 1,273 for this integration. It includes independent force and sense paths for both placements of every precision resistor and connects the eight oscillator enable/clock pairs in controller port order. The diode bank joins the anodes of 445 and 450 to its substrate rail. The meander bank on main carries all twelve Kelvin sites, including the MetalTop devices at 468, 474 and 481, so no selector contact is left without a specimen. The oscillator receiver controls `read` and `read_b` take their source from select-register bit `SEL1[4]` ([Decision 0005](../../spec/0005-oscillator-receiver-mode.md)); this placement leaves them unconnected ([issue #257](https://github.com/2AMLogic/gf180-cryo-char/issues/257)). The saved placement passed a conductor-level check against the package rails and analog buses. All twelve intended device-bias terminals, 87 selector supply contacts, 184 bank-to-bus contacts, eight isolated MIM plates and 1,287 device terminals were checked. Its 1,636 declared signal nets still require routing. Full-chip fill, DRC, LVS and the wafer.space precheck also remain open.

To reproduce, start with the 34-macro placement GDS, the committed input DEF and the technology/LEF directory from the preceding section. Run from the repository root with KLayout Python 0.30.14. The probe takes about 20 minutes. The `generate.py` line and the `RO_BANK_GDS` export after it build the oscillator bank with its generator on the recording platform and supply its `ro_bank.gds` to placement; without `RO_BANK_GDS` the carrier reads the committed archive of that output.

```sh
export PYTHONPATH="$PWD"
export CRYO_EARLIER_SELECTION=1
gzip -dc flow/shuttle-stream/selection-carrier/carrier-input.def.gz > /tmp/carrier-input.def
python design/ro-isolation/return-trial/bank/generate.py --pdk "$PDK_ROOT/gf180mcuD" --out /tmp/ro-bank --check
export RO_BANK_GDS=/tmp/ro-bank/ro_bank.gds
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

`RO_BANK_GDS` names the generator's `ro_bank.gds`, and `mask_path()` holds it to the uncompressed SHA-256 `evidence.json` records, `87600d0f…`, before the views are cut; the [bank build flow](../../design/ro-isolation/return-trial/bank/README.md#build-flow) names its pinned tools, the recorded routed DEF among them. The generator reproduces that digest on the recording platform only, `darwin-arm64` with Python 3.12.13 and KLayout 0.30.14 in `build-record.json`, because the pinned fill script orders the dummy shapes as its host does. On another host `--check` passes on layout identity and writes the same mask with its fill records in another order: `9c11295c…` on `linux-x86_64` with Python 3.13.18 and KLayout 0.30.14, the worker this supply was verified on. The carrier refuses such a stream by digest, because the views and the saved placement are pinned to the recorded bytes; build on the recording platform and copy `ro_bank.gds` to the placement host, or leave `RO_BANK_GDS` unset there. With the exact-digest stream and with the archive alike, the views come out at SHA-256 `d9ea0c4c…`, the manifest's `specimen_views_sha256`, with identical abstracts and contacts, and the readback compares the placed bank with the generated source shape for shape after the four-lead cut. The other inputs of every replay are as before: under `CRYO_EARLIER_SELECTION=1` they are the kept copies under [earlier-selection/](earlier-selection/inputs.json).

The oscillator view's native check uses KLayout 0.30.12 and the GF180D deck from open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`. The same command with `topcell` set to `dut_moscap_bank`, `dut_isofet_bank`, `dut_area_diode_bank` or `dut_pres_bank` checks the four views cut at their pins. Each report has all 763 categories and no finding. [MOS capacitors](device-carrier/moscap-view-drc.lyrdb) · [Isolated FETs](device-carrier/isofet-view-drc.lyrdb) · [Area diodes](device-carrier/area-diode-view-drc.lyrdb) · [Precision resistors](device-carrier/pres-view-drc.lyrdb)

```sh
klayout -b -r "$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc" \
    -rd input=/tmp/device-views.gds -rd report=/tmp/oscillator-view.lyrdb \
    -rd topcell=dut_ro_bank -rd variant=D -rd run_mode=deep -rd threads=2
```

### Trial route of the whole netlist

Kelvin site 481 could not be routed on the earlier input ([issue #267](https://github.com/2AMLogic/gf180-cryo-char/issues/267)). Its four selector pins leave bank 30 on Metal2 at y = 4,555 µm, just east of a VSS strap, and bank 26 starts 4 µm further north. The 2 µm clearances of the two banks' own Metal2 and Metal3 fill met in that channel and closed every layer within 2 µm of the pins. The strap is power metal and stays where it was. With the banks' Metal2 and Metal3 fill gone, a minimum wire with full spacing reaches 60 µm north of each of the four pins on both layers.

`trial_route.py` then routes every signal of this input in stage order with OpenROAD. Each stage sees the earlier stages' routes fixed and their metal blocked, and a net named in a detailed-router finding is left open. The trial is evidence about the placement. Its routes are not installed, and it runs with more threads than the routing stages and caps the stages that do not converge.

| Stage | Nets | Router findings | Nets left open | Iterations (cap) | Wall time |
| --- | ---: | ---: | ---: | ---: | ---: |
| Receiver | 9 | 0 | 0 | 1 (64) | 9 s |
| Pad controls | 250 | 0 | 0 | 3 (64) | 13 s |
| Oscillators and Kelvin sites, with 481 | 66 | 0 | 0 | 3 (64) | 23 s |
| Passive banks | 103 | 0 | 0 | 5 (64) | 75 s |
| Controller to package | 16 | 0 | 0 | 2 (64) | 15 s |
| Isolated FETs | 64 | 1,737 | 64 | 12 (12) | 661 s |
| Controller to selector banks | 90 | 8 | 2 | 61 (64) | 623 s |
| Native NMOS array | 120 | 308 | 39 | 16 (16) | 312 s |
| Thick-oxide NMOS array | 168 | 832 | 81 | 16 (16) | 658 s |
| Thick-oxide PMOS array | 224 | 2,301 | 153 | 16 (16) | 1,085 s |
| Thin-oxide NMOS array | 240 | 2,930 | 190 | 16 (16) | 1,386 s |
| Thin-oxide PMOS array | 288 | 3,367 | 244 | 16 (16) | 4,046 s |

The first five stages, 444 nets, were detailed-routed with no finding and no global-routing overflow. The other seven were detailed-routed too but did not close: 773 of their 1,194 nets are open. This trial took the controller-to-package nets before the isolated FETs, and the routing stages take them after. The isolated-FET bank has all 64 terminals on Metal3 inside its outline, under its own dummy metal, which with its clearance covers every routing layer from 66% (Metal1) to 100% (Metal4 and Metal5) of the bank. Most of its findings are shorts between its own nets on Metal2 inside the bank. The two open decoder nets, `member_enable[7]` and `member_enable[9]`, end on Metal2 runs at x = 1,913.4 µm and 1,977.2 µm that cross obstructions between y = 3,574 µm and 3,708 µm. Four of the five array stages start with 1,456 to 3,406 overflowed global-routing cells, and all five were cut off at 16 iterations, so their counts are where the router stood and not a proof that the nets cannot be routed. None of these failures is at a selector pin closed by bank fill. [Stages, findings and open nets](device-carrier/trial-routing.json)

```sh
d=flow/shuttle-stream
export CRYO_EARLIER_SELECTION=1
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
python "$d/trial_route.py" init /tmp/device-carrier.def /tmp/receiver.def /tmp/trial/start.def
state=/tmp/trial/start.def
for stage in receiver pad-controls oscillators-and-kelvin passives package; do
    python "$d/trial_route.py" stage "$state" "$stage" "/tmp/trial/$stage" "/tmp/trial/after-$stage.def" \
        /tmp/carrier-lefs "$tech" --threads 14
    state="/tmp/trial/after-$stage.def"
done
```

Continue with `isolated-fets --iterations 12`, `decoder`, and the five `array-*` stages in the table's order with `--iterations 16`, all with `--threads 16`. `trial_route.py record` then rebuilds each router input from the stage before it, refuses one that differs, and writes the record. `/tmp/receiver.def` is the receiver stage's DEF from the section below.

### Isolated-FET exits

The isolated-FET stage of the trial fails before a route is drawn: the bank's view publishes no way out for its 64 terminals. `sealed_pins` in `specimen_banks.py` measures it on the LEF's terms. A wire centre keeps half its width and one spacing from every obstruction on its layer and a stacked via 0.48 µm, and the wire is out once its centre lies one dummy clearance beyond the outline. On the committed views the function returns the 64 nets the trial left open, `F1_401` to `F4_416`, and no pin of the MOS-capacitor, precision-resistor and area-diode banks, whose stage closed with no finding. The LEF obstructs 87.05 % of the bank's Metal3, where every terminal sits, 99.98 % of its Metal4 and of its Metal5, and the Metal2 landing under each terminal on Metal2, so a terminal's wire can neither turn, rise nor leave.

`specimen_banks.py --exits` builds the views with the bank's Metal3 and Metal4 dummy removed inside its outline (`EXITS`): 7,402.39 µm² and 9,968.28 µm², in place of the 48.89 µm² cut back at the pins. The LEF then publishes no obstruction on either layer, neither layer keeps a clearance beyond the outline, `sealed_pins` returns no pin, and a view that still seals one is refused. The other ten views and LEFs are those of the committed build.

The native GF180D deck on this view, variant D in deep mode, declares 765 categories and reports two markers, `M3.4` and `M4.4`: Metal3 covers 0.21 % of the bank and Metal4 0.00 %, where both rules ask for 30 %. On a view that drops only Metal4 it declares 764 and reports `M4.4` alone, and on the committed view 763 and none. Each marker is the bank's whole outline, and no other rule differs among the three reports. [Both layers](device-carrier/isofet-exits-view-drc.lyrdb) · [Metal4 alone](device-carrier/isofet-metal4-view-drc.lyrdb) · [Metal2 and Metal3](device-carrier/isofet-metal2-metal3-view-drc.lyrdb) The two layers are handed to the routes, and the density of both is for the routes and the die fill to close.

The committed placement, trial and streams are still built without the exits, and `test_specimen_carrier.py` keeps them bound to the committed views. They change together if the chain is rebuilt with `--exits`: the views and the placement GDS take new digests, the placement DEF loses the bank's eight Metal3 and Metal4 keepouts beyond its outline, and every stage after the placement re-records on them. The exits reach the die another way: as a [stage on the installed carrier](#opening-the-isolated-fet-bank-on-the-installed-carrier), which leaves them as recorded.

The stage was measured with the exits on 2026-12-05 on a cloud worker, with OpenROAD `26Q3-1510-g6cb3f2b704` from `openroad/orfs@sha256:bb7f3169…` on two threads. [Record](device-carrier/isofet-exits-trial.json) The router input is the committed placement DEF with those eight keepouts removed, as the rebuilt placement carries it, and the views built with `--exits`. No receiver stage precedes it there: its seven static pad nets were routed with the pad controls and its two nets are absent, so 442 nets are fixed where the trial fixes 444. The four stages before closed again with no finding: 257, 66, 103 and 16 nets in 43, 65, 119 and 66 s. The global router reports no overflow, where the recorded trial reports 553, and the detailed router ends with no finding after 16 iterations with all 64 nets routed, in 1,225 s. The 64 nets total 193 mm of global route, 3.0 mm each: 34 leave the specimen row west of `spec_454`, reaching x = 451.4 µm, and 30 through the channel east of it, and all 64 rise north of the selector banks to their contacts at y = 4,660 µm. This is a measurement of the exits and not the trial: `trial-routing.json` keeps the stage at 64 open until the trial is rerun on the rebuilt placement. With the eight keepouts still in the DEF, the same stage ends at its cap of 32 iterations with 63 findings within 4 µm of the bank's west edge and 19 nets open.

Metal4 alone also opens the bank under `sealed_pins`, as Metal3 alone does, so the LEF does not choose the layers. The router did, on two chains that differ only in the bank's view and its keepouts. On 2026-12-05, with the committed driver, the image above and two threads, the view with Metal4 alone and the view with both layers were each routed from the committed placement DEF without the keepouts of the dropped layers, 6,258 and 6,254 blockages. [Comparison record](device-carrier/isofet-exits-layers.json) The four stages before closed with no finding on both. With Metal4 alone the isolated-FET stage ended at its cap of 48 iterations, after 46, with three findings and `F3_411` and `F4_409` open, and the global router reported 397 overflowed cells. With both layers it ended at the cap with one finding and `F1_401` open, and no overflow. `EXITS` keeps both layers on that difference. A second Metal4-only chain reproduced every router input and the result, and the pair's stage run again from the same state on four threads gave the same routes and the same finding.

Neither chain closes the stage, where the record above closed it. Each ends with a Metal3 short to `F2_454`, the fixed 0.5 µm Metal3 stripe along the west side of `spec_454` at x = 486 µm, from y = 3,425.8 to y = 4,450 µm. The other two findings of Metal4 alone set `F3_411` against Metal5 obstructions between x = 488 and x = 489 µm. With both layers the other nets cross the stripe's line below its south end on Metal1, Metal3 and Metal5, above its north end on Metal1, Metal3, Metal4 and Metal5, and within its span on Metal1 and Metal5. The exits are necessary and not sufficient, and the rebuild has to measure the stage again on the placement it produces. `drop_keepouts` in `place_specimens.py` rebuilds each router input from the committed placement and views, and `test_specimen_carrier.py` compares both with the record's digests.

### Decoder before the isolated FETs, with the MIM corridor closed

The trial above takes the isolated FETs before the decoder, and on the exits 30 of their 64 nets leave the specimen row through the corridor between the two large MIM specimens: the rectangle from the east edge of `spec_454` to the west edge of `spec_455`, x = 1,767.0 to 2,096.0 µm, from y = 3,419.8 to 4,459.8 µm. The decoder's escapes to the selector banks above `spec_452` and `spec_453` pass through the same rectangle, and 51 of the 90 nets of the closed decoder enter it. Its two open nets end on Metal2 runs at x = 1,913.4 and 1,977.2 µm that cross `spec_452` and the clearance of its north-edge dummy: the dummy reaches the specimen's outline, and the Metal2 and Metal3 keepouts around it end at y = 3,707.8 µm, 1.2 µm below `sw_bank_02`.

`decoder_first.py` measures the two settings of the operator's route of 2026-12-05 without changing the committed trial's driver or router script, which its records bind by digest. It routes the four stages before from the committed placement with the exits through the committed driver's own `router_input` and `collect`, then the decoder, then the isolated FETs. For a stage given `--corridor`, `device-carrier/decoder-first.tcl` runs the committed `trial-route.tcl` behind a `global_route` that first gives up that share of the routing capacity of a keepout on Metal1 to Metal5 (`set_global_routing_region_adjustment`). The keepout is the corridor with the two specimens that bound it, x = 490.0 to 3,376.8 µm, so that the global router has no cell to spare at the corridor's edges. `decoder_first.py cut` writes the router input a rebuild in `selection_power.py` carries if it cuts the dummy of `spec_452` back 2 µm: the Metal2 keepout from y = 3,665.8 to 3,707.8 µm and the Metal3 keepout from 3,664.8 to 3,707.8 µm, each spanning the specimen's width, end at 3,705.8 µm, and nothing else changes.

Measured on 2026-12-05 with OpenROAD `26Q3-1510-g6cb3f2b704` from `openroad/orfs@sha256:bb7f3169…` on two threads, from the committed placement DEF with the exits (`b6f0af7a…`, 6,254 blockages) and the exit views (`aeaafd3b…`). The four stages before are the exit-layer record's own: 257, 66, 103 and 16 nets with no finding in 3, 3, 5 and 1 iterations, on the same router inputs. [Record](device-carrier/decoder-first-trial.json)

| Decoder | Isolated FETs | Keepout | Nets open | Router findings | Iterations | Routed nets with wire in the corridor |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| none | before it | none (exit-layer record) | 1 | 1 | 46 | — |
| none | before it | corridor | 0 | 0 | 16 | 8 |
| none | before it | corridor and both specimens | 0 | 0 | 18 | 0 |
| as placed | none | none | 3 | 9 | 60 | 49 |
| `spec_452` cut | none | none | 0 | 0 | 25 | 51 |
| as placed | after it | corridor | 5 | 12 | 48 | 4 |
| `spec_452` cut | after it | none | 29 | 273 | 48 | 4 |
| `spec_452` cut | after it | corridor | 9 | 19 | 48 | 5 |
| `spec_452` cut | after it | corridor, cap 96 | 7 | 15 | 64 | 5 |
| `spec_452` cut | after it | corridor and both specimens | 9 | 32 | 59 | 0 |

The decoder does not close on the committed placement in either order: routed first it leaves `bank_enable_b[9]`, `member_enable[8]` and `member_enable_b[9]` open with nine findings at 60 iterations, where the committed order leaves two open. With the two keepouts of `spec_452` cut it closes, 90 of 90 with no finding in 25 iterations, as the operator found. A share below 1 raised the keepout's resources on this build (0.9 gave Metal1 12,850,266 against 2,438,957), so every run uses 1. Over the corridor alone the keepout leaves its edge to the global router, and 4 to 8 isolated-FET nets still run its western channel at x = 1,767 to 1,790 µm; with both specimens in the keepout none does, all 64 go west of `spec_454`, and the stage closes before the decoder in 18 iterations on the router input `d55d0166…` where the committed order left `F1_401` open with a Metal3 short. After either decoder the isolated FETs did not close on this chain: with the keepout over both specimens they end at 59 iterations with 9 open and 32 findings, with the corridor alone at 48 with 9 open and 19 findings, and with a cap of 96 the router stopped at 64 with 7 open and 15 findings. The operator's route ran on four threads and reports a revised placement; neither is tried here.

`mim_452_cut` is the change the placement revision owes the decoder: a rebuilt chain carries it when the two keepouts of `spec_452` in its placement DEF are the ones `cut` writes, which `test_decoder_first.py` holds this record to. The committed driver, router script, placement, trial and streams are unchanged.

```sh
d=flow/shuttle-stream
export CRYO_EARLIER_SELECTION=1
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
python "$d/decoder_first.py" stage /tmp/trial/after-package.def isolated-fets \
    /tmp/trial/before-decoder/isolated-fets-closed /tmp/trial/before.def /tmp/carrier-lefs "$tech" --threads 2 --iterations 48 --corridor 1.0
python "$d/decoder_first.py" cut /tmp/trial/after-package.def /tmp/trial/after-package-cut.def /tmp/carrier-lefs
python "$d/decoder_first.py" stage /tmp/trial/after-package-cut.def decoder /tmp/trial/decoder-mim-452-cut \
    /tmp/trial/after-decoder.def /tmp/carrier-lefs "$tech" --threads 2 --iterations 64
python "$d/decoder_first.py" record /tmp/trial/exits-placement.def /tmp/trial /tmp/carrier-lefs "$tech" \
    "$d/device-carrier/decoder-first-trial.json"
```

`/tmp/carrier-lefs` is the staged LEF folder with `dut_isofet_bank.lef` from `specimen_banks.py --exits`. Under `/tmp/trial`, `record` reads a folder per stage named as this record's keys: the four stages before, `decoder` and `decoder-mim-452-cut`, and the isolated-FET runs of each chain as `isolated-fets-<keepout>` folders under the decoder folder they follow, or under `before-decoder` when they follow none.

### Both orders on two pairs of exit layers

`decoder_first.py` leaves two things unmeasured: the decoder after the isolated FETs, and every pair of exit layers but `EXITS`. The bank's terminals sit on Metal3 pads, and `sealed_pins` passes a view that gives up Metal2 and Metal3 as it passes one that gives up Metal3 and Metal4, because a terminal then lands on the Metal2 under its pad. `exit_layers.py` measures both pairs without changing the committed drivers, whose records bind them by digest. `place` builds the views with the layers it is given and the placement DEF a rebuild carries with them. From the package stage each pair takes two chains: the isolated FETs with the keepout over the corridor and both specimens, then the decoder with MIM 452 cut; and that decoder first, then the isolated FETs with the same keepout. A stage that leaves nets open is routed once more on the state it ended on, with its routed nets fixed (a run folder ending in `-again`). `stage` and `cut` are the committed order driver's own. `record` reads one folder per pair, named `L1-L2`, checks every router input against the stage before it, and writes the record.

The Metal2 and Metal3 pair drops 3,742 µm² and 7,402.39 µm² of dummy, and the placement carries 6,255 blockages against 6,254: the bank loses three keepouts on Metal2 and four on Metal3 and keeps its four on Metal4. The native GF180D deck on this view declares 765 categories and reports `M2.4` and `M3.4` over the bank's extent, where the committed pair reports `M3.4` and `M4.4`: Metal2 covers 4.04 % of the bank and Metal3 0.21 %, where both rules ask for 30 %, and Metal4 keeps its dummy and 90.04 %. [Metal2 and Metal3](device-carrier/isofet-metal2-metal3-view-drc.lyrdb)

Measured on 2026-12-05 with OpenROAD `26Q3-1510-g6cb3f2b704` from `openroad/orfs@sha256:bb7f3169…`, on two threads unless the row says four, with up to four stages at a time on one shared worker. The four stages before closed with no finding on both placements. [Record](device-carrier/isofet-exits-order.json)

| Exits | Threads | Stage | Nets | Nets open | Router findings | Iterations | Through the corridor |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| Metal3 and Metal4 | 2 | Isolated FETs, keepout | 64 | 0 | 0 | 18 | 0 |
| Metal3 and Metal4 | 2 | Decoder with the cut, after them | 90 | 2 | 2 | 62 | 48 |
| Metal3 and Metal4 | 2 | Those nets again, the other 88 fixed | 2 | 1 | 4 | 60 | 1 |
| Metal2 and Metal3 | 2 | Isolated FETs, keepout | 64 | 0 | 0 | 10 | 0 |
| Metal2 and Metal3 | 2 | Decoder with the cut, after them | 90 | 1 | 1 | 60 | 50 |
| Metal2 and Metal3 | 2 | That net again, the other 89 fixed | 1 | 0 | 0 | 6 | 1 |
| Metal2 and Metal3 | 2 | Decoder with the cut, first | 90 | 0 | 0 | 32 | 49 |
| Metal2 and Metal3 | 2 | Isolated FETs, keepout, after it | 64 | 1 | 1 | 62 | 0 |
| Metal2 and Metal3 | 2 | That net again, the other 63 fixed | 1 | 1 | 1 | 60 | 0 |
| Metal2 and Metal3 | 4 | Isolated FETs, keepout | 64 | 0 | 0 | 10 | 0 |
| Metal2 and Metal3 | 4 | Decoder with the cut, after them | 90 | 1 | 1 | 60 | 50 |
| Metal2 and Metal3 | 4 | Decoder with the cut, first | 90 | 0 | 0 | 32 | 49 |
| Metal2 and Metal3 | 4 | Isolated FETs, keepout, after it | 64 | 1 | 1 | 62 | 0 |

On either pair each stage closes alone, and in either order the stage that comes second does not. After the isolated FETs the decoder with the cut ends at the cap with `bank_enable[22]` and `member_enable[7]` open on the committed pair and with `bank_enable_b[15]` open on Metal2 and Metal3. The first and the third of these short `F2_454`, the fixed 0.5 µm Metal3 stripe along the west side of `spec_454`, and the second meets obstructions on Metal4 above selector bank 00. On the committed pair a second pass routes `bank_enable[22]` and leaves `member_enable[7]` open with four findings after 60 more iterations. After the cut decoder the isolated FETs of Metal2 and Metal3 end at the cap with `F1_414` open against Metal5 obstructions at x = 488 µm, just west of the same specimen; routed once more with the other 595 nets fixed, that net shorts `F2_454`. Four threads gave the same routes as two at every stage of Metal2 and Metal3 run both ways: the same router input, iterations, overflow and result.

The committed order closes on Metal2 and Metal3 in one more pass. Routed again on the state the decoder ended on, with its 89 routed nets fixed and blocked, `bank_enable_b[15]` closes in 6 iterations with no finding and no overflow. The state after it holds 596 fixed nets, the 442 before, the 64 isolated FETs and the 90 decoder nets, and the router's report on the whole design is empty. The isolated FETs take 10 iterations there where they take 18 on the committed pair, although their global router reports 914 overflowed cells where it reports none on the committed pair and the detailed router reports nothing on either.

A rebuild on Metal2 and Metal3 therefore has a form to carry: the bank's exits on those layers, the keepout as a setting of the isolated-FET routing stage, the `spec_452` cut in `selection_power.py`, and a second pass in the decoder stage for the nets its first route leaves open. The pair costs the bank 33.80 points of Metal2 density, from 37.84 % to 4.04 %, where the committed pair costs it 90.04 points of Metal4. `EXITS` is unchanged here, and no route is installed and no native deck is run on a chain. The committed pair was routed in the first order alone here; its other order is the [record above](device-carrier/decoder-first-trial.json).

```sh
(
set -e  # the subshell ends at the first step that fails
d=flow/shuttle-stream
export CRYO_EARLIER_SELECTION=1
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
work=/tmp/trial
for pair in "42 46" "36 42 decoder-first"; do
    set -- $pair
    name="$1-$2"
    mkdir -p "$work/$name"
    python "$d/exit_layers.py" place --layers $1 $2 --output "$work/$name/exits-placement.def" \
        --views "$work/$name/views.gds" --lef "$work/$name/exit-lef"
    python "$d/selection-carrier/stage_lefs.py" "$PDK_ROOT/gf180mcuD" /tmp/kelvin.lef "$work/$name/lefs"
    cp "$work/$name"/exit-lef/dut_*.lef "$work/$name/lefs/"
    state="$work/$name/exits-placement.def"
    for stage in pad-controls oscillators-and-kelvin passives package; do
        python "$d/exit_layers.py" stage "$state" "$stage" "$work/$name/$stage" "$work/$name/after-$stage.def" \
            "$work/$name/lefs" "$tech" --threads 2 --iterations 64
        state="$work/$name/after-$stage.def"
    done
    c="$work/$name/isolated-fets-first"
    python "$d/exit_layers.py" stage "$state" isolated-fets "$c/isolated-fets-closed" "$c/after-isolated-fets.def" \
        "$work/$name/lefs" "$tech" --threads 2 --iterations 64 --corridor 1.0
    python "$d/exit_layers.py" cut "$c/after-isolated-fets.def" "$c/after-isolated-fets-cut.def" "$work/$name/lefs"
    python "$d/exit_layers.py" stage "$c/after-isolated-fets-cut.def" decoder "$c/decoder-mim-452-cut" \
        "$c/after-decoder.def" "$work/$name/lefs" "$tech" --threads 2 --iterations 64
    python "$d/exit_layers.py" stage "$c/after-decoder.def" decoder "$c/decoder-mim-452-cut-again" \
        "$c/after-decoder-again.def" "$work/$name/lefs" "$tech" --threads 2 --iterations 64
    if [ "$3" = decoder-first ]; then
        c="$work/$name/decoder-first"
        python "$d/exit_layers.py" cut "$state" "$c/after-package-cut.def" "$work/$name/lefs"
        python "$d/exit_layers.py" stage "$c/after-package-cut.def" decoder "$c/decoder-mim-452-cut" \
            "$c/after-decoder.def" "$work/$name/lefs" "$tech" --threads 2 --iterations 64
        python "$d/exit_layers.py" stage "$c/after-decoder.def" isolated-fets "$c/isolated-fets-closed" \
            "$c/after-isolated-fets.def" "$work/$name/lefs" "$tech" --threads 2 --iterations 64 --corridor 1.0
        python "$d/exit_layers.py" stage "$c/after-isolated-fets.def" isolated-fets "$c/isolated-fets-closed-again" \
            "$c/after-isolated-fets-again.def" "$work/$name/lefs" "$tech" --threads 2 --iterations 64 --corridor 1.0
    fi
done
python "$d/exit_layers.py" record /tmp/trial "$tech" "$d/device-carrier/isofet-exits-order.json"
)
```

The four-thread rows repeat both chains of Metal2 and Metal3 with `--threads 4`, under `isolated-fets-first-4-threads` and `decoder-first-4-threads` from the same `after-package.def`. `/tmp/kelvin.lef` is the Kelvin capacitor LEF of the section above.

### Footprint packing experiment (superseded)

These packing measurements were made on the receiver die at `d2ca553` (GDS SHA-256 `56d70846…`), where the oscillator bank outline was 201.32 × 403.86 µm and the 45 macros left 50.41% of the bounding rectangle open. The isolated-return bank now placed has a 310.06 × 421.56 µm drawn outline, so `check_packing.py` rejects both coordinate files on the current die with `Incorrect or duplicated placed footprint dut_ro_bank`. The other 44 footprints are unchanged. The search that produced the packings is not in this repository and was not repeated. The record below stays as measured and does not describe the current placement.

A separate geometry-only placement fitted those 45 unrotated footprints into **1,591.98 × 2,556.12 µm, with 2.91% open area**. A MaxRects search supplied the initial arrangement. CP-SAT then moved subsets of the rectangles and compacted the rest. KLayout independently checked dimensions against that full-die GDS and all 990 pairs for at least 4 µm clearance. The packing allows the controller, capacitors and banks to move, and reserves no tracks for signal escape, analog buses or the power grid. [Both arrangements at the same scale](figures/packing-comparison.png) · [45 coordinates](device-carrier/packed-footprints.csv)

A second arrangement retained the 4 µm clearance and the same 2.91% open area while reducing the summed half-perimeter wirelength of 1,363 core-to-core signal nets. Using 3,472 GDS pin positions of that die, the integrated floorplan measured 2.380 m, the first area-only packing 1.655 m, and the placement after swapping blocks 1.559 m, 34.5% below the integrated floorplan. The estimate omits nets to the package, the power network, fixed analog routes, congestion and routing detours. [Alternative placements](device-carrier/packed-low-wirelength.csv) · [Pin-to-pin estimates](device-carrier/packing-wirelength.json)

### Oscillator measurement mode

The oscillator receiver mode comes from the shared die's select register, bit `SEL1[4]` (`RO_READ`, reset 0 = supply-current measurement; 1 = frequency readout), as the operator ruled on 2026-12-07. `read` is a logic input at the bank, one controller-powered 7-track inverter makes `read_b`, and `RO_EN` stays independent. South `bidir_PAD[2]` stays unconnected with every pad control tied low. Stop the oscillator before changing the mode: from a running ring, write `SEL1` with `RO_EN` = 0 and the old mode bit (the register commits both on one CLK edge, and no simulation bounds the skew between disable and a mode change on a running ring); then write the new mode bit with `RO_EN` = 0, read `SEL1` back, and write `RO_EN` = 1. An already stopped ring skips the first write. The interface record, [Decision 0005](../../spec/0005-oscillator-receiver-mode.md), is proposed in [#257](https://github.com/2AMLogic/gf180-cryo-char/issues/257) and awaits the EE and market reviews and operator ratification. The pad-based assignment of closed [#259](https://github.com/2AMLogic/gf180-cryo-char/pull/259) is withdrawn.

**Superseded for the receiver interface.** The receiver stage on record was built before the ruling and still connects `pad802` to `read`. A rebuild would make `read` a block input and tie pad802 off; because every later stage in this README names its parent GDS, each of them would then re-run its routing, probes, DRC and extraction on the Spot pool. That rebuild is open. The stage reuses the powered tap row beside pad802 for one 7-track inverter. It fixes the two receiver paths and all seven pad-control ties in the full DEF. The router input is the committed placement DEF with its 6,262 blockages and only these nine nets left open. OpenROAD detailed routing finished them with zero violations on Metal1, Via1 and Metal2, and a second run gave the same routes. The route differs from the one fixed before the isolated-return bank was placed in the last 0.6 µm of the complement's approach to the bank's `read_b` contact. [Router input and result](device-carrier/receiver-route.json) The manufacturer cell models, wired from the emitted full-die SPICE reference, pass an initially released input, drive high, release from high and drive low. The saved-mask probe reaches the bond and pad, both bank gates, all seven tie outputs and both supply rails at each of the eight standard cells. The probe checks all nine receiver nets against every package-bond conductor, including the spare digital pads. On the reconstructed carrier, an 80 nm Metal2 path and Via1 between spare `bidir_PAD[3]` and `ro_read` made it report that short. A 0.8 µm break in the complement's Metal2 trunk at (1,809.92 µm, 1,350.4 µm) makes the probe stop with `Open or misconnected receiver signal ro_read_b`. `open_receiver_trunk.py /tmp/receiver.gds /tmp/receiver-open.gds` writes that copy. [Route geometry and hashes](device-carrier/receiver-routing.json) · [Saved-mask connectivity](device-carrier/receiver-interfaces.json)

The candidate has 1,490 placed instances, of which 45 are core macros. Nine of its 1,638 regular nets pass the conductor check at this stage. The other 1,629 require full-carrier routing. Full-die fill, DRC, LVS and wafer.space precheck remain open. The receiver GDS, DEF, SPICE reference and wire parasitics were regenerated on the placement with the isolated-return bank. The reference, SHA-256 `f46b02b8…`, now carries the bank's 22nd pin `vsub` on VSS and `vprog` on VDD. The earlier records at `d2ca553` described GDS `56d70846…` and reference `ec0fec76…`. They are superseded because that die placed the previous oscillator bank and its DEF lacked the parent's keepouts. The records after them described GDS `3526de64…` and DEF `2648dfe1…` on the placement with 9,082 blockages. They are superseded because the selection banks gave up their Metal2 and Metal3 fill. The nine routes came out byte for byte the same on the new input, so the route archive, the SPICE reference and the wire parasitics are unchanged and only the stream, DEF and probe digests moved, to GDS `f8426f36…` and DEF `f63885ef…`.

`check_receiver_mode.py` reads the emitted reference, checks all 22 bank pin assignments including the independent enable and clock for each address, requires `read` to be a port of `chip_top` with `read_b` made by a controller-supply inverter, and refuses a reference in which any pad drives the receiver, any pad802 control is tied high, or any of the seven tie-low cells is off the VDD and VSS rails; it then simulates the inverter from the foundry logic models. The active bench drives `read` with an ideal logic source at the bank terminal and makes `read_b` with one controller-supply `inv_1`. It simulates the oscillator bank extracted from its recorded isolated-return mask, with distributed RC on both receiver controls and extracted device, wiring and coupling parasitics elsewhere. It has no pad model and no pad-route parasitics. The nominal report covers current mode, frequency mode, the grounded pass-drain control and the stopped bank on this same bank. [Nominal receiver measurements](device-carrier/receiver-measurements.json) · [Receiver interconnect SPEF of the superseded pad route](device-carrier/receiver.spef) · [Separate oscillator corner and mismatch measurements](../../design/ro-isolation/README.md)

```sh
export PYTHONPATH="$PWD"
export CRYO_EARLIER_SELECTION=1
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
```

The last command refuses this stream: its reference has `pad802` driving `read`, which is the superseded route described above. The benches no longer need the reference or the wire parasitics:

```sh
python "$d/measure_receiver_mode.py" /tmp/receiver-nominal.json \
    --pdk "$pdk" --ngspice /path/to/ngspice-47
```

The route ran in the OpenROAD container with the image ID above, and `--image` records it. The active measurements use KLayout Tools `0.9.2`, ngspice 47 on Linux, and GF180D models from open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`. Each active report records the SHA-256 of the bank mask, its unmodified extracted SPICE and the MOS model and 7-track library files. The superseded pad-based reports were recorded with KLayout Tools `0.9.2.dev111+g978f7464fae1` and name the carrier reference and receiver SPEF digests. Compare analog results numerically across hosts.


To regenerate the wire parasitics of the superseded pad-based route, import the assembled receiver DEF and its LEFs into OpenROAD, run the following commands with the published GF180D nominal rules. The current benches take no SPEF. The recorded extractor image ID is `sha256:80baaa1948a240f8d394f03d80ff1762e86dd3810205dac2b9ce41896df94774`. OpenRCX reported 42 resistance segments, 42 capacitance nodes and 29 coupling capacitances. The SPEF header includes the extraction time.

```tcl
extract_parasitics -ext_model_file $::env(PDK_ROOT)/gf180mcuD/libs.tech/librelane/rules.openrcx.gf180mcuD.nom
write_spef /tmp/receiver.spef
```

**Superseded.** At 3.3 V, the pad, ties, inverter and extracted receiver wires of the pad-based route were simulated against a 100 pF fixture with a 10 Ω driver and 100 nA of leakage into the released pin. With the GF180 typical, slow and fast MOS models at −40, 25 and 125 °C and nominal passives, all nine cases selected current measurement through 0.9599 V input and frequency readout from 1.2000 V. The DC sweep used 10 mV steps and required both internal controls to reach 10% or 90% of the logic supply. After the driver released from high, the slowest return to valid current mode was 16.711 µs. These simulations describe this load and model range. Physical fixture impedance, colder operation and package behavior still need qualification. The benches that produced them were removed with the pad model; the records stay as evidence of the retired input. [Nine fixture simulations](device-carrier/fixture-release-superseded.json)

### Oscillator bank current and frequency

The eight-ring bench drives address 482 from the 3.3 V controller rail and holds the seven other enables low. The selected 7T branch drives its extracted divider clock tree. Each idle output sees its own capacitance from the controller SPEF, in femtofarads. With `read` at 3.3 V at 25 °C and VRO at 1.8 V, the selected ring ran at 13.1968 MHz. The bench toggle flip-flop (the placed clock tree's twelve loads, with one D input on `d`, eleven on zero and the inverted output fed back to D, all resets on the bench reset) toggled once in each of four complete windows. The actual divider's `armed[1]` release and counter are not simulated. With `read` at 0 V, the reset default, the ring kept oscillating at 13.1967 MHz and the bench flip-flop made zero transitions over four windows while the receiver output stayed at or below 0.218 mV. [Nominal mode and bench flip-flop measurements](device-carrier/receiver-measurements.json)

With `read` at 0 V, the whole bank drew 23.3992 µA. Tying the selected pass transistor's oscillator-side drain to local VSS gave 23.3836 µA in the grounded pass-drain control, a difference of 15.6 nA. Both runs retain the same ring wiring, parasitics, eight level shifters powered from the same rails and idle clock loads. The all-enables-low bank drew 0.00223 µA. These VRO currents assume ideal grounding of the local return and the substrate guard. The record names the bank it used, the isolated-return mask `87600d0f…`. On the die, that bank's local return is the pair-2 conductor `ring_vss` of the package-power stream `8aa79a57…`: one conductor from the bank's `vss` contact to the eight `F2` sockets of selector banks 30 and 62, separate from `ring_vro` and from package VSS. The switched F2/S2 return through the extracted selectors is measured on that bank and that conductor in the oscillator Kelvin checks below, nominally and without package parasitics, with the selector gates switched as the decoder stage routes them: with the address selected before the fixture bias, both force leads of all eight addresses follow ±1 µA within 0.106 nA; with a simultaneous ramp, three bank-62 replicas settle near 0.815 V and draw 61.36 µA on the fixture return, and the simulator gives up on the fourth. The enable nets that select all eight addresses reach the control pins of those two masters in the decoder stage's routed netlist, whose stream the bench reads. [Bank current comparison](device-carrier/bank-receiver-measurements.json) · [Switched-return record](isolated-ring/kelvin-injection.json) · [Routed enable nets](isolated-ring/routed-controls.json)

```sh
python flow/shuttle-stream/measure_bank_receiver.py /tmp/bank.json \
    --measurements-report /tmp/bank-current.json --nominal-report /tmp/receiver-nominal.json \
    --pdk "$PDK_ROOT/gf180mcuD" --ngspice /path/to/ngspice-47 --klt /path/to/klt
# Exact on the recording host only. See the host note above.
cmp /tmp/bank.json flow/shuttle-stream/device-carrier/bank-current-spectrum.json
cmp /tmp/bank-current.json flow/shuttle-stream/device-carrier/bank-receiver-measurements.json
```


Clamping the selected NAND feedback input to 0.9 V stalls the ring while the bank draws 0.7786 µA. Both stopped and stalled controls had zero bench flip-flop transitions between 250 and 500 ns. With `read` at 0 V and the ring running, the second harmonic at 26.39 MHz measured 0.4495–0.4503 µA peak over three consecutive cycles. The largest second-harmonic amplitude in either quiet control was 0.012 nA. These amplitudes are at the simulated VRO source. Calibrate the fixture's frequency response and noise floor with stopped and running controls before using a spectral line as evidence of oscillation. Report the whole-bank DC current with restart inconclusive when the package measurement provides only mean current and a quiet divided output. [Current spectra and fault control](device-carrier/bank-current-spectrum.json)

**Superseded.** The bank-loaded release bench timed the retired pad input: with the pad, ties, inverter, routed receiver SPEF and a 100 pF fixture, the slowest of nine process and temperature combinations reached valid current mode at all sixteen gates 16.711 µs after release. [Gate-level release times of the pad input](device-carrier/bank-fixture-release-superseded.json)

The mode-change bench replaces it. It drives `read` with two 0.2 ns logic edges at the bank terminal, 20 ns apart, and makes `read_b` with one controller-supply inverter. It adds the 2,400 transistors extracted from the recorded mask of the placed isolated-return bank, SHA-256 `87600d0f…`, with distributed RC wiring on both receiver controls. The local return and the substrate guard `vsub` are both at ground and all enables are low. The last of the sixteen pass and clamp gates to hold frequency mode did so 1.0875 ns after the rising edge, and the last to hold current mode 1.5325 ns after the falling edge, at the typical corner and 25 °C, sampled at 5 ps. At SS and 125 °C the two bounds are 1.7075 and 2.4875 ns. The route from the select register to the bank terminal is not in the simulation, and package, fixture and cryogenic timing still need qualification. [Gate-level mode-change times](device-carrier/bank-mode-settle.json)

```sh
python flow/shuttle-stream/measure_mode_settle.py /tmp/mode-settle.json \
    --pdk "$PDK_ROOT/gf180mcuD" --ngspice /path/to/ngspice-47 --klt /path/to/klt
# Exact on the recording host only. See the host note above.
cmp /tmp/mode-settle.json flow/shuttle-stream/device-carrier/bank-mode-settle.json
```

## Static pad-control routing

The receiver stage fixes nine of the die's 1,638 regular signal nets. The next build routes the other 250 static pad controls with all 1,490 instances, all special nets and all 6,262 routing blockages present. Its parent is the committed receiver stage, GDS SHA-256 `f8426f36…` and DEF `f63885ef…`, and every command of `fixture_routes.py` refuses another parent. OpenROAD finished with zero detailed-router violations on Metal1 to Metal3, and a second run gave the same routed DEF. Reinstalling those paths on the complete DEF gives 259 connected regular nets and leaves 1,379 for subsequent routing. The build compares the top-level metal it added with every blockage of the DEF and found none of it inside one. KLayout reads back the saved masks and traces the 184 bank bus contacts, 87 bank supply contacts, 1,287 specimen terminals, twelve bias contacts, eight capacitor plates, the oscillator return and both RO_READ paths. Each of the 259 fixed nets is one conductor that reaches no terminal of any other declared net. [Router input and result](pad-control-routing/route.json) · [Route geometry and hashes](pad-control-routing/routing.json) · [Mask connectivity](pad-control-routing/interfaces.json)

The earlier record of this stage described GDS `af8df737…` on parent GDS `56d70846…` and DEF `60fb2d7e…`. It is superseded because that parent placed the previous oscillator bank and its DEF carried 5,569 blockages instead of 9,082. The 250 pad-control routes came out the same on the new input. The archive differs from the earlier one only in the fixed `ro_read_b` route it carries over from the receiver stage. The record after that described GDS `a9889a18…` and DEF `85b3dcf5…` on receiver DEF `2648dfe1…` with 9,082 blockages. It is superseded by GDS `51c97516…` and DEF `47046007…` for the same reason as the receiver stage: the placement dropped the selection banks' Metal2 and Metal3 keepouts. The route archive is byte for byte the one recorded before.

After building the receiver stream above, reproduce the pad-control stage with KLayout Python 0.30.14. The route takes about 20 seconds in the OpenROAD image recorded above and ran on the workstation.

```sh
export PYTHONPATH="$PWD"
export CRYO_EARLIER_SELECTION=1
d=flow/shuttle-stream
p="$d/pad-control-routing"
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
python "$d/fixture_routes.py" prepare /tmp/receiver.def /tmp/pad-router.def
run_dir=$(mktemp -d /tmp/pad-route.XXXXXXXX)
CARRIER_INPUT=/tmp/pad-router.def CARRIER_LEFS=/tmp/carrier-lefs CARRIER_OUTPUT="$run_dir" \
    openroad -no_init -exit "$p/route.tcl"
python "$d/fixture_routes.py" routes /tmp/receiver.def /tmp/pad-router.def "$run_dir" \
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

Use a fresh output directory for each routing attempt. OpenROAD reads a copy of the prepared DEF there. Once the design is fully routed and the DRC report is empty, `route.tcl` records SHA-256 checksums for that input, `routed.def` and `detail.drc` in `run.sha256`. Before archiving the NETS section, `routes` verifies all three checksums and compares the input with the one prepared from the committed receiver. It also checks the component placements, blockage count, original terminals and fixed geometry on the nine receiver nets.

A 0.8 µm break in the Metal2 route of `static_pad1016_A` at (2,538.48 µm, 470.00 µm) makes the probe stop with `Open fixed carrier signal static_pad1016_A`. `open_pad_control.py /tmp/pad-control.gds /tmp/pad-control-open.gds` writes that copy.

## Oscillator and Kelvin signal routing

The next stage routes the oscillator bank's eighteen open signals and the Kelvin connections of the metal and via specimens. Its parent is the committed pad-control stage, GDS SHA-256 `51c97516…` and DEF `47046007…`, with 259 nets fixed, and `fixture_routes.py` refuses another parent for either build below. The eighteen oscillator signals are the eight enables, the eight clock returns, the metered supply `ring_vro` and the local return `ring_vss`. Each of the last two joins one bank contact to its own force terminal at all eight oscillator addresses.

Two streams are recorded on that parent. The oscillator-only stream fixes the eighteen signals and has 277 connected regular nets. [Router input and result](oscillator-routing/route.json) · [Route geometry and hashes](oscillator-routing/routing.json) · [Mask connectivity](oscillator-routing/interfaces.json)

The joint stream is the one the following stages build on, GDS `1b77edc6…` and DEF `129b7e75…`. It routes the same eighteen signals together with all 48 Kelvin connections of the twelve four-terminal specimens, because the oscillator supplies and the Kelvin sites 480 and 481 leave selector bank 30 through the same escapes. It has 325 connected regular nets of 1,638 and leaves 1,313 open. The detailed router ended with zero violations after two passes on the oscillator-only input and four on the joint one, its iterations 0 to 3, and a second run of each gave the same routed DEF. The 250 pad-control routes and the nine receiver routes are unchanged in both. Neither stream draws metal inside any of the DEF's 6,262 blockages. [Router input and result](meander-routing/route.json) · [Route geometry and hashes](meander-routing/routing.json) · [Mask connectivity](meander-routing/interfaces.json)

### Kelvin site 481

The record before this one connected eleven of the twelve specimens and left the four connections of address 481, the Via4 chain between Metal4 and Metal5, open. On that parent the keepouts of selector banks 26 and 30 closed every layer above the site's pins, and the detailed router ended with eight shorts when given only those four nets. [Recorded attempt](meander-routing/site-481.json)

The operator ruled in [issue #267](https://github.com/2AMLogic/gf180-cryo-char/issues/267) that the site is connected by changing the placement. The placement stage above now leaves the two banks' Metal2 and Metal3 keepouts out, and `test_selector_escapes.py` measures the way out from the committed input. On the rebuilt pad-control stage the four nets route with the other 62 in the one run of this stage and need no exception. The attempt record is kept as it was written. A later record names it, the parent it was made on and the parent and route that replace it. [Superseding record](meander-routing/site-481-superseded.json)

### Probe

The probe traces the saved masks of both streams as in the stages before: the package bonds, 184 bank bus contacts, 87 bank supply contacts, 1,287 specimen terminals, twelve bias contacts, eight capacitor plates, the oscillator return with its well-removal control, and both RO_READ paths. Every fixed net is one conductor that reaches no terminal of another declared net. `ring_vro` and `ring_vss` each reach their nine terminals and are two conductors.

The extraction cuts the metal under the Kelvin-resistor markers, so the four connections of a specimen are four conductors up to its body. The probe requires that for all twelve sites and refuses a stream that connects fewer. It then reads the specimen bank's uncut metal and requires twelve conductors that each join the four labelled contacts of one address, with all 48 router pin windows on labelled metal.

`route_faults.py` writes six faulty copies of the joint stream and requires the probe to refuse each. Two of them open and bridge site 481. The selector-contact check refuses the bridges before the probe reaches its Kelvin-site and supply checks, which the unit tests exercise on their own. [Fault controls](meander-routing/fault-controls.json)

| Fault | Probe refusal |
|---|---|
| 0.8 µm cut in the Metal2 trunk of `F1_465` at (543.20 µm, 3,350.00 µm) | `Open fixed carrier signal F1_465` |
| Metal2 bridge from `F1_465` to `S1_465` at y = 3,300.00 µm, ahead of the specimen | `DUT contact sw_bank_29.F1_465 expects sw_bank_29.F1_465 on its component, found sw_bank_29.F1_465, sw_bank_29.S1_465` |
| 0.8 µm cut in the Metal2 trunk of `F1_481` at (1,106.56 µm, 3,350.00 µm) | `Open fixed carrier signal F1_481` |
| Metal2 bridge from `F1_481` to `S1_481` at y = 3,300.00 µm, ahead of the specimen | `DUT contact sw_bank_30.F1_481 expects sw_bank_30.F1_481 on its component, found sw_bank_30.F1_481, sw_bank_30.S1_481` |
| Metal2 bridge from `ring_vro` to `ring_vss` at the oscillator bank's supply contacts, y = 4,659.20 µm | `DUT contact sw_bank_30.F1_482 expects` the eight `F1` contacts of `ring_vro` and finds the eight `F2` contacts of `ring_vss` with them |
| 0.8 µm cut in the pad-control route `static_pad1016_A` | `Open fixed carrier signal static_pad1016_A` |

### Superseded records

The first oscillator-only record described GDS `76cdf42f…` on the pad-control GDS `af8df737…`. The first joint record described GDS `81917517…` with 325 connected nets on the receiver GDS `56d70846…` and routed the 250 pad controls again alongside the oscillator and Kelvin signals. Both were superseded because their parents placed the previous oscillator bank and carried 5,569 blockages instead of 9,082.

The records after those described the oscillator-only GDS `b79c60b6…` and the joint GDS `5d869dd1…`, with 62 new nets and 321 connected, on the pad-control GDS `a9889a18…` and DEF `85b3dcf5…` with 9,082 blockages. They are superseded because the placement changed to open site 481 and every stage after it was rebuilt. The joint stream now routes 66 nets. The supply-bridge control moved with the routes: `ring_vro` and `ring_vss` no longer run side by side at y = 3,000 µm, so the bridge now joins them at the oscillator bank's two supply contacts. `route_attempt.py`, which wrote the site-481 attempt, is removed with the exception it served. It remains in the history of this repository at commit `ad69022`.

### Reproduction

Build the pad-control stream above first. The routes take about 30 seconds each in the OpenROAD image recorded above and ran on the workstation. Each probe takes about 20 minutes. `oscillator-routing/route.tcl` passes `-allow_congestion` to the global router, as it did on the earlier placement where the keepouts left a global cell at the selector pins no capacity. The global router printed no overflow warning on this parent. The detailed router decides, and `routes` refuses any finding. As in the pad-control stage, each route needs a fresh output directory, and `routes` checks the `run.sha256` that the script writes once the route is complete and clean.

```sh
export PYTHONPATH="$PWD"
export CRYO_EARLIER_SELECTION=1
d=flow/shuttle-stream
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
image=sha256:80baaa1948a240f8d394f03d80ff1762e86dd3810205dac2b9ce41896df94774
for stage in oscillators oscillators-and-kelvin; do
    case "$stage" in
        oscillators) p="$d/oscillator-routing" ;;
        oscillators-and-kelvin) p="$d/meander-routing" ;;
    esac
    python "$d/fixture_routes.py" prepare /tmp/pad-control.def "/tmp/$stage-router.def" --stage "$stage"
    run_dir=$(mktemp -d "/tmp/$stage-route.XXXXXXXX")
    CARRIER_INPUT="/tmp/$stage-router.def" CARRIER_LEFS=/tmp/carrier-lefs CARRIER_OUTPUT="$run_dir" \
        openroad -no_init -exit "$d/oscillator-routing/route.tcl"
    python "$d/fixture_routes.py" routes /tmp/pad-control.def "/tmp/$stage-router.def" "$run_dir" \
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

The fault controls run six probes side by side on the joint stream.

```sh
python "$d/route_faults.py" record /tmp/oscillators-and-kelvin.gds /tmp/fault-controls.json \
    --probe /tmp/oscillators-and-kelvin.def /tmp/carrier-lefs
cmp /tmp/fault-controls.json "$d/meander-routing/fault-controls.json"
```

## Passive-bank signal routing

The stage after the joint stream routes the 103 open signals of the MOSCAP, precision-resistor and area-diode banks: 33, 64 and 6 nets. Its parent is the committed joint stream above, GDS SHA-256 `1b77edc6…` and DEF `129b7e75…`, with 325 nets fixed, and every command of `fixture_routes.py` refuses another parent. The stream has 428 connected regular nets of 1,638 and leaves 1,210 open. Its GDS is `28d294b6…` and its DEF `75826d0f…`. [Router input and result](passive-routing/route.json) · [Route geometry and hashes](passive-routing/routing.json) · [Mask connectivity](passive-routing/interfaces.json)

On the first route of this stage the router kept the FIXED records of its parent and still drew new wires across their metal. The router input of this stage therefore carries a blockage on every rectangle of metal and every via cut of the 325 fixed routes: 7,449 blockages after the DEF's own 6,262, 13,711 in all. `prepare` and `routes` take the carrier LEFs and the KLayout technology with `--protect-fixed` to draw them. Both commands stop before writing anything when the option is missing, and `routes` rebuilds the protected input from the parent and refuses a router input that differs from it. The earlier stages are recorded without these blockages and refuse the option. The installed DEF keeps the parent's 6,262 blockages.

The detailed router ended with zero violations after eight passes, its iterations 0 to 7: 4,944, 102, 54, 47, 47, 1, 1 and 0 violations. A second run gave the same routed DEF and archive. No route is edited after the router. The 325 routes of the stages before are unchanged, and the stream draws no metal inside any of the 6,262 blockages. The stage uses `oscillator-routing/route.tcl` as it is, so the global-router options are the committed ones and no environment variable changes them.

The probe traces the saved mask as in the stages before. Its record differs from the joint stream's only in the GDS digest and the count of connected nets, 428 instead of 325. All twelve Kelvin sites keep four separate conductors and `ring_vro` and `ring_vss` stay two conductors.

`route_faults.py record-passives` writes nine faulty copies of this stream and requires the probe to refuse each: three on the new routes and the six of the joint stage, whose refusals are word for word those recorded there. [Fault controls](passive-routing/fault-controls.json)

| Fault on a passive route | Probe refusal |
|---|---|
| 0.8 µm cut in the Metal2 trunk of `F1_425` at (2,087.12 µm, 4,650.40 µm) | `Open fixed carrier signal F1_425` |
| Metal2 bridge from `S1_459` to the Kelvin wire `F1_465` fixed by the stage before, at y = 3,550.00 µm | `DUT contact sw_bank_28.S1_459 expects sw_bank_28.S1_459 on its component, found sw_bank_28.S1_459, sw_bank_29.F1_465` |
| Metal2 bridge from `S2_462` to `S1_463`, both routed in this stage, at y = 3,600.00 µm | `DUT contact sw_bank_28.S2_462 expects sw_bank_28.S2_462 on its component, found sw_bank_28.S1_463, sw_bank_28.S2_462` |

The stage scripts refuse the oscillator-only stream as parent DEF or GDS (`Stale parent DEF: not the committed parent stage`, `Stale parent GDS: not the committed parent stage`), a router input prepared without the fixed-route blockages (`The router input is not the one prepared from the parent`), a run directory without `run.sha256` or with an edited `routed.def`, a non-empty `detail.drc` (`The detailed router left design-rule findings`) and the joint archive offered as this stage's (`Router output differs from the selected fixture nets`).

The detailed router's zero findings are its own check of the routes. This stage ran no foundry deck on the stream. The stage after it ran the native metal and via decks on it and records two M4.2a markers on the supply mesh, described below. Die-level DRC and LVS remain open.

### Superseded records

The first record of this stage described GDS `353bcb3c…` and DEF `e7d0894c…` with route archive `1d4598ae…` on the joint GDS `81917517…` and DEF `cc8c4e16…`. It is superseded because the placement changed to open Kelvin site 481 and every stage after it was rebuilt. On that parent the router left one Metal2 spacing finding between `F2_422` and `F3_422`, and `pin_access.py` moved one via and one Metal2 segment 0.24 µm to clear it. The route on the rebuilt parent has no finding, so that script is removed with the repair it made. It remains in the history of this repository at commit `d6b278c`. The two native-deck reports of the repaired pin window, `pin-before.lyrdb` and `pin-after.lyrdb`, are kept as written and describe masks that are no longer built. [Superseding record](passive-routing/pin-access-superseded.json)

### Reproduction

Build the joint stream above first. The route takes about seven minutes in the OpenROAD image recorded above and ran on the workstation with four threads. The probe takes about 20 minutes.

```sh
export PYTHONPATH="$PWD"
export CRYO_EARLIER_SELECTION=1
d=flow/shuttle-stream
p="$d/passive-routing"
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
image=sha256:80baaa1948a240f8d394f03d80ff1762e86dd3810205dac2b9ce41896df94774
joint=/tmp/oscillators-and-kelvin
python "$d/fixture_routes.py" prepare "$joint.def" /tmp/passives-router.def --stage passives \
    --protect-fixed /tmp/carrier-lefs "$tech"
run_dir=$(mktemp -d /tmp/passives-route.XXXXXXXX)
CARRIER_INPUT=/tmp/passives-router.def CARRIER_LEFS=/tmp/carrier-lefs CARRIER_OUTPUT="$run_dir" \
    openroad -no_init -exit "$d/oscillator-routing/route.tcl"
python "$d/fixture_routes.py" routes "$joint.def" /tmp/passives-router.def "$run_dir" \
    /tmp/passives-routes.def.gz /tmp/passives-route.json --image "$image" --stage passives \
    --protect-fixed /tmp/carrier-lefs "$tech"
cmp /tmp/passives-routes.def.gz "$p/routes.def.gz"
cmp /tmp/passives-route.json "$p/route.json"
python "$d/fixture_routes.py" apply "$joint.def" "$joint.gds" /tmp/carrier-lefs \
    "$tech" "$p/routes.def.gz" /tmp/passives.def /tmp/passives.gds /tmp/passives.json --stage passives
cmp /tmp/passives.json "$p/routing.json"
python "$d/probe_carrier.py" /tmp/passives.gds /tmp/passives.def /tmp/carrier-lefs \
    /tmp/passives-interfaces.json --placement-preview
cmp /tmp/passives-interfaces.json "$p/interfaces.json"
python "$d/route_faults.py" record-passives /tmp/passives.gds /tmp/passives-fault-controls.json \
    --probe /tmp/passives.def /tmp/carrier-lefs
cmp /tmp/passives-fault-controls.json "$p/fault-controls.json"
```

## Package power on the 428-signal carrier

The stage after the passive banks closes the native metal and via checks on the supply network. Its parent is the committed passive-bank stream above, GDS SHA-256 `28d294b6…` and DEF `75826d0f…`, and `repair_carrier_power.py` refuses another. Its GDS is `8aa79a57…` and its DEF `a1f9c242…`. [Measurements](device-carrier/package-power.json) · [Fault controls](device-carrier/package-power-fault-controls.json)

The whole-die native GF180D Metal1–Metal5 and Via1–Via4 decks, 52 rules in deep mode, report two markers on the parent, both M4.2a. Each lies between the Metal4 pads of two 4 × 4 Via4 arrays on VSS, 0.24 µm apart where the rule asks for 0.28 µm, at x = 1,359.72 to 1,362.24 µm and y = 3,313.11 and 3,388.11 µm. The stage draws one 2.52 × 0.26 µm Metal4 rectangle on VSS across each gap, 1,209,600 nm² of new Metal4 in all, and changes no other layer. The same decks report no marker on the result. With only the first pair joined they report the one marker at y = 3,388.11 µm.

The 108 pad straps need no repair on this parent. The placement fits them when it prepares the carrier (`carrier_straps.py`): each Metal2 strap runs to the far edge of its 2 × 2 Via2 pad, and the two north and south fingers that face a Metal4 mesh stripe, `pad2/2` and `pad3/2`, land on two-cut Via3 and Via4 stacks 5 nm off the centre line of their straps. The stage reads the 108 straps as drawn, refuses one that stops short of its landing or whose Via2 pad leaves the strap, and writes the finger plan for the checkers. All 18 supply pads have six fingers and the plan has 904 cuts.

`check_fingers.py` checks every finger on the DEF: the pad contact, the Metal2 strap from pad to landing, that the strap covers the whole Metal2 pad of the Via2 array, the number of cuts, and overlap between the last via enclosure and a drawn ring wire of the assigned rail. `check_open.py` removes the strap of `pad1067/0` and requires a fresh report naming that finger alone. The carrier probe traces the saved mask as in the stages before. Its record differs from the passive stream's only in the GDS digest: 428 connected regular nets of 1,638, nine analog buses, twelve Kelvin sites with four separate conductors, and `ring_vro` and `ring_vss` as two conductors. `route_faults.py record-passives` writes the nine faulty copies of the passive stage on this stream, and the probe refuses each with the refusal recorded there, word for word.

| Control on a copy | Observed |
|---|---|
| Parent stream, no bridge | `M4.2a` 2 violations |
| Only the pair at y = 3,313.11 µm joined | `M4.2a` 1 violation, at y = 3,388.11 µm |
| 6 µm gap in the Metal4 VSS ring at the landing of `pad1067/0` | `fingers 108 cut contacts 904 failed ['pad1067/0']` |
| 6 µm gap in the Metal5 VSS ring at the landing of `pad2/0` | `fingers 108 cut contacts 904 failed ['pad2/0']` |
| Strap of `pad1067/0` ended at its via centre, 0.45 µm short | `fingers 108 cut contacts 904 failed ['pad1067/0']`, and as a parent: `Pad strap from (7113000, 1472220) does not cover its landing at (7070240, 1472220)` |
| Strap of `pad1067/0` removed | `Opening pad1067/0 removed exactly one of the 108 continuous pad straps.` |
| The stage's own DEF or GDS offered as parent | `Stale parent DEF: not the committed parent stage`, `Stale parent GDS: not the committed parent stage` |

The decks cover the five thin metals and four vias only. This stage ran no MetalTop, front-end, density or antenna deck, nor the full 763-rule deck or LVS, on this stream. The stage after it ran the antenna deck on it and records 13 markers on one net, described [below](#antenna-repair-on-the-428-signal-carrier). Die-level signoff remains open in [issue #91](https://github.com/2AMLogic/gf180-cryo-char/issues/91). The native reports name the local deck path, so the record keeps their counts and marker coordinates and not the report files.

### Superseded records

The first record of this stage described GDS `bc8e4265…` and DEF `52ab1240…` on the first passive stream, GDS `353bcb3c…` and DEF `e7d0894c…`. It is superseded because the placement changed to open Kelvin site 481 and every stage after it was rebuilt. That parent had 232 markers: 216 V2.3b, eight V4.2b and eight M4.2a. Its pad straps stopped at the centres of their landings, and the stage extended all 108 and moved two landings, which removed every marker but the two M4.2a between the Via4 pairs. The rebuilt parent takes its straps from the placement, already fitted, so 230 of those markers are gone before this stage and the strap repair is removed from it. `north_south_landing`, which chose the two narrow landings, is removed with it; `layout/pad_straps.py` makes that choice for the placement. Both remain in the history of this repository at commit `f5b3764`. [Superseded record](device-carrier/package-power-superseded.json)

### Reproduction

Build the passive-bank stream above first. The stage takes about 15 seconds, each native run about three minutes on three threads, and the probe about 20 minutes. The native runs used KLayout 0.30.12 and the decks of the gf180mcuD PDK at `f6eeac7d…`.

```sh
export PYTHONPATH="$PWD"
export CRYO_EARLIER_SELECTION=1
d=flow/shuttle-stream
p=flow/padframe-power
out=/tmp/cryo-populated-power
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
python "$d/repair_carrier_power.py" /tmp/passives.def /tmp/passives.gds /tmp/carrier-lefs "$tech" "$out"
python "$p/check_fingers.py" "$out/candidate.def" "$out/candidate.gds" "$tech" "$out/fingers.json" \
    --populated-lefs /tmp/carrier-lefs
python "$p/check_open.py" "$out" "$out/candidate.gds" "$tech" \
    --routed "$out/candidate.def" --populated-lefs /tmp/carrier-lefs
python "$d/probe_carrier.py" "$out/candidate.gds" "$out/candidate.def" /tmp/carrier-lefs \
    "$out/interfaces.json" --placement-preview
python "$d/route_faults.py" record-passives "$out/candidate.gds" "$out/fault-controls.json" \
    --probe "$out/candidate.def" /tmp/carrier-lefs
cmp "$out/fault-controls.json" "$d/device-carrier/package-power-fault-controls.json"
for gds in /tmp/passives.gds "$out/candidate.gds"; do
    klayout -b -r "$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc" \
        -rd "input=$gds" -rd "report=$out/$(basename "$gds" .gds).lyrdb" -rd variant=D \
        -rd run_mode=deep -rd threads=3 -rd decks=metal1,metal2,metal3,metal4,metal5,via1,via2,via3,via4
done
```

## Oscillator Kelvin checks on the package-power stream

Two checks read the package-power stream and write no stream: the selected Kelvin paths through the two extracted selector masters of the oscillator addresses, and the native antenna deck. The first passes with recorded refusals of its faults. The antenna deck fails with 13 `ANT.16_i_ANT.4` markers on net `F1_424`, which are already on the passive-bank stream. The parent of the next stage is still the package-power stream. Two more read the decoder stage further down: its route archive, which names the enable nets routed to the two selector masters for all eight oscillator addresses and passes with four refusals, and its stream, on which an 18-run nominal start-up bench switches those gates as routed and passes with recorded refusals. [Records, controls and replay](isolated-ring/README.md)

## Antenna repair on the 428-signal carrier

The stage after the package-power repair removes the one antenna finding of the routed carrier. Its parent is the committed package-power stream above, GDS SHA-256 `8aa79a57…` and DEF `a1f9c242…`, and `repair_carrier_antenna.py` refuses another. Its GDS is `890d389d…` and its DEF `4ef61115…`. [Measurements](device-carrier/antenna-repair.json) · [Fault controls](device-carrier/antenna-repair-fault-controls.json)

### Cause

The native GF180D antenna deck, 24 rules in deep mode, reports 13 markers of `ANT.16_i_ANT.4` on the parent, all on net `F1_424`: ten are the ten gate fingers of MOS-capacitor code 424 and three are the Metal3 that hangs on them. The deck measures 1.368 µm² of thin gate oxide, no diffusion, and 1,544.26 µm of Metal3 perimeter, 833.90 µm² of sidewall at 0.54 µm. The ratio is 609.58 against a limit of 400.

Code 424 is ten 0.36 × 0.38 µm fingers of `nfet_03v3`, the only thin-oxide gate in the bank below 84 µm². Its route leaves the bank on a 10.5 µm Metal3 stub, rises 347 µm on Metal2 and runs 747 µm west on Metal3. It then crosses 58.8 µm on Metal5 before it reaches selector bank 26. The rule reads each metal with only the layers below it connected, so at Metal3 the gate carries that 747 µm run and the selector's diffusion is not yet on the net. The bank's own Metal3 is not the cause: with the long run detached, 46.62 µm of Metal3 perimeter remains on the gate.

The other gate nets of the bank pass by a wide margin. The two other thin-oxide overlap codes, 425 and 426, have 114 and 84 µm² of gate and reach 2.0 µm² of selector diffusion at Metal3, for ratios of 14.9 and 19.8. The small overlap codes 436, 439 and 442 are 6 V devices, where diffusion counts fifteen times, and stay at or below 15.0. The carrier LEFs give no gate area on the bank's pins, so the router could not see any of this.

### Repair

The stage ends the Metal2 riser three tracks early, at y = 3,408.16 µm, and carries the route over the last 1.68 µm to the Metal3 run on Metal4, at x = 3,216.64 µm. The long Metal3 run then meets the gate only when Metal4 is drawn. The new Via2 and Via3 landings are joined by a 0.52 × 0.28 µm Metal3 pad, which holds the minimum area of M3.3. The stage changes one net inside a 0.8 × 2.5 µm window and refuses any other difference between the two DEF masks: it removes 0.4704 µm² of Metal2, moves one Via2 cut, and adds 0.1456 µm² of Metal3, two Via3 cuts and 0.5768 µm² of Metal4. No device, placement or bank view changes, and no diode is added to the measured node.

| Check on the repaired stream | Result |
|---|---|
| Native antenna deck, 24 rules | no marker; 13 on the parent |
| Native Metal1–Metal5 and Via1–Via4 decks, 52 rules | no marker |
| Ratio of the code 424 gate at Metal3 | 18.40, from 609.58 |
| Ratio of the same gate at Metal2, Metal4 and Metal5 | 26.61, 2.57 and 26.46 |
| Detailed router's checker, 70 × 60 µm around the jumper | no finding, as on the parent |
| Carrier probe | 428 of 1,638 regular nets connected; the record equals the parent's but for the GDS digest |
| Nine faulty copies | each refused with the parent's refusal, word for word |

The deck prints a ratio only for a net that fails. `antenna_ratios.py` repeats its ten metal perimeter rules with the same derived layers and the same connectivity at each metal, and gives the ratio of the code 424 gate after the repair. On the failing parent net it returns the deck's gate area, perimeter and ratio. The largest ratios it finds elsewhere on the repaired stream are 347.9 at Metal4, 339.4 at Metal2 and 311.3 at Metal3, all on thin oxide and all below 400; a later route change on those nets needs the deck run again.

| Control | Observed |
|---|---|
| Parent stream, no jumper | `'ANT.16_i_ANT.4' : 13 violation(s)` |
| Riser ended one track below the Metal3 run, so its landing sits on the track of another net | router checker: `Short srcs: net:F2_446 net:F1_424 … on Layer Metal3` |
| The stage's own DEF or GDS offered as parent | `Stale parent DEF: not the committed parent stage`, `Stale parent GDS: not the committed parent stage` |
| The jumper applied a second time | `The riser at 3216.64 µm already ends on a Metal4 jumper` |
| A reader result for another stream offered to the record | `The antenna reader result describes another stream` |

The decks run here cover antenna and the five thin metals and four vias. MetalTop, the front end, density, the full 763-rule deck and LVS were not run on this stream, and die-level signoff remains open in [issue #91](https://github.com/2AMLogic/gf180-cryo-char/issues/91). A native report carries no digest of the stream it read, so the record ties each report to its stream by the replay below and by requiring the reader and the report to agree; it keeps counts, marker coordinates and the deck's measured values, not the report files. The router's checker reads the DEF and the carrier LEFs, which hold no antenna data.

### Reproduction

Build the package-power stream above first. The stage takes about 15 seconds, the antenna deck about a minute and the metal and via decks about three minutes on three threads, each ratio survey about 40 seconds, the probe about 20 minutes and the nine fault controls about six minutes. The native runs used KLayout 0.30.12 and the decks of the gf180mcuD PDK at `f6eeac7d…`; the router's checker ran in the image that routed the passive banks.

```sh
export PYTHONPATH="$PWD:$PWD/flow/shuttle-stream"
d=flow/shuttle-stream
export CRYO_EARLIER_SELECTION=1
parent=/tmp/cryo-populated-power
out=/tmp/cryo-carrier-antenna
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
deck="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc"
mkdir -p "$out/parent" "$out/router"
python "$d/repair_carrier_antenna.py" build "$parent/candidate.def" "$parent/candidate.gds" \
    /tmp/carrier-lefs "$tech" "$out" > "$out/build.json"
native() {  # input, report, decks
    klayout -b -r "$deck" -rd "input=$1" -rd "report=$2" -rd variant=D -rd run_mode=deep \
        -rd threads=3 -rd "decks=$3"
}
native "$parent/candidate.gds" "$out/parent/antenna.lyrdb" antenna
native "$out/candidate.gds" "$out/antenna.lyrdb" antenna
native "$out/candidate.gds" "$out/metal-via.lyrdb" metal1,metal2,metal3,metal4,metal5,via1,via2,via3,via4
python "$d/read_antenna.py" "$out/parent/antenna.lyrdb" "$parent/candidate.gds" "$parent/candidate.def" \
    /tmp/carrier-lefs "$tech" > "$out/antenna-parent.json"
python "$d/read_antenna.py" "$out/antenna.lyrdb" "$out/candidate.gds" "$out/candidate.def" \
    /tmp/carrier-lefs "$tech" > "$out/antenna.json"
python "$d/antenna_ratios.py" "$parent/candidate.gds" --gates 2900 3050 3206.24 3401.24 > "$out/ratios-parent.json"
python "$d/antenna_ratios.py" "$out/candidate.gds" --gates 2900 3050 3206.24 3401.24 > "$out/ratios.json"
python "$d/probe_carrier.py" "$out/candidate.gds" "$out/candidate.def" /tmp/carrier-lefs \
    "$out/interfaces.json" --placement-preview
python "$d/route_faults.py" record-passives "$out/candidate.gds" "$out/fault-controls.json" \
    --probe "$out/candidate.def" /tmp/carrier-lefs
cmp "$out/fault-controls.json" "$d/device-carrier/antenna-repair-fault-controls.json"
python "$d/repair_carrier_antenna.py" landing "$parent/candidate.def" "$out/router/short.def" 1120
check() {  # name, DEF
    docker run --rm -v /tmp/carrier-lefs:/lefs:ro -v "$PWD/$d/device-carrier:/flow:ro" \
        -v "$(dirname "$2"):/in:ro" -v "$out/router:/out" -e CARRIER_LEFS=/lefs \
        -e "CARRIER_INPUT=/in/$(basename "$2")" -e "CARRIER_OUTPUT=/out/$1.drc" \
        -e "CARRIER_BOX=6360000 6760000 6500000 6880000" "$image" \
        /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -no_splash -exit /flow/antenna-check.tcl
}
check parent "$parent/candidate.def"
check repaired "$out/candidate.def"
check landing-two-tracks-higher "$out/router/short.def"
python "$d/repair_carrier_antenna.py" record "$out" "$parent/candidate.gds" --klayout "KLayout 0.30.12" \
    --pdk "gf180mcuD at f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7" --image "$image" \
    | cmp - "$d/device-carrier/antenna-repair.json"
```

`read_antenna.py` is the reader of the oscillator Kelvin checks, copied unchanged so that this stage can be replayed without them. Its output without `--contained` is the one this stage's record embeds, byte for byte.

`verification/test_carrier_antenna.py` writes and reads back a one-cell stand-in for the jumper on every run. With `CARRIER_ANTENNA_PARENT` set to the package-power output directory, `CARRIER_LEFS` to the carrier LEFs and `PDK_ROOT` set, it also runs `build` on the real parent and requires the recorded GDS and DEF digests. The stage reads the parent stream before the DEF masks: read in the other order, the merged Metal4 is the same 11,793 polygons in another sequence and the GDS digest is `5c1945d4…`, with identical geometry on every layer.

## Opening the isolated-FET bank on the installed carrier

The stage after the antenna repair opens the isolated-FET bank for routing. Its parent is the committed antenna-repair stream above, GDS SHA-256 `890d389d…` and DEF `4ef61115…`, and `isofet_exits.py` refuses another. The committed placement [seals the bank's 64 terminals](#isolated-fet-exits), and the exit layers are Metal2 and Metal3: on the [recorded trial](device-carrier/isofet-exits-order.json) of both orders they are the pair on which the isolated FETs and the decoder both close in the order the stages route them, where the committed Metal3 and Metal4 leave two decoder nets open. Rebuilding the placement on the exit view would give every stream after it new bytes and every stage before this one a new route record and probe, for a change that touches one macro's fill and seven blockages. The stage makes the change on the installed carrier instead, and the records of the stages before it stand. [Record](device-carrier/isofet-exits-carrier.json)

The stage drops the bank's Metal2 and Metal3 dummy inside its outline: 3,742.00 µm² and 7,353.50 µm². The second is less than the 7,402.39 µm² the exit view records by the 48.89 µm² the committed view already cut back at its pins, so the opened bank is the exit view. It removes the three Metal2 and four Metal3 keepouts that the clearance of that dummy cast beyond the bank's outline, so the DEF carries 6,255 blockages where its parent carries 6,262, and changes nothing else in it: its 428 fixed nets of 1,638 are the parent's. Read back, the saved stream differs from its parent in `isofet_bank__density_fill` on Metal2 and Metal3 only, among 1,496 cells, and the stage refuses any other difference, a moved instance or a changed label. The bank equals the exit view the trial staged (`23104325…`) and the abstract it publishes for the router is `5fd631d6…`, the one the trial's stages read.

| Check on the opened carrier | Result |
|---|---|
| Carrier probe | 428 of 1,638 regular nets connected; the record equals the parent's but for the GDS digest |
| Native Metal1–Metal5 and Via1–Via4 decks, 52 rules in deep mode | no marker |
| Trial driver's isolated-FET stage on the opened carrier, corridor keepout | 64 of 64 nets routed, no router finding, 5 iterations, no wire in the corridor |
| Defect controls of the stages before | not repeated: the stage draws no metal and moves no instance |

The trial is the committed driver's own stage (`decoder_first.py stage`, `trial-route.tcl` behind the corridor adjustment of `decoder-first.tcl`), run on the opened carrier with the abstracts `abstracts` writes and read back through the same driver: 64 nets, 428 fixed before it, no finding, none left open and none with wire in the keepout, on OpenROAD `26Q3-1510-g6cb3f2b704` on two threads. The same stage took 10 iterations on the trial chain. Its global router reports 1,128 overflowed cells, as it reports 914 on the trial chain, and the detailed router nothing. A trial is evidence about the stream and not a route to install: the [routing stage](#routing-the-isolated-fets-on-the-opened-carrier) builds on this parent and draws its own routes.

The opened carrier is in the KLT artifact broker, its [GDS and DEF](device-carrier/isofet-exits.artifacts.json), so the routing stage after it starts from these bytes on any host instead of building the chain. Fetch them with the project KLT pin; each digest is verified on retrieval.

```sh
m=flow/shuttle-stream/device-carrier/isofet-exits.artifacts.json
uvx --from klayout-tools==0.9.2 klt artifact get "$m#exits.gds" --repo 2AMLogic/gf180-cryo-char -o exits.gds
uvx --from klayout-tools==0.9.2 klt artifact get "$m#exits.def" --repo 2AMLogic/gf180-cryo-char -o exits.def
```

The decks cover the five thin metals and four vias only. The bank now holds 4.04 % of Metal2 and 0.21 % of Metal3, where the exit view alone fails `M2.4` and `M3.4` ([view report](device-carrier/isofet-metal2-metal3-view-drc.lyrdb)); both densities are for the routes and the die fill to close. The antenna, MetalTop, density and full 763-rule decks and LVS were not run on this stream, no route is drawn here, and die-level signoff remains open in [issue #91](https://github.com/2AMLogic/gf180-cryo-char/issues/91).

### Reproduction

Build the antenna-repair stream above first. The stage takes about ten seconds, the native run about three minutes on two threads, the trial about two minutes and the probe about 29 minutes. The native run used KLayout 0.30.12 and the decks of the gf180mcuD PDK at `f6eeac7d…`. On 2026-12-05 every installed stage from the views to the antenna repair reproduced byte for byte on a cloud worker in about ten minutes without the probes, with the two recorded OpenROAD images: each route archive, DEF and GDS matched the digest its record names.

```sh
export PYTHONPATH="$PWD"
export CRYO_EARLIER_SELECTION=1
d=flow/shuttle-stream
parent=/tmp/cryo-carrier-antenna
out=/tmp/cryo-isofet-exits
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
deck="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc"
python "$d/isofet_exits.py" open "$parent/candidate.def" "$parent/candidate.gds" /tmp/carrier-lefs "$out" > "$out/open.stdout"
cmp "$out/open.stdout" <(python -c "import json,sys; print(json.dumps(json.load(open(sys.argv[1])), indent=2))" "$out/open.json")
mkdir -p /tmp/exit-lefs && cp /tmp/carrier-lefs/*.lef /tmp/exit-lefs/
python "$d/isofet_exits.py" abstracts /tmp/exit-lefs
python "$d/probe_carrier.py" "$out/exits.gds" "$out/exits.def" /tmp/exit-lefs "$out/interfaces.json" --placement-preview
klayout -b -r "$deck" -rd "input=$out/exits.gds" -rd "report=$out/metal-via.lyrdb" -rd variant=D \
    -rd run_mode=deep -rd threads=2 -rd decks=metal1,metal2,metal3,metal4,metal5,via1,via2,via3,via4
python "$d/decoder_first.py" stage "$out/exits.def" isolated-fets "$out/isolated-fets" "$out/after-isolated-fets.def" \
    /tmp/exit-lefs "$tech" --threads 2 --iterations 64 --corridor 1.0
python "$d/isofet_exits.py" record "$out" "$out/interfaces.json" "$out/metal-via.lyrdb" /tmp/exit-lefs "$tech" \
    /tmp/exits-record.json --klayout "KLayout 0.30.12" --pdk "gf180mcuD at f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7" \
    --trial "$out/isolated-fets"
cmp /tmp/exits-record.json "$d/device-carrier/isofet-exits-carrier.json"
```

The record is reproduced from a stream the stage built; the broker's copy is the same stream, and `record` reads a stage directory, not a fetched pair.

`abstracts` writes the eleven specimen abstracts as the exit views publish them, for the router input of the [isolated-FET routing stage](#routing-the-isolated-fets-on-the-opened-carrier): `/tmp/exit-lefs` is the carrier LEFs with that folder's `dut_isofet_bank.lef` in place of the committed one, and both the probe and the trial read it.

`verification/test_isofet_exits.py` needs no stream: it builds the views, drops the committed bank's dummy and requires the exit view, opens the committed placement DEF and requires the seven keepouts and nothing else, and reads the committed record against its parent, the trial and the antenna-repair record. With `ISOFET_EXITS_PARENT` set to the antenna-repair output directory and `CARRIER_LEFS` to the carrier LEFs, it also runs `open` on the real parent and requires the recorded GDS and DEF digests.

## Routing the isolated FETs on the opened carrier

The stage after the exits routes the bank's 64 nets and fixes them into the carrier. Its parent is the opened carrier above, GDS SHA-256 `813b2c12…` and DEF `f02ac327…`, and `isofet_routes.py` refuses another. Its GDS is `e55f2c45…` and its DEF `cf2932b0…`. [Record](device-carrier/isofet-routes-carrier.json) · [Routes](device-carrier/isofet-routes.def.gz)

The router input is the committed trial driver's own for this stage: the 64 open nets with the 428 fixed before them and a blockage on the exact metal of each, SHA-256 `87dcb39c…`, the input the trial [closed on](device-carrier/isofet-exits-carrier.json). `route` prepares it again and refuses another. The corridor between the two large MIM specimens is closed to the stage's global routes by the stage's own route script, `device-carrier/isofet-route.tcl`, on every signal layer and as a setting the stage records: the keepout is read from the opened carrier, and the script prints what it was given. Otherwise the script takes the committed routing stages' flow, with a fresh output directory, an input snapshot and an error on an open or DRC-failing route.

On OpenROAD `26Q3-1510-g6cb3f2b704` on two threads the router closed all 64 nets with no finding in 5 iterations, and none has wire in the keepout. Its `routed.def` is the one the committed trial driver's stage wrote on the same input on the same host, byte for byte, and the applied DEF is that trial's after-state. The routes use Metal1 to Metal5 and Via1 to Via4, about 219 mm of wire for the 64 nets (636 mm across all 492 fixed nets), and add 64,542.67 µm² (0.0645 mm²) of metal and cuts to the top level. The carrier keeps its 6,255 blockages and no added metal lies inside one. 492 of its 1,638 signal nets are fixed.

| Check on the routed carrier | Result |
|---|---|
| Carrier probe | 492 of 1,638 regular nets connected; every other count equals the opened carrier's |
| Native Metal1–Metal5 and Via1–Via4 decks, 52 rules in deep mode | no marker |
| Native antenna deck, 24 rules | 82 markers on 12 nets; none on the opened carrier |

### Antenna on the isolated-FET gates

The antenna markers are the stage's own: the opened carrier passed the same deck as this stage's parent control, and the antenna repair above left its stream with none. Every marker lies on a net that ends on the isolated-FET bank: `F2_401`, `F2_403` to `F2_407`, `F2_409` to `F2_411` and `F2_413` to `F2_415`, twelve of the sixty-four. `F4_414`, the body of specimen 414, only passes over that specimen's gate at Metal3 and is not on a failing net: the reader keeps the nets under a rule's metal markers and none under its gate markers. The deck measures each one's gate and the metal sidewall it carries at Metal3: gates of 0.1176 to 1.28 µm² carry 154.47 to 2,214.22 µm² of sidewall, ratios of 511.52 to 3,239.69 where the rules ask for 400. `ANT.16_i_ANT.4` reports the six thin-oxide gates with 45 markers and `ANT.16_ii_ANT.4` the six thick-oxide gates with 31. `F2_403`, whose net holds 2 µm² of diffusion already at Metal3, is reported at Metal5 as well, `ANT.16_i_ANT.6` with six markers and a ratio of 455.93.

The stage is routed with zero router findings and is not clean on the native deck. The deck reports the other eleven at Metal3 only, not at Metal4 or Metal5. A gate that met its run only from Metal4 up would read at Metal4 and at Metal5 as it reads today, so a jumper like the one in the [antenna repair](#antenna-repair-on-the-428-signal-carrier) would clear those eleven if it left each gate a short enough stub on the layers below; it would have to lie outside the bank, whose Metal4 and Metal5 dummy the exits leave in place. `F2_403` would stay above the limit at Metal5. That is an inference from the deck's reports and not a measured repair: no jumper is drawn here, and the repair is the next item for this stage on [issue #330](https://github.com/2AMLogic/gf180-cryo-char/issues/330). The deck's measured values and the nets of each rule are in the record.

MetalTop, density and the full 763-rule decks and LVS were not run on this stream, and die-level signoff remains open in [issue #91](https://github.com/2AMLogic/gf180-cryo-char/issues/91).

The routed carrier is in the KLT artifact broker, its [GDS and DEF](device-carrier/isofet-routes.artifacts.json), so the repair and the decoder stage after it start from these bytes on any host.

### Reproduction

Start from the opened carrier: either build it as above and run `isofet_exits.py abstracts /tmp/exit-lefs`, or fetch its GDS and DEF from the broker as in the section above. The route takes about two minutes in the pinned image, the stream under a minute, the metal and via decks about three minutes and each antenna deck over a minute on two threads, and the probe about 28 minutes. The native runs used KLayout 0.30.12 and the decks of the gf180mcuD PDK at `f6eeac7d…`.

```sh
export PYTHONPATH="$PWD"
export CRYO_EARLIER_SELECTION=1
d=flow/shuttle-stream
m=$d/device-carrier/isofet-exits.artifacts.json
parent=/tmp/cryo-isofet-routes-parent
out=/tmp/cryo-isofet-routes
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
deck="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc"
mkdir -p "$parent" "$out"
uvx --from klayout-tools==0.9.2 klt artifact get "$m#exits.gds" --repo 2AMLogic/gf180-cryo-char -o "$parent/exits.gds"
uvx --from klayout-tools==0.9.2 klt artifact get "$m#exits.def" --repo 2AMLogic/gf180-cryo-char -o "$parent/exits.def"
python "$d/isofet_routes.py" route "$parent/exits.def" /tmp/exit-lefs "$tech" "$out" > "$out/route.stdout"
python "$d/isofet_routes.py" apply "$parent/exits.def" "$parent/exits.gds" /tmp/exit-lefs "$tech" \
    "$out/routes.def.gz" "$out/route.json" "$out/candidate.def" "$out/candidate.gds" > "$out/apply.stdout"
cmp "$out/routes.def.gz" "$d/device-carrier/isofet-routes.def.gz"
python "$d/probe_carrier.py" "$out/candidate.gds" "$out/candidate.def" /tmp/exit-lefs \
    "$out/interfaces.json" --placement-preview
native() {  # input, report, decks
    klayout -b -r "$deck" -rd "input=$1" -rd "report=$2" -rd variant=D -rd run_mode=deep \
        -rd threads=2 -rd "decks=$3"
}
native "$out/candidate.gds" "$out/metal-via.lyrdb" metal1,metal2,metal3,metal4,metal5,via1,via2,via3,via4
native "$out/candidate.gds" "$out/antenna.lyrdb" antenna
native "$parent/exits.gds" "$out/parent-antenna.lyrdb" antenna
python "$d/read_antenna.py" --contained "$out/antenna.lyrdb" "$out/candidate.gds" "$out/candidate.def" \
    /tmp/exit-lefs "$tech" > "$out/antenna-read.json"
python "$d/isofet_routes.py" record "$out" "$out/interfaces.json" "$out/metal-via.lyrdb" "$out/antenna.lyrdb" \
    "$out/antenna-read.json" "$parent/exits.gds" "$out/parent-antenna.lyrdb" /tmp/isofet-routes-record.json \
    --klayout "KLayout 0.30.12" --pdk "gf180mcuD at f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
cmp /tmp/isofet-routes-record.json "$d/device-carrier/isofet-routes-carrier.json"
```

`route` needs Docker and writes nothing into the stage directory but the routes archive, its record and the router's run folder. `record` reads that directory, not a fetched pair.

`verification/test_isofet_routes.py` needs no stream: it reads a stand-in run back and requires the archive, the record's refusals and the committed archive, record and broker manifest against the opened carrier and the trial. With `ISOFET_ROUTES_PARENT` set to a directory holding the opened carrier as `exits.def` and `exits.gds`, `CARRIER_LEFS` to the exit LEFs and `CARRIER_TECH` to the technology file, it also prepares the router input on the real parent and requires the trial's digest; with `ISOFET_ROUTES_APPLY` set as well it streams the carrier in a process of its own and requires the recorded GDS and DEF digests. The input has to be prepared before a process reads the opened carrier's stream: after that read KLayout returns the merged metal of the fixed routes in another order, and the prepared blockages are the same but their bytes differ.

## Metal4 jumpers on the isolated-FET gates

The stage after the routes repairs eight of the twelve gate nets the antenna deck reports on the routed carrier. Its parent is that carrier, GDS SHA-256 `e55f2c45…` and DEF `cf2932b0…`, and `isofet_antenna.py` refuses another. Its GDS is `6bd431aa…` and its DEF `a96a12f6…`. [Record](device-carrier/isofet-antenna.json)

Each of the twelve routes runs hundreds of micrometres on Metal3 before it first rises to Metal4, and `ANT.16` reads the gate with only the layers below the metal connected. A jumper cuts the net's horizontal Metal3 run over 1 µm and carries the route over the cut on Metal4: two `Via3_HV` cuts 1 µm apart under a 1.28 × 0.38 µm rectangle of Metal4, as the [antenna repair](#antenna-repair-on-the-428-signal-carrier) drew on `F1_424`. The long run then meets the gate only when Metal4 is drawn, where every one of these nets already passes. The cut lies west of the bank, on the gate's side of the route's first via to Metal4 and where the gate has no diffusion. Every site keeps at least 2.5 µm from every other net's Metal4 and Via3, the supply stripes included. `F2_414` runs 0.56 µm from the tracks of `F2_413` and `F2_415`, and its jumper lies 2 µm west of theirs. The stage changes the eight nets and nothing else: it removes 1.3888 µm² of Metal3 and adds 3.8912 µm² of Metal4 and 1.0816 µm² of Via3. No device, placement or bank view changes, and no diode is added to a measured gate.

| Net | Gate (µm²) | Metal3 perimeter on the gate, before → after (µm) | Ratio at Metal3, before → after |
|---|---:|---:|---:|
| `F2_401` | 0.4746 | 2,704.98 → 150.34 | 3,077.73 → 171.06 |
| `F2_405` | 0.4746 | 2,080.27 → 59.91 | 2,366.93 → 68.17 |
| `F2_406` | 1.13 | 1,428.32 → 108.40 | 682.56 → 51.80 |
| `F2_409` | 0.64 | 1,158.62 → 60.86 | 977.59 → 51.35 |
| `F2_410` | 1.28 | 1,212.50 → 108.02 | 511.52 → 45.57 |
| `F2_413` | 0.565 | 1,184.13 → 61.49 | 1,131.73 → 58.77 |
| `F2_414` | 1.13 | 1,227.49 → 112.21 | 586.59 → 53.62 |
| `F2_415` | 0.275 | 1,263.55 → 156.59 | 2,481.15 → 307.49 |

Four nets stay above the limit of 400, so the stage is routed with zero router findings and is still not clean on the native deck. The exits left the bank's Metal4 dummy in place, and no jumper lies inside the outline:

- `F2_404` keeps 3,052.89. Its route carries 116 µm of Metal3 on the gate before it leaves the bank, and a 0.28 µm² gate admits 207 µm of perimeter.
- `F2_403` keeps 1,313.54 at Metal3 and 455.93 at Metal5. It carries 140 µm of Metal3 on the gate inside the bank, where a 0.1176 µm² gate admits 87, and its 788 µm run on Metal5 hangs on 2 µm² of diffusion.
- `F2_407` keeps 537.74. Its route reaches its selector on Metal1 to Metal3, so the selector's 2 µm² of diffusion counts at Metal3 today. The nearest site outside the bank is 73 µm from the gate, and a jumper there leaves no diffusion on the gate's side and measures 727.07, so it is not drawn.
- `F2_411` keeps 3,239.69. Its first wire clear of the bank's dummy leaves 156 µm of Metal3 on the gate, and a 0.35 µm² gate admits 259 µm of perimeter.

Each of the four needs its jumper inside the bank, in a window cut in the Metal4 dummy, which must then keep its 2 µm from drawn metal (`DM4.3`), and `F2_403` a shorter run on Metal5 as well. No window is cut here.

| Check on the repaired carrier | Result |
|---|---|
| Carrier probe | 492 of 1,638 regular nets connected; every other count equals the routed carrier's |
| Native Metal1–Metal5 and Via1–Via4 decks, 52 rules in deep mode | no marker |
| Native antenna deck, 24 rules | 38 markers on 4 nets; 82 on 12 on the routed carrier |
| Ratio of the eight nets at Metal4 and Metal5 | 107.39 at most at Metal4, from 104.59; unchanged at Metal5 |

At Metal4 each jumped net gains the rectangle's 3.32 µm of perimeter and keeps its diffusion; at Metal5 nothing changes. The repaired carrier is in the KLT artifact broker, its [GDS and DEF](device-carrier/isofet-antenna.artifacts.json), so the window the four nets need and the decoder stage start from these bytes on any host. MetalTop, density and the full 763-rule decks and LVS were not run on this stream, and die-level signoff remains open in [issue #91](https://github.com/2AMLogic/gf180-cryo-char/issues/91).

### Reproduction

Start from the routed carrier: either build it as above, or fetch its GDS and DEF from the broker as in the section above. `/tmp/exit-lefs` is the carrier LEFs with the bank's exit abstract. The stage takes about fifteen seconds, the metal and via decks about four minutes and each antenna deck under two minutes on two threads, each ratio survey about forty seconds, and the probe about 28 minutes. The native runs used KLayout 0.30.12 and the decks of the gf180mcuD PDK at `f6eeac7d…`.

```sh
export PYTHONPATH="$PWD"
export CRYO_EARLIER_SELECTION=1
d=flow/shuttle-stream
m=$d/device-carrier/isofet-routes.artifacts.json
parent=/tmp/cryo-isofet-antenna-parent
out=/tmp/cryo-isofet-antenna
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
deck="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc"
mkdir -p "$parent" "$out"
uvx --from klayout-tools==0.9.2 klt artifact get "$m#candidate.gds" --repo 2AMLogic/gf180-cryo-char -o "$parent/candidate.gds"
uvx --from klayout-tools==0.9.2 klt artifact get "$m#candidate.def" --repo 2AMLogic/gf180-cryo-char -o "$parent/candidate.def"
python "$d/isofet_antenna.py" build "$parent/candidate.def" "$parent/candidate.gds" /tmp/exit-lefs "$tech" "$out" > "$out/build.stdout"
cmp "$out/build.stdout" <(python -c "import json,sys; print(json.dumps(json.load(open(sys.argv[1])), indent=2))" "$out/build.json")
python "$d/probe_carrier.py" "$out/candidate.gds" "$out/candidate.def" /tmp/exit-lefs \
    "$out/interfaces.json" --placement-preview
native() {  # input, report, decks
    klayout -b -r "$deck" -rd "input=$1" -rd "report=$2" -rd variant=D -rd run_mode=deep \
        -rd threads=2 -rd "decks=$3"
}
native "$out/candidate.gds" "$out/metal-via.lyrdb" metal1,metal2,metal3,metal4,metal5,via1,via2,via3,via4
native "$out/candidate.gds" "$out/antenna.lyrdb" antenna
native "$parent/candidate.gds" "$out/parent-antenna.lyrdb" antenna
python "$d/read_antenna.py" --contained "$out/antenna.lyrdb" "$out/candidate.gds" "$out/candidate.def" \
    /tmp/exit-lefs "$tech" > "$out/antenna-read.json"
python "$d/antenna_ratios.py" "$out/candidate.gds" --gates 1370 3310 1491.8 3400.89 > "$out/ratios.json"
python "$d/antenna_ratios.py" "$parent/candidate.gds" --gates 1370 3310 1491.8 3400.89 > "$out/ratios-parent.json"
python "$d/isofet_antenna.py" record "$out" "$out/interfaces.json" "$out/metal-via.lyrdb" "$out/antenna.lyrdb" \
    "$out/antenna-read.json" "$parent/candidate.gds" "$out/parent-antenna.lyrdb" "$out/ratios.json" \
    "$out/ratios-parent.json" /tmp/isofet-antenna-record.json \
    --klayout "KLayout 0.30.12" --pdk "gf180mcuD at f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
cmp /tmp/isofet-antenna-record.json "$d/device-carrier/isofet-antenna.json"
```

`record` reads the stage directory, not a fetched pair, and refuses a marker on the metal and via decks, a parent deck that no longer reports what the routed carrier's record keeps, and a reader result for another stream.

`verification/test_isofet_antenna.py` needs no stream: it draws the eight jumpers on a one-cell stand-in, writes and reads back the stream, and requires the record's refusals and the committed record against the table. With `ISOFET_ANTENNA_PARENT` set to a directory holding the routed carrier as `candidate.def` and `candidate.gds`, `CARRIER_LEFS` to the exit LEFs and `PDK_ROOT` set, it also runs `build` on the real parent and requires the recorded GDS and DEF digests.

## Windows in the bank's Metal4 dummy

The stage after the jumpers repairs the four gate nets that stay above the limit, and the antenna deck then reports nothing on the stream. Its parent is the jumpered carrier above, GDS SHA-256 `6bd431aa…` and DEF `a96a12f6…`, and `isofet_windows.py` refuses another. Its GDS is `16d44738…` and its DEF `1e750bcd…`. [Record](device-carrier/isofet-windows.json)

Each of the four carries its gate's route on Metal3 for tens of micrometres before it leaves the bank, where no jumper could lie over its dummy. Inside the bank every one of them has a horizontal Metal3 wire within 5 µm of the gate's terminal, and the stage draws its jumper there: the same two `Via3_HV` under a 1.28 × 0.38 µm rectangle of Metal4 as the eight west of the bank. The exits kept the bank's Metal4 dummy, a grid of 6 µm tiles with 1 µm gaps over the sixteen devices, and dummy metal keeps 2 µm from drawn metal (`DM4.3`). Around each bridge the stage cuts a window in that dummy, the bridge and 2 µm on every side. The four windows remove 81.26 µm² of the 9,968.28 µm² the bank holds, and every piece they leave is wider than the floor `landing.sturdy` keeps for a dummy.

| Net | Gate (µm²) | Jumper, x at y (µm) | Metal3 perimeter on the gate, before → after (µm) | Ratio at Metal3, before → after |
|---|---:|---|---:|---:|
| `F2_403` | 0.1176 | 1,441.5 to 1,442.5 at 3,343.20 | 286.06 → 7.74 | 1,313.54 → 35.54 |
| `F2_404` | 0.28 | 1,464.5 to 1,465.5 at 3,344.32 | 1,582.98 → 4.50 | 3,052.89 → 8.68 |
| `F2_407` | 0.1176 | 1,439.5 to 1,440.5 at 3,352.16 | 4,100.40 → 7.22 | 537.74 → 33.15 |
| `F2_411` | 0.35 | 1,445.5 to 1,446.5 at 3,382.96 | 2,099.80 → 17.72 | 3,239.69 → 27.34 |

`F2_407` loses the selector diffusion it counted at Metal3 with its jumper, and reads at 33.15 without it. `F2_403` needs a second repair for Metal5, where the rule reads the whole net: its route runs 788 µm on Metal5 at y = 3,302.1 µm, from x = 589.68 to 1,377.6 µm south of the bank, and that run hung on the selector's 2 µm² of diffusion at 455.93. Under the run the channel's Metal4 is free but for a VDD and a VSS stripe, 5 µm wide and 0.9 µm apart, that cross it every 75 µm. The stage drops 62.82 µm of the run onto Metal4 in each of four stretches between the stripes, from x = 840.36 to 1,128.18 µm, on two `Via4_VH` in each: the way the router itself carries `F2_409` over a Metal4 stretch. The run keeps both ends, 251.28 µm of it leave Metal5, and its perimeter on the gate falls from 1,577.60 to 1,082.08 µm, the ratio from 455.93 to 312.73.

The stage changes four nets and the bank's fill cell and nothing else among the stream's 1,496 cells: it removes 0.6944 µm² of Metal3 and 109.79 µm² of Metal5, and adds 72.84 µm² of Metal4, 0.5408 µm² of Via3 and 0.5408 µm² of Via4. Nothing it draws on Metal4, Via3 or Via4 comes within one wire spacing of the metal that was there, the supply stripes included, and the build refuses a mask that changes anywhere else or by any other area. No device, placement or label changes, and no diode is added to a measured gate.

| Check on the repaired carrier | Result |
|---|---|
| Carrier probe | 492 of 1,638 regular nets connected; every other count equals the jumpered carrier's |
| Native Metal1–Metal5 and Via1–Via4 decks, 52 rules in deep mode | no marker |
| Native antenna deck, 24 rules | no marker; 38 on 4 nets on the jumpered carrier and 82 on 12 on the routed carrier |
| Native dummy metal decks, 15 rules in deep mode | no marker, as on the jumpered carrier |
| Ratio survey of the bank, ten rules | every gate below 400; the largest is 347.96 at Metal5 on a 1.13 µm² gate, as on the jumpered carrier |

The isolated-FET stage is routed with zero router findings and clean on the native decks run on its stream: antenna, the five thin metals, the four vias between them and dummy metal. MetalTop, density and the full 763-rule decks and LVS were not run on this stream, and die-level signoff remains open in [issue #91](https://github.com/2AMLogic/gf180-cryo-char/issues/91). The bank's abstract still publishes its Metal4 obstructed as before the windows, which keeps the router out of them.

The repaired carrier is in the KLT artifact broker, its [GDS and DEF](device-carrier/isofet-windows.artifacts.json), so the decoder stage starts from these bytes on any host.

### Reproduction

Start from the jumpered carrier: either build it as above, or fetch its GDS and DEF from the broker as in the section above. `/tmp/exit-lefs` is the carrier LEFs with the bank's exit abstract. The stage takes about half a minute, the metal and via decks about six minutes, each antenna deck about two, the dummy metal decks seconds and the probe from half an hour to three quarters of an hour on a shared worker. The native runs used KLayout 0.30.12 and the decks of the gf180mcuD PDK at `f6eeac7d…`.

```sh
export PYTHONPATH="$PWD"
export CRYO_EARLIER_SELECTION=1
d=flow/shuttle-stream
m=$d/device-carrier/isofet-antenna.artifacts.json
parent=/tmp/cryo-isofet-windows-parent
out=/tmp/cryo-isofet-windows
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
deck="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc"
mkdir -p "$parent" "$out"
uvx --from klayout-tools==0.9.2 klt artifact get "$m#candidate.gds" --repo 2AMLogic/gf180-cryo-char -o "$parent/candidate.gds"
uvx --from klayout-tools==0.9.2 klt artifact get "$m#candidate.def" --repo 2AMLogic/gf180-cryo-char -o "$parent/candidate.def"
python "$d/isofet_windows.py" build "$parent/candidate.def" "$parent/candidate.gds" /tmp/exit-lefs "$tech" "$out" > "$out/build.stdout"
python "$d/probe_carrier.py" "$out/candidate.gds" "$out/candidate.def" /tmp/exit-lefs \
    "$out/interfaces.json" --placement-preview
native() {  # input, report, decks
    klayout -b -r "$deck" -rd "input=$1" -rd "report=$2" -rd variant=D -rd run_mode=deep \
        -rd threads=2 -rd "decks=$3"
}
dummy=dummy_metal1,dummy_metal2,dummy_metal3,dummy_metal4,dummy_metal5
native "$out/candidate.gds" "$out/metal-via.lyrdb" metal1,metal2,metal3,metal4,metal5,via1,via2,via3,via4
native "$out/candidate.gds" "$out/antenna.lyrdb" antenna
native "$out/candidate.gds" "$out/dummy.lyrdb" "$dummy"
native "$parent/candidate.gds" "$out/parent-antenna.lyrdb" antenna
native "$parent/candidate.gds" "$out/parent-dummy.lyrdb" "$dummy"
python "$d/read_antenna.py" --contained "$out/antenna.lyrdb" "$out/candidate.gds" "$out/candidate.def" \
    /tmp/exit-lefs "$tech" > "$out/antenna-read.json"
python "$d/antenna_ratios.py" "$out/candidate.gds" --gates 1370 3310 1491.8 3400.89 > "$out/ratios.json"
python "$d/antenna_ratios.py" "$parent/candidate.gds" --gates 1370 3310 1491.8 3400.89 > "$out/ratios-parent.json"
python "$d/isofet_windows.py" record "$out" "$out/interfaces.json" "$out/metal-via.lyrdb" \
    "$out/antenna.lyrdb" "$out/antenna-read.json" "$parent/candidate.gds" "$out/parent-antenna.lyrdb" \
    "$out/dummy.lyrdb" "$out/parent-dummy.lyrdb" "$out/ratios.json" "$out/ratios-parent.json" \
    /tmp/isofet-windows-record.json --klayout "KLayout 0.30.12" \
    --pdk "gf180mcuD at f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
cmp /tmp/isofet-windows-record.json "$d/device-carrier/isofet-windows.json"
```

`record` reads the stage directory, not a fetched pair, and refuses a marker on the metal, via, antenna or dummy metal decks, a parent deck that no longer reports what the jumpered carrier's record keeps, and a reader result for another stream.

`verification/test_isofet_windows.py` needs no stream: it draws the jumpers and the drops on a one-cell stand-in under the bank's hierarchy of cells, cuts the windows, writes and reads back the stream, and requires the record's refusals and the committed record against the tables. With `ISOFET_WINDOWS_PARENT` set to a directory holding the jumpered carrier as `candidate.def` and `candidate.gds`, `CARRIER_LEFS` to the exit LEFs and `PDK_ROOT` set, it also runs `build` on the real parent and requires the recorded GDS and DEF digests.

## Decoder routes with the north dummy of MIM 452 cut back

The stage after the windows routes the decoder's 90 nets and fixes them into the carrier. Its parent is the repaired carrier above, GDS SHA-256 `16d44738…` and DEF `1e750bcd…`, and `decoder_routes.py` refuses another. Its GDS is `1af49dc1…` and its DEF `fa450719…`. [Record](device-carrier/decoder-routes-carrier.json) · [Routes](device-carrier/decoder-routes.def.gz)

The decoder's escapes to the selector banks above `spec_452` pass through the 3.2 µm between that specimen and selector bank 02. The specimen's dummy Metal2 and Metal3 reach its north outline, and the 2 µm of clearance the placement keeps around them ends 1.2 µm below the bank, which closes the channel. On this carrier, as on the [decoder trial](#decoder-before-the-isolated-fets-with-the-mim-corridor-closed), the decoder closes only with the two north keepouts cut back 2 µm. Its control is the committed trial driver's decoder stage on the carrier as placed (`decoder_routes.py control`, [record](device-carrier/decoder-uncut-control.json)): in 60 iterations it closes 86 of the 90 nets and leaves `member_enable[7]`, `member_enable[8]`, `member_enable[9]` and `member_enable_b[7]` open with 16 Metal2 shorts, four of them through `spec_452` itself. The stage makes the cut on the installed carrier. In the stream it takes the last 2 µm off the specimen's dummy Metal2 and Metal3 at its north edge: 573.60 µm² of the Metal2 slab and 434.00 µm² of Metal3, a row of 3 µm tiles that remain as 3 × 1 µm pieces and a wider piece at the east end. The dummy that remains keeps its 2 µm of clearance to the outline, and the two keepouts end there, as `decoder_first.py cut` writes them and the [decoder trial](device-carrier/decoder-first-trial.json) recorded them. The stage refuses a cut that leaves the clearance past the keepouts, and a stream that differs from its parent beyond the specimen's two dummy layers and the route masks the routes change.

The router input is the committed trial driver's own for the decoder: the 90 open nets with the 492 fixed before them and a blockage on the exact metal of each, SHA-256 `efa7d472…`, prepared from the cut carrier. The stage routes in passes, each with the committed routing stages' flow (`device-carrier/decoder-route.tcl`). On OpenROAD `26Q3-1510-g6cb3f2b704` on two threads the first pass closed 89 nets in 60 iterations and left `member_enable[11]` open with two Metal2 spacing findings against `F4_416` and the obstructions beside it at x = 677 µm, far from the cut. Routed once more on the state the first pass ended on, with the other 581 nets fixed, it closed in 6 iterations with no finding, and the router's report on the whole design is then empty. The archive holds each decoder net as the pass that closed it drew it, and each pass's `routed.def` is the trial driver's on the same input, byte for byte.

The routes use Metal1 to Metal5 and Via1 to Via4, about 590 mm of wire for the 90 nets, and add 171,472.34 µm² (0.1715 mm²) of metal and cuts to the top level. Nineteen of the nets run through the band the cut opened above `spec_452`: 139.36 µm² of Metal3 and 9.30 µm² of Metal2 lie inside the keepouts as the placement carried them, `member_enable[7]`, `member_enable[8]` and `member_enable[11]` among them. No added metal lies inside a blockage of the cut carrier, which keeps its 6,255. 582 of its 1,638 signal nets are fixed.

| Check on the routed carrier | Result |
|---|---|
| Carrier probe | 582 of 1,638 regular nets connected; every other count equals the windowed carrier's |
| Native Metal1–Metal5 and Via1–Via4 decks, 52 rules in deep mode | no marker |
| Native antenna deck, 24 rules | 108 markers on 12 nets; none on the windowed carrier |
| Native dummy metal decks, 15 rules in deep mode | no marker, as on the windowed carrier |

### Antenna on the enable gates of the selector banks

The antenna markers are the stage's own: the windowed carrier passed the same deck as this stage's parent control, and the repair above left its stream with none. Every marker lies on a net that drives a selector bank's enable input, `bank_enable[k]` or `bank_enable_b[k]` to its `ben` or `ben_b` pin, and the deck measures each against the gates behind that pin. No measured gate carries a diode: the three nets behind thin-oxide gates read at Metal3 in `ANT.16_i_ANT.4` and the four behind thick-oxide gates in `ANT.16_ii_ANT.4`, where the rules ask for 400.

| Rule | Nets | Markers | Gate (µm²) | Sidewall (µm²) | Ratio |
|---|---|---:|---:|---:|---:|
| `ANT.16_i_ANT.4` | `bank_enable[17]`, `bank_enable_b[60]`, `bank_enable_b[62]` | 21 | 4.0 to 6.0 | 1,865.76 to 2,882.22 | 466.44 to 569.89 |
| `ANT.16_ii_ANT.4` | `bank_enable[22]`, `bank_enable[27]`, `bank_enable[28]`, `bank_enable_b[8]` | 31 | 0.552 to 1.724 | 1,333.34 to 1,932.42 | 947.73 to 3,337.83 |
| `ANT.16_i_ANT.5` | `bank_enable[60]` | 5 | 4.0 | 2,792.56 | 698.14 |
| `ANT.16_i_ANT.6` | `bank_enable[5]`, `bank_enable[60]`, `bank_enable_b[23]`, `bank_enable_b[28]`, `bank_enable_b[29]` | 51 | 4.0 to 8.0 | 2,979.81 to 5,171.17 | 480.99 to 711.71 |

`bank_enable[60]` is reported at Metal4 and at Metal5. The deck's measured values and the nets of each rule are in the record.

The stage is routed with zero router findings and is not clean on the native deck. The seven nets the deck reports at Metal3 carry their run to the bank on that layer, and would read as the [eight jumpers](#metal4-jumpers-on-the-isolated-fet-gates) left the isolated-FET gates if each met its run from Metal4 up; the five it reports at Metal5 carry long runs on the top metal, which no jumper shortens, and `F2_403` was repaired by carrying part of such a run on Metal4. That is an inference from the deck's reports and not a measured repair: no jumper is drawn here, and the repair is the next item for this stage on [issue #330](https://github.com/2AMLogic/gf180-cryo-char/issues/330).

MetalTop, density and the full 763-rule decks and LVS were not run on this stream, and die-level signoff remains open in [issue #91](https://github.com/2AMLogic/gf180-cryo-char/issues/91).

The routed carrier is in the KLT artifact broker, its [GDS and DEF](device-carrier/decoder-routes.artifacts.json), so the repair and the array stages start from these bytes on any host.

### Reproduction

Start from the windowed carrier: either build it as above, or fetch its GDS and DEF from the broker as in the section above. `/tmp/exit-lefs` is the carrier LEFs with the bank's exit abstract. The control and the route take about twenty minutes each in the pinned image, the stream under a minute, a few minutes each for the metal and via decks and for each antenna deck, seconds for the dummy metal decks and the probe from half an hour to three quarters of an hour on a shared worker. The native runs used KLayout 0.30.12 and the decks of the gf180mcuD PDK at `f6eeac7d…`.

```sh
export PYTHONPATH="$PWD"
export CRYO_EARLIER_SELECTION=1
d=flow/shuttle-stream
m=$d/device-carrier/isofet-windows.artifacts.json
parent=/tmp/cryo-decoder-routes-parent
out=/tmp/cryo-decoder-routes
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
deck="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc"
mkdir -p "$parent" "$out"
uvx --from klayout-tools==0.9.2 klt artifact get "$m#candidate.gds" --repo 2AMLogic/gf180-cryo-char -o "$parent/candidate.gds"
uvx --from klayout-tools==0.9.2 klt artifact get "$m#candidate.def" --repo 2AMLogic/gf180-cryo-char -o "$parent/candidate.def"
python "$d/decoder_routes.py" control "$parent/candidate.def" /tmp/exit-lefs "$tech" \
    /tmp/cryo-decoder-uncut /tmp/decoder-uncut-control.json > /tmp/decoder-uncut-control.stdout
python "$d/decoder_routes.py" route "$parent/candidate.def" /tmp/exit-lefs "$tech" "$out" > "$out/route.stdout"
python "$d/decoder_routes.py" apply "$parent/candidate.def" "$parent/candidate.gds" /tmp/exit-lefs "$tech" \
    "$out/routes.def.gz" "$out/route.json" "$out/candidate.def" "$out/candidate.gds" > "$out/apply.stdout"
cmp "$out/routes.def.gz" "$d/device-carrier/decoder-routes.def.gz"
python "$d/probe_carrier.py" "$out/candidate.gds" "$out/candidate.def" /tmp/exit-lefs \
    "$out/interfaces.json" --placement-preview
native() {  # input, report, decks
    klayout -b -r "$deck" -rd "input=$1" -rd "report=$2" -rd variant=D -rd run_mode=deep \
        -rd threads=2 -rd "decks=$3"
}
dummy=dummy_metal1,dummy_metal2,dummy_metal3,dummy_metal4,dummy_metal5
native "$out/candidate.gds" "$out/metal-via.lyrdb" metal1,metal2,metal3,metal4,metal5,via1,via2,via3,via4
native "$out/candidate.gds" "$out/antenna.lyrdb" antenna
native "$out/candidate.gds" "$out/dummy.lyrdb" "$dummy"
native "$parent/candidate.gds" "$out/parent-antenna.lyrdb" antenna
native "$parent/candidate.gds" "$out/parent-dummy.lyrdb" "$dummy"
python "$d/read_antenna.py" --contained "$out/antenna.lyrdb" "$out/candidate.gds" "$out/candidate.def" \
    /tmp/exit-lefs "$tech" > "$out/antenna-read.json"
python "$d/decoder_routes.py" record "$out" "$out/interfaces.json" "$out/metal-via.lyrdb" \
    "$out/antenna.lyrdb" "$out/antenna-read.json" "$parent/candidate.gds" "$out/parent-antenna.lyrdb" \
    "$out/dummy.lyrdb" "$out/parent-dummy.lyrdb" /tmp/decoder-routes-record.json \
    --klayout "KLayout 0.30.12" --pdk "gf180mcuD at f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
cmp /tmp/decoder-routes-record.json "$d/device-carrier/decoder-routes-carrier.json"
```

`control` needs Docker too: its record carries the host's run time beside the row the committed driver reads, so its counts are compared with the committed one and not its bytes. `route` needs Docker and writes nothing into the stage directory but each pass's run folder, the routes archive and its record. `apply` reads the parent stream before the DEF masks, as the stages before it do. `record` reads the stage directory, not a fetched pair, and refuses a marker on the metal, via and dummy metal decks, a parent deck that no longer reports what the windowed carrier's record keeps, and a reader result for another stream.

`verification/test_decoder_routes.py` needs no stream: it reads two stand-in passes back, requires the archive, the record's refusals and the committed archive, record, control and broker manifest against the windowed carrier and the decoder trial, cuts the specimen's dummy on a stand-in under its hierarchy of cells and installs added route metal into a stream. With `DECODER_ROUTES_PARENT` set to a directory holding the windowed carrier as `candidate.def` and `candidate.gds`, `CARRIER_LEFS` to the exit LEFs and `PDK_ROOT` set, it also runs `apply` on the real parent with the committed archive and requires the recorded GDS and DEF digests.

## Antenna repair on the twelve `bank_enable` nets

The stage after the decoder routes repairs the twelve nets its antenna deck reports, and the deck then reports nothing on the stream. Its parent is the decoder-routed carrier above, GDS SHA-256 `1af49dc1…` and DEF `fa450719…`, and `decoder_antenna.py` refuses another. Its GDS is `e729bf65…` and its DEF `5942c43792b4…`. [Record](device-carrier/decoder-antenna.json)

### Cause

The deck evaluates a net once at each metal, against every gate that metal connects, and reads the perimeter of that metal alone. Each of the twelve nets fails on one run the router drew on a single layer, and the gates it fails are not all behind the bank's enable pin. Read with `antenna_ratios.py` and the deck's own measured values, the nets fall into three groups:

- **Metal3, thin oxide, three nets.** `bank_enable[17]`, `bank_enable_b[60]` and `bank_enable_b[62]` carry their route from the controller to the bank on Metal3, through a path that stays on Metal1 to Metal3, so the thin-oxide gates behind the bank's `ben` pin read 2.7 to 5.3 mm of Metal3 perimeter at 466.44 to 569.89.
- **Metal3, thick oxide, four nets.** `bank_enable[22]`, `bank_enable[27]`, `bank_enable_b[8]` and `bank_enable[28]` fail on the controller's side: their output pin carries thick-oxide gates of 0.552 to 1.724 µm² that read 2.5 to 3.6 mm of Metal3 at 947.73 to 3,337.83, and on three of them the cluster that fails does not reach the bank at all. The bank's thin-oxide gates on these nets pass at Metal3 throughout.
- **Metal5, five nets.** `bank_enable[60]`, `bank_enable[5]`, `bank_enable_b[23]`, `bank_enable_b[28]` and `bank_enable_b[29]` carry a trunk of 1.1 to 1.6 mm on the top metal south of the controller, where the rule reads the whole net: 480.99 to 711.71. `bank_enable[60]` also fails at Metal4 on a 2.6 mm vertical run east of `spec_455`, at 698.14.

### Repair

Three repairs, each the smallest change that separates a gate from its run. Every site was chosen where the new metal keeps one wire spacing from every shape that was there, the nets' own included, and 2 µm from dummy metal; no dummy changes and no gate gains a diode.

| Repair | Nets | What is drawn |
|---|---|---|
| Jumpers | the seven Metal3 nets | A 1 µm cut in the net's Metal3 where its route is one wire, two `Via3_HV` and a 1.28 × 0.38 µm rectangle of Metal4, as the isolated-FET stages drew theirs |
| Drops | the five Metal5 nets | 62 stretches of the trunk carried on Metal4 between two `Via4_VH`, each in one free stretch between the supply stripes that cross under it every 75 µm: 10, 19, 10, 8 and 15 drops of 38 to 63 µm |
| Run move | `bank_enable[60]` | The lower 1,323.8 µm of its vertical Metal4 run carried on Metal3 between two `Via3_HV`, from y = 1,898.2 to 3,222.0 µm; the channel leaves Metal3 free beside the run |

| Net | Gates the deck measured | Rule | Before | After |
|---|---|---|---:|---:|
| `bank_enable[17]` | 6.0 µm² thin, `sw_bank_17` | `ANT.16_i_ANT.4` | 480.37 | 250.56 |
| `bank_enable_b[60]` | 4.0 µm² thin, `sw_bank_60` | `ANT.16_i_ANT.4` | 466.44 | below the survey's twelfth |
| `bank_enable_b[62]` | 4.0 µm² thin, `sw_bank_62` | `ANT.16_i_ANT.4` | 569.89 | below the survey's twelfth |
| `bank_enable[22]` | 0.898 µm² thick, controller | `ANT.16_ii_ANT.4` | 1,484.78 | below the survey's twelfth |
| `bank_enable[27]` | 0.826 µm² thick, controller | `ANT.16_ii_ANT.4` | 2,339.49 | below the survey's twelfth; its 6.0 µm² thin gates at the bank read 312.94 at Metal3, as 322.07 before |
| `bank_enable[28]` | 1.724 µm² thick, controller | `ANT.16_ii_ANT.4` | 947.73 | 109.67 |
| `bank_enable_b[8]` | 0.552 µm² thick, controller | `ANT.16_ii_ANT.4` | 3,337.83 | 146.15 |
| `bank_enable[60]` | 4.0 µm² thin, `sw_bank_60` | `ANT.16_i_ANT.5`, `ANT.16_i_ANT.6` | 698.14, 711.71 | 340.89, 327.78 |
| `bank_enable[5]` | 8.0 µm² thin, `sw_bank_05` | `ANT.16_i_ANT.6` | 480.99 | 329.65 |
| `bank_enable_b[23]` | 6.0 µm² thin, `sw_bank_23` | `ANT.16_i_ANT.6` | 689.86 | 322.49 |
| `bank_enable_b[28]` | 4.0 µm² thin, `sw_bank_28` | `ANT.16_i_ANT.6` | 590.47 | 320.99 |
| `bank_enable_b[29]` | 4.0 µm² thin, `sw_bank_29` | `ANT.16_i_ANT.6` | 542.18 | 326.59 |

The "after" column is the whole-die survey of the repaired stream, which keeps the twelve largest ratios under each rule; a net below the twelfth is under 175.60 in the thin-oxide rules and under 96.39 in the thick-oxide ones. The jumpers of the three thin-oxide nets lie where each route is one wire: 1,168 µm east along `bank_enable[17]`'s long run at y = 2,339.12 µm, under `sw_bank_60` on `bank_enable_b[60]` and between `sw_bank_60` and `sw_bank_27` on `bank_enable_b[62]`; the bank's own Metal4 dummy closes the wires inside its outline, and the long-run site leaves 2,784 µm of Metal3 on the bank's side, under the limit at 250.56. The four thick-oxide nets take theirs on the first Metal3 wire of the controller pin. `bank_enable[60]` keeps 1,260.24 µm of Metal4 above the moved part, which its gate reads at 340.89: the narrowest margin of the stage.

The stage changes twelve nets and nothing else among the stream's cells: it adds 370.80 µm² of Metal3, 1,100.23 µm² of Metal4, 1.08 µm² of Via3 and 8.38 µm² of Via4, and removes 1.22 µm² of Metal3, 370.56 µm² of Metal4 and 1,698.49 µm² of Metal5. No device, placement or label changes. Three other decoder nets read 387.37 to 395.24 on the repaired stream, under the limit and unchanged by this stage.

| Check on the repaired carrier | Result |
|---|---|
| Added routing metal inside the 6,255 DEF blockages | 0 µm² on each of Metal1–Metal5, measured independently from the decoder-routed and repaired DEFs after verifying both SHA-256 digests |
| Carrier probe | 582 of 1,638 regular nets connected; every other count equals the decoder-routed carrier's |
| Native Metal1–Metal5 and Via1–Via4 decks, 52 rules in deep mode | no marker |
| Native antenna deck, 24 rules | no marker; 108 on 12 nets on the decoder-routed carrier |
| Native dummy metal decks, 15 rules in deep mode | no marker, as on the decoder-routed carrier |
| Ratio survey of the whole die, ten rules | no gate at or over 400; 13 on the decoder-routed carrier |

The decoder stage is routed with zero router findings and clean on the native decks run on its stream: antenna, the five thin metals, the four vias between them and dummy metal. MetalTop, density and the full 763-rule decks and LVS were not run on this stream, and die-level signoff remains open in [issue #91](https://github.com/2AMLogic/gf180-cryo-char/issues/91).

The repaired carrier is in the KLT artifact broker, its [GDS and DEF](device-carrier/decoder-antenna.artifacts.json), so the array stages start from these bytes on any host.

### Reproduction

Start from the decoder-routed carrier: either build it as above, or fetch its GDS and DEF from the broker as in the section above. `/tmp/exit-lefs` is the carrier LEFs with the bank's exit abstract. The stage takes about twenty seconds, the metal and via decks about three minutes, each antenna deck about a minute, the dummy metal decks seconds, each ratio survey under a minute and the probe from half an hour to three quarters of an hour on a shared worker. The native runs used KLayout 0.30.12 and the decks of the gf180mcuD PDK at `f6eeac7d…`.

```sh
export PYTHONPATH="$PWD"
export CRYO_EARLIER_SELECTION=1
d=flow/shuttle-stream
m=$d/device-carrier/decoder-routes.artifacts.json
parent=/tmp/cryo-decoder-antenna-parent
out=/tmp/cryo-decoder-antenna
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
deck="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc"
mkdir -p "$parent" "$out"
uvx --from klayout-tools==0.9.2 klt artifact get "$m#candidate.gds" --repo 2AMLogic/gf180-cryo-char -o "$parent/candidate.gds"
uvx --from klayout-tools==0.9.2 klt artifact get "$m#candidate.def" --repo 2AMLogic/gf180-cryo-char -o "$parent/candidate.def"
python "$d/decoder_antenna.py" build "$parent/candidate.def" "$parent/candidate.gds" /tmp/exit-lefs "$tech" "$out" > "$out/build.stdout"
python "$d/probe_carrier.py" "$out/candidate.gds" "$out/candidate.def" /tmp/exit-lefs \
    "$out/interfaces.json" --placement-preview
native() {  # input, report, decks
    klayout -b -r "$deck" -rd "input=$1" -rd "report=$2" -rd variant=D -rd run_mode=deep \
        -rd threads=2 -rd "decks=$3"
}
dummy=dummy_metal1,dummy_metal2,dummy_metal3,dummy_metal4,dummy_metal5
native "$out/candidate.gds" "$out/metal-via.lyrdb" metal1,metal2,metal3,metal4,metal5,via1,via2,via3,via4
native "$out/candidate.gds" "$out/antenna.lyrdb" antenna
native "$out/candidate.gds" "$out/dummy.lyrdb" "$dummy"
native "$parent/candidate.gds" "$out/parent-antenna.lyrdb" antenna
native "$parent/candidate.gds" "$out/parent-dummy.lyrdb" "$dummy"
python "$d/read_antenna.py" --contained "$out/antenna.lyrdb" "$out/candidate.gds" "$out/candidate.def" \
    /tmp/exit-lefs "$tech" > "$out/antenna-read.json"
python "$d/antenna_ratios.py" "$out/candidate.gds" --worst 12 > "$out/ratios.json"
python "$d/antenna_ratios.py" "$parent/candidate.gds" --worst 12 > "$out/ratios-parent.json"
python "$d/decoder_antenna.py" record "$out" "$out/interfaces.json" "$out/metal-via.lyrdb" \
    "$out/antenna.lyrdb" "$out/antenna-read.json" "$parent/candidate.gds" "$out/parent-antenna.lyrdb" \
    "$out/dummy.lyrdb" "$out/parent-dummy.lyrdb" "$out/ratios.json" "$out/ratios-parent.json" \
    /tmp/decoder-antenna-record.json --klayout "KLayout 0.30.12" \
    --pdk "gf180mcuD at f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
cmp /tmp/decoder-antenna-record.json "$d/device-carrier/decoder-antenna.json"
```

`build` reads the parent stream before the DEF masks, as the stages before it do, and refuses a mask that changes anywhere but its jumpers, drops and run move or by any other area, a new via or Metal3 or Metal4 shape within one wire spacing of the metal that was there, metal inside a blockage and a stream that differs from its parent beyond the top's route masks. `record` reads the stage directory, not a fetched pair, and refuses a marker on the metal, via, antenna or dummy metal decks, a parent deck that no longer reports what the decoder-routed carrier's record keeps, a reader result for another stream and a survey of another stream or of fewer than ten rules.

`verification/test_decoder_antenna.py` needs no stream: it draws the jumpers, the drops and the run move on a one-cell stand-in, writes and reads back the stream, and requires the record's refusals and the committed record against the tables and both surveys. With `DECODER_ANTENNA_PARENT` set to a directory holding the decoder-routed carrier as `candidate.def` and `candidate.gds`, `CARRIER_LEFS` to the exit LEFs and `PDK_ROOT` set, it also runs `build` on the real parent and requires the recorded GDS and DEF digests. With `DECODER_ANTENNA_STREAM` set to a directory holding the repaired carrier as `candidate.def` and `candidate.gds` and `CARRIER_LEFS` to the exit LEFs, it also runs the probe's command above on that stream in a process of its own through `verification/stream_reads.py`, and requires the stream to be read once and the interface report to be the recorded one.

## Subminimum Metal5 grid fragments on the repaired carrier

The stage after the antenna repair takes six subminimum fragments out of the Metal5 power grid. Its parent is the repaired carrier above, GDS SHA-256 `e729bf65…` and DEF `5942c437…`, and `mesh_islands.py` refuses another. Its GDS is `d44e0430…` and its DEF `0c9836cf…`. [Record](device-carrier/mesh-islands.json)

### Cause

`place_specimens.cut_mesh` clips the Metal5 grid around the placement's macro halos and keeps every remainder of a positive length. Between two neighbouring halos at x = 1,783.96 µm it left 80 DEF units of six horizontal stripes, 0.04 × 5 µm each: three on VDD at y = 3,232.11, 3,307.11 and 3,382.11 µm and three on VSS at y = 3,238.11, 3,313.11 and 3,388.11 µm, each a rectangle at the top level of the stream with its rail as its property. MetalTop's MT.1 asks 0.44 µm and MT.4 0.5625 µm², and the native `metaltop` deck on the parent reports one marker of each on every fragment and nothing else: 6 MT.1 and 6 MT.4. The Metal1–Metal5 and Via1–Via4 decks pass the same stream; the MetalTop rules are a deck of their own, which no stage before this one had run.

### Repair

Nothing is redrawn. The stage reads each stripe off the DEF and takes it out of the DEF and of the stream, each only where it is electrically isolated: the stream holds exactly one rectangle at the stripe's place, on its rail, and no Via4, no other drawn or dummy Metal5 and no label touches it through any cell. All six pass, and the stage refuses a stripe that fails any of these. The repaired DEF is the parent's with the six lines gone and no other byte changed, and the repaired stream the parent's with the six rectangles gone: 0.6 µm² of Metal5 on each rail and 1.2 µm² in all. The stage reads the DEF masks of the parent and of the repaired DEF, requires every layer but Metal5 unchanged and Metal5 shorter by exactly the six, checks the parent's stream against its own DEF and the saved stream against the repaired DEF on every route layer, and requires the two streams to differ in the top's Metal5 and nowhere else.

| Check on the repaired carrier | Result |
|---|---|
| Native MetalTop deck, 4 rules in deep mode | no marker; 6 MT.1 and 6 MT.4 on the parent, each on a fragment the stage removed |
| Native Metal1–Metal5 and Via1–Via4 decks, 52 rules in deep mode | no marker, as on the parent |
| Carrier probe | 582 of 1,638 regular nets connected; 8 VDD and 10 VSS bonds; 9 analog buses; every count equals the parent's |

`record` requires every MT.1 and MT.4 marker of the parent's deck to lie on a fragment the stage removed and each fragment to carry one of each, so the zero on the repaired stream is the fragments' and no other finding is new.

The stage changes nothing the placement writes. `clean_mesh` is the hook for the carrier's next re-placement; `place_specimens.py` does not call it on this chain, where that would change the placement's output and invalidate every parent record after it, and until then the clipper still emits every remainder. Density, the full 763-rule decks and LVS were not run on this stream, and die-level signoff remains open in [issue #91](https://github.com/2AMLogic/gf180-cryo-char/issues/91).

The repaired carrier is in the KLT artifact broker, its [GDS and DEF](device-carrier/mesh-islands.artifacts.json), so the stages after it start from these bytes on any host. The array trial below measured on the antenna-repaired carrier, this stage's parent, and installs nothing.

### Reproduction

Start from the antenna-repaired carrier: either build it as above, or fetch its GDS and DEF from the broker as in the section above. `/tmp/exit-lefs` is the carrier LEFs with the bank's exit abstract. The stage takes under a minute, each MetalTop deck about a minute, the metal and via decks a few minutes and the probe from half an hour to three quarters of an hour on a shared worker. The native runs used KLayout 0.30.12 and the decks of the gf180mcuD PDK at `f6eeac7d…`.

```sh
export PYTHONPATH="$PWD"
export CRYO_EARLIER_SELECTION=1
d=flow/shuttle-stream
m=$d/device-carrier/decoder-antenna.artifacts.json
parent=/tmp/cryo-mesh-islands-parent
out=/tmp/cryo-mesh-islands
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
deck="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc"
mkdir -p "$parent" "$out"
uvx --from klayout-tools==0.9.2 klt artifact get "$m#candidate.gds" --repo 2AMLogic/gf180-cryo-char -o "$parent/candidate.gds"
uvx --from klayout-tools==0.9.2 klt artifact get "$m#candidate.def" --repo 2AMLogic/gf180-cryo-char -o "$parent/candidate.def"
python "$d/mesh_islands.py" build "$parent/candidate.def" "$parent/candidate.gds" /tmp/exit-lefs "$tech" "$out" > "$out/build.stdout"
python "$d/probe_carrier.py" "$out/candidate.gds" "$out/candidate.def" /tmp/exit-lefs \
    "$out/interfaces.json" --placement-preview
native() {  # input, report, decks
    klayout -b -r "$deck" -rd "input=$1" -rd "report=$2" -rd variant=D -rd run_mode=deep \
        -rd threads=2 -rd "decks=$3"
}
native "$out/candidate.gds" "$out/metaltop.lyrdb" metaltop
native "$parent/candidate.gds" "$out/parent-metaltop.lyrdb" metaltop
native "$out/candidate.gds" "$out/metal-via.lyrdb" metal1,metal2,metal3,metal4,metal5,via1,via2,via3,via4
python "$d/mesh_islands.py" record "$out" "$parent/candidate.gds" "$out/interfaces.json" "$out/metaltop.lyrdb" \
    "$out/parent-metaltop.lyrdb" "$out/metal-via.lyrdb" /tmp/mesh-islands-record.json \
    --klayout "KLayout 0.30.12" --pdk "gf180mcuD at f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
cmp /tmp/mesh-islands-record.json "$d/device-carrier/mesh-islands.json"
```

`build` reads the parent stream before the DEF masks, as the stages before it do, and refuses a stripe whose shape in the stream is not unique or not isolated, a DEF whose SPECIALNETS section its writer would rewrite, a mask that changes on any layer but Metal5 or beyond the fragments, a parent whose DEF and stream disagree, and a saved stream that differs from the repaired DEF or from its parent beyond the top's Metal5. `record` reads the stage directory, not a fetched pair, and refuses a stream other than its build record's, a probe of another stream or with any count different from the parent's, a marker on the MetalTop or the metal and via decks of the repaired carrier, a parent deck read on another stream or whose MT.1 and MT.4 markers do not each lie on a removed fragment, and a MetalTop report of another rule set.

`verification/test_mesh_islands.py` needs no stream: it exercises the guards on a one-cell stand-in, among them a Via4 and dummy metal in a child cell and a label, rewrites a stand-in DEF with and without a fragment, builds the pair on a stand-in with the DEF reader mocked and reads it back, and requires the record's refusals and the committed record and broker manifest against the antenna-repaired carrier. With `MESH_ISLANDS_PARENT` set to a directory holding the antenna-repaired carrier as `candidate.def` and `candidate.gds`, `CARRIER_LEFS` to the exit LEFs and `PDK_ROOT` set, it also runs `build` on the real parent and requires the recorded GDS and DEF digests.

## The transistor arrays on the installed carrier

The five array stages were the stages [issue #330](https://github.com/2AMLogic/gf180-cryo-char/issues/330) still had open on the carrier: on the committed trial each was cut off at 16 iterations on the placement, with 707 of their 1,040 nets open. None closes on the carrier's floorplan, and no array route was installed on it or stage cut: the five are delivered routed in the block, [below](#the-arrays-as-delivered). `array_trial.py` measures them where the two stages before them now stand, on the repaired carrier above with its 582 fixed nets and the `spec_452` cut. Each stage runs alone on that parent, with the committed trial driver's own input and readback (`trial_route.py`), on the committed trial script and in the image the routing stages pin, on two threads: once to its global route alone (`--global-only`, no net drawn) and once to the detailed router's cap. It installs nothing and runs no native deck, because it changes nothing on the stream. [Record](device-carrier/array-trial.json)

Every array net runs from its array bank, in the specimen row south of the two large MIM specimens, to one contact on the north edge of a selector bank. The record reads the place of each contact from the placement. A bank in the corridor between `spec_454` and `spec_455` is reached through the corridor; the banks of the lower row north of the band keep their contacts on the edge that has the upper row's bank 4 µm above it.

| Stage | Nets | Bank open above | Bank with another bank 4 µm above its contacts | Bank in the corridor |
| --- | ---: | ---: | ---: | ---: |
| Native NMOS array | 120 | 24 | 96 | 0 |
| Thick-oxide NMOS array | 168 | 0 | 117 | 51 |
| Thick-oxide PMOS array | 224 | 100 | 0 | 124 |
| Thin-oxide NMOS array | 240 | 3 | 93 | 144 |
| Thin-oxide PMOS array | 288 | 224 | 0 | 64 |
| All five | 1,040 | 351 | 306 | 383 |

The global router ends four stages in overflow and the fifth with none. The overflow is by metal, and the last column is where the overflow that persisted through its last congestion iterations lies, by the regions the record names: the corridor is the one between `spec_454` and `spec_452`, the channel the one between `spec_453` and `spec_455`, and the strip the one above the band and below the selector banks. [Global routes](device-carrier/array-trial.json)

| Stage | Max H / Max V / total overflow | Metal2 | Metal3 | Metal4 | Metal5 | Persistent overflow, in cells |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| Native NMOS array | 9 / 3 / 1,543 | 228 | 1,046 | 4 | 265 | selector banks 280, strip 1 |
| Thick-oxide NMOS array | 9 / 3 / 1,754 | 181 | 1,377 | 14 | 182 | selector banks 260 |
| Thick-oxide PMOS array | 18 / 1 / 4,257 | 1 | 3,237 | 0 | 1,019 | north of `spec_452` 4, selector banks 3 |
| Thin-oxide NMOS array | 15 / 5 / 3,285 | 263 | 2,495 | 12 | 515 | selector banks 211, north of `spec_452` 90, under `spec_454` 14, corridor 5, under `spec_452` and `spec_453` 5, strip 1, channel 1 |
| Thin-oxide PMOS array | 0 / 0 / 0 | 0 | 0 | 0 | 0 | none |

The global route alone does not separate the stages: it finds a path for every net of the thin-oxide PMOS array, where the committed trial's detailed route left 244 of its 288 open. Where the persistent overflow lies follows where the nets end. The three stages with contacts under another bank keep most of it at the selector banks (280, 260 and 211 cells). The thin-oxide NMOS array, which also has 144 nets on the corridor banks, keeps 90 more north of `spec_452`, between the corridor and `spec_455`; the thick-oxide PMOS array, with 124 there and none under another bank, ends with seven.

The detailed control ran on the native NMOS array, the smallest stage, to the cap the routing stages use. On OpenROAD `26Q3-1510-g6cb3f2b704` on two threads it ended at 64 iterations in 2,279 s with 80 of the 120 nets routed and 40 left open on 267 findings, 212 of them shorts. The committed trial stood at 81 routed and 39 open on 308 findings when it stopped that stage at 16 iterations on the placement, so the cap does not change the outcome. The open nets are 13 of the 21 that end on `sw_bank_22`, 18 of the 48 on `sw_bank_23`, 8 of the 48 on `sw_bank_24` and 1 of the 3 on `sw_bank_25`. The findings lie in the ways north out of the specimen row: 109 west of `spec_454`, where the isolated FETs' 64 routes run, and 68 in the channel between `spec_453` and `spec_455`, with the decoder's escapes in the corridor between; then 32 north of `spec_452`, 28 at the selector banks, 25 south of the band and 5 in the strip above it.

| Check on the native NMOS array alone | Result |
|---|---|
| Global route, no net drawn | 120 of 120 routed; overflow 9 / 3 / 1,543, as the committed trial's 8 / 2 / 1,456 |
| Detailed route to the cap of 64 | 80 of 120 routed, 40 open, 267 findings, 64 iterations, 2,279 s |
| The same stage on the committed trial, 16 iterations on the placement | 81 of 120 routed, 39 open, 308 findings |

The detailed controls of the other four stages are not run: on a shared worker at two threads the smallest took 38 minutes, and the committed trial took 658 to 4,046 s for 16 iterations of each of them on 16 threads. No route is installed, no spec row or bound changes, and nothing is cut.

### Reproduction

Start from the repaired carrier: either build it as above, or fetch its GDS and DEF from the broker. `/tmp/exit-lefs` is the carrier LEFs with the isolated-FET bank's exit abstract. Each global route takes one to three minutes, the detailed control 2,279 s and `record` under a minute. The five global routes were run twice; the record keeps the second run, and the first gave the same inputs, overflow and hot spots.

```sh
export PYTHONPATH="$PWD"
export CRYO_EARLIER_SELECTION=1
d=flow/shuttle-stream
m=$d/device-carrier/decoder-antenna.artifacts.json
parent=/tmp/cryo-array-trial-parent
work=/tmp/cryo-array-trial
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
mkdir -p "$parent" "$work"
uvx --from klayout-tools==0.9.2 klt artifact get "$m#candidate.gds" --repo 2AMLogic/gf180-cryo-char -o "$parent/candidate.gds"
uvx --from klayout-tools==0.9.2 klt artifact get "$m#candidate.def" --repo 2AMLogic/gf180-cryo-char -o "$parent/candidate.def"
for stage in array-nnative array-nthick array-pthick array-nthin array-pthin; do
    python "$d/array_trial.py" stage "$parent/candidate.def" "$stage" "$work/$stage-global" \
        /tmp/exit-lefs "$tech" --threads 2 --global-only
done
python "$d/array_trial.py" stage "$parent/candidate.def" array-nnative "$work/array-nnative" \
    /tmp/exit-lefs "$tech" --threads 2 --iterations 64
python "$d/array_trial.py" record "$parent/candidate.def" "$parent/candidate.gds" "$work" \
    /tmp/exit-lefs "$tech" /tmp/array-trial.json
cmp /tmp/array-trial.json "$d/device-carrier/array-trial.json"
```

`stage` needs Docker and refuses a parent other than the repaired carrier and a directory that is not fresh. `record` reads the run folders, not a fetched pair: it prepares each stage's input again from the parent and refuses a run that read another, a run without its `run.json` and log, two runs of one mode, runs of one stage that were not given the same nets and runs made on more than one OpenROAD build. A run named for the stage is its detailed control and one named `<stage>-global` its global route.

`verification/test_array_trial.py` needs no stream: it reads the places of a contact and the regions off a stand-in floorplan, the record's refusals, and the committed record against the repaired carrier, the committed trial, the exit and decoder-trial records and the placement. With `ARRAY_TRIAL_PARENT` set to a directory holding the repaired carrier as `candidate.def`, `CARRIER_LEFS` to the exit LEFs and `PDK_ROOT` set, it also prepares the five inputs from the real parent and requires the digests the runs read.

## Opening the two perimeter MIM specimens on the installed carrier

The stage after the mesh-island repair opens Metal1 and Metal2 under the two perimeter MIM specimens, `spec_454` and `spec_455`, and measures on the opened carrier the three array stages the operator's ruling of 2026-12-07 names: native NMOS, thick-oxide NMOS and thick-oxide PMOS ([issue #330](https://github.com/2AMLogic/gf180-cryo-char/issues/330), option `open-mims`). Its parent is the repaired carrier above, GDS SHA-256 `d44e0430…` and DEF `0c9836cf…`, and `mim_exits.py` refuses another. That record keeps no antenna and no dummy metal deck, so the stage reads the parent's two as a control and holds the opened carrier's to its own record. [Record](device-carrier/mim-exits-carrier.json)

On the committed floorplan no array stage closes, because the two specimens close every way north on all five metals ([above](#the-transistor-arrays-on-the-installed-carrier)). The stage drops their dummy Metal1 and Metal2 inside their outlines: 507,296,000,000 and 503,257,000,000 nm² of Metal1 and 513,240,000,000 and 504,233,000,000 nm² of Metal2, 1,010,553,000,000 and 1,017,473,000,000 nm² in all, about 5 % of the die on each. It removes the 64 Metal1 and 61 Metal2 keepouts their clearance cast, so the DEF carries 6,130 blockages where its parent carries 6,255, and changes nothing else in it: its 582 fixed nets of 1,638 are the parent's. Read back, the saved stream differs from its parent in `mim_454__density_fill` and `mim_455__density_fill` on Metal1 and Metal2 only, among 1,496 cells, and the stage refuses any other difference, a moved instance or a changed label. Nothing of the capacitor is drawn on either layer: the MIM is a Metal4 bottom plate under a FuseTop top plate reached on Metal5, and the option-B deck restricts the via below the bottom plate alone (`MIMTM.10`). `abstracts` opens the carrier's `mim.lef` in place, so that Metal1, Via1 and Metal2 stop obstructing the two specimens, `mim_454_kelvin` and `mim_455_kelvin`; the abstract is then `995dc042…`, and the other two capacitors' abstracts are unchanged.

| Check on the opened carrier | Result |
|---|---|
| Carrier probe | 582 of 1,638 regular nets connected; every other count equals the repaired carrier's |
| Native Metal1–Metal5 and Via1–Via4 decks, 52 rules in deep mode | no marker |
| Native antenna deck, 24 rules | no marker, as on the repaired carrier |
| Native dummy metal decks, 15 rules in deep mode | no marker, as on the repaired carrier |

Drawn and dummy metal over the die falls from 26.24 % to 21.23 % on Metal1 and from 23.80 % to 18.75 % on Metal2. Both densities are for the routes and the die fill to close, and the density and MIM reviews the ruling requires have not been made. MetalTop, density and the full 763-rule decks and LVS were not run on this stream, and die-level signoff remains open in [issue #91](https://github.com/2AMLogic/gf180-cryo-char/issues/91).

### The three ruled stages on the opened carrier

Each of the three stages ran alone on the opened carrier with the committed array trial's own input, script and readback (`array_trial.py`), on OpenROAD `26Q3-1510-g6cb3f2b704` on two threads: once to its global route alone and once to the detailed router's cap of 64, and, since each detailed route left nets open, once more on the state it ended on with its routed nets fixed. The nets end where the [committed array trial](device-carrier/array-trial.json) reads them: under another bank where a bank stands 4 µm above the contacts, or on a bank in the corridor between `spec_454` and `spec_455`.

| Stage | Nets | Ends: open / under another bank / corridor | Global overflow H / V / total | Detailed route, alone | Open, by selector bank | Router findings | Where the findings lie | Iterations | Wall time |
| --- | ---: | --- | --- | --- | --- | ---: | --- | ---: | ---: |
| Native NMOS array | 120 | 24 / 96 / 0 | 7 / 3 / 2,079 | 105 routed, 15 open | `sw_bank_23` 8, `sw_bank_24` 7 | 22 | selector banks 22 | 64 | 538 s |
| Thick-oxide NMOS array | 168 | 0 / 117 / 51 | 13 / 3 / 914 | 157 routed, 11 open | `sw_bank_16` 2, `sw_bank_17` 6, `sw_bank_18` 3 | 24 | selector banks 20, south of the MIM band 4 | 64 | 1,266 s |
| Thick-oxide PMOS array | 224 | 100 / 0 / 124 | 19 / 1 / 1,816 | 214 routed, 10 open | `sw_bank_19` 9, `sw_bank_21` 1 | 26 | north of `spec_452`, to `spec_455` 26 | 64 | 1,926 s |

| Second pass, the routed nets fixed | Nets | Fixed before | Routed | Open | Router findings | Global overflow H / V / total | Iterations | Wall time |
| --- | ---: | ---: | ---: | ---: | --- | --- | ---: | ---: |
| Native NMOS array | 15 | 687 | 0 | 15 | 29, all Metal2 shorts at the selector banks | 2 / 0 / 155 | 62 | 482 s |
| Thick-oxide NMOS array | 11 | 739 | 0 | 11 | 24, as the first pass | none | 63 | 485 s |
| Thick-oxide PMOS array | 10 | 796 | 0 | 10 | 48: 32 shorts and 16 spacings, 42 of them north of `spec_452` | none | 64 | 1,786 s |

The exits are used, and they clear the ways north. Of the native array's 105 routed nets 95 cross `spec_455` on Metal2 and 68 on Metal1, 94.2 mm and 11.3 mm of wire, and 14 cross `spec_454` on Metal2, 12.9 mm; of the thick-oxide NMOS array's 157, 123 cross `spec_454` on Metal2, 103.0 mm; of the thick-oxide PMOS array's 214, 155 cross `spec_455` on Metal2, 133.0 mm, and 149 on Metal1, 11.7 mm. On the parent the native array's detailed control left 40 open on 267 findings, 109 of them west of `spec_454` and 68 in the channel between `spec_453` and `spec_455` ([above](#the-transistor-arrays-on-the-installed-carrier)); on the opened carrier the stage has no finding in either region.

None of the stages closes, and a second pass closes no net the first left open. What remains sits where the decoder's routes, fixed before the arrays, already run. The decoder drew the 32 member-enable nets on Metal2 along the banks' north edges, where the array nets' contacts are too. Each member enable connects the controller to 21–26 of the 29 selector banks.

- **Native NMOS array.** All 22 findings lie on the north contact rows of `sw_bank_23` and `sw_bank_24`, between y = 4,554.20 and 4,555.74 µm, 21 on Metal2 and one on Metal3. Five short against `member_enable[11]` and `member_enable_b[13]`; the others against the obstructions beside the rows. Each of the two banks has another 4 µm above it, `sw_bank_08` over `sw_bank_23` and `sw_bank_05` over `sw_bank_24`.
- **Thick-oxide NMOS array.** 20 of the 24 findings lie on the north contact rows of `sw_bank_17` and `sw_bank_18`, under `sw_bank_20` and `sw_bank_25`, and name `member_enable[7]`, `member_enable_b[4]` and `member_enable_b[13]` on the first bank and `member_enable_b[9]` and `member_enable_b[14]` on the second. The other four are Metal2 shorts of `F1_256` and `F3_256` against `dut_array_nthick` itself, at y = 3,226 µm inside the array bank; both nets end on `sw_bank_16` in the corridor.
- **Thick-oxide PMOS array.** 24 of the 26 findings lie on the north edge of `sw_bank_19`, the top bank of the corridor column, between y = 4,453.54 and 4,457.18 µm where the MIM band ends at 4,459.8 µm, and name `member_enable_b[3]`, `[4]`, `[5]`, `[7]` and `[10]`. One is a Metal1 short of `F3_319` inside `sw_bank_19` and one a Metal4 short of `F3_348` with `VSS` inside `sw_bank_21`.

This differs from the operator's trial of 2026-12-05, which left 0, 0 and 2 nets open with Metal1 and Metal2 opened. That trial ran on the revised placement before either stage before it was routed, chained, with the exits simulated by editing the blockages and the LEF; this one runs on the installed carrier, each stage alone, with the 582 fixed nets of the isolated-FET and decoder stages and their metal blocked. The limit has moved from the two specimens to the selector banks' north edges, which the exits do not touch.

No route is installed, no spec row or bound changes, and nothing is cut. The opened carrier is in the KLT artifact broker, its [GDS and DEF](device-carrier/mim-exits.artifacts.json).

### Reproduction

Start from the repaired carrier: either build it as above, or fetch its GDS and DEF from the broker as in the section above. `/tmp/exit-lefs` is the carrier LEFs with the isolated-FET bank's exit abstract and the committed `mim.lef`; `abstracts` opens a copy, since `open` refuses anything but the committed abstract. The stage takes about twenty seconds, the native runs about eight minutes in all on two threads, the probe about half an hour, each global route under a minute, the detailed routes 1,926 s, 1,266 s and 538 s and the second passes 1,786 s, 485 s and 482 s, on a shared worker. The native runs used KLayout 0.30.12 and the decks of the gf180mcuD PDK at `f6eeac7d…`.

```sh
export PYTHONPATH="$PWD"
export CRYO_EARLIER_SELECTION=1
d=flow/shuttle-stream
m=$d/device-carrier/mesh-islands.artifacts.json
parent=/tmp/cryo-mim-exits-parent
out=/tmp/cryo-mim-exits
work=/tmp/cryo-mim-exits-work
lefs=/tmp/mim-lefs
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
deck="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc"
mkdir -p "$parent" "$out" "$work"
cp -r /tmp/exit-lefs "$lefs"
uvx --from klayout-tools==0.9.2 klt artifact get "$m#candidate.gds" --repo 2AMLogic/gf180-cryo-char -o "$parent/candidate.gds"
uvx --from klayout-tools==0.9.2 klt artifact get "$m#candidate.def" --repo 2AMLogic/gf180-cryo-char -o "$parent/candidate.def"
python "$d/mim_exits.py" open "$parent/candidate.def" "$parent/candidate.gds" /tmp/exit-lefs "$out" > "$out/open.stdout"
cmp "$out/open.stdout" <(python -c "import json,sys; print(json.dumps(json.load(open(sys.argv[1])), indent=2))" "$out/build.json")
python "$d/mim_exits.py" abstracts "$lefs" --record "$out/build.json"
python "$d/probe_carrier.py" "$out/candidate.gds" "$out/candidate.def" "$lefs" "$out/interfaces.json" --placement-preview
native() {  # input, report, decks
  klayout -b -r "$deck" -rd "input=$1" -rd "report=$2" -rd variant=D -rd run_mode=deep \
      -rd threads=2 -rd "decks=$3"
}
dummy=dummy_metal1,dummy_metal2,dummy_metal3,dummy_metal4,dummy_metal5
native "$out/candidate.gds" "$out/metal-via.lyrdb" metal1,metal2,metal3,metal4,metal5,via1,via2,via3,via4
native "$out/candidate.gds" "$out/antenna.lyrdb" antenna
native "$out/candidate.gds" "$out/dummy.lyrdb" "$dummy"
native "$parent/candidate.gds" "$out/parent-antenna.lyrdb" antenna
native "$parent/candidate.gds" "$out/parent-dummy.lyrdb" "$dummy"
for stage in array-nnative array-nthick array-pthick; do
    python "$d/mim_exits.py" stage "$out/candidate.def" "$stage" "$work/$stage-global" "$lefs" "$tech" \
        --opened "$out/build.json" --global-only
    python "$d/mim_exits.py" stage "$out/candidate.def" "$stage" "$work/$stage" "$lefs" "$tech" \
        --opened "$out/build.json"
    python "$d/mim_exits.py" stage "$out/candidate.def" "$stage" "$work/$stage-again" "$lefs" "$tech" \
        --opened "$out/build.json" --again "$work/$stage"
done
record_mim_exits() (
    cd "$1" || exit
    export PYTHONPATH="$PWD"
    python flow/shuttle-stream/mim_exits.py record \
        "$out" "$out/interfaces.json" "$out/metal-via.lyrdb" "$out/antenna.lyrdb" \
        "$parent/candidate.gds" "$out/parent-antenna.lyrdb" "$out/dummy.lyrdb" "$out/parent-dummy.lyrdb" \
        "$lefs" "$tech" "$work" "$2" array-nnative array-nthick array-pthick \
        --klayout "KLayout 0.30.12" --pdk "gf180mcuD at f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
)
record_mim_exits "$PWD" /tmp/mim-exits-record.json
```

`stage` needs Docker, refuses a parent other than the opened carrier and uses a fresh directory for each run. It reads the carrier LEFs from a private copy, mounted read-only for OpenROAD, and publishes successful metadata after readback. A second pass requires a detailed run and writes its starting DEF beside the run it follows, as `<stage>-after.def`. `record` rebuilds that state, verifies each router input, checks the modes and requires the same OpenROAD build across the runs.

#### Compare a fresh measurement

The committed record retains the exit driver's digest and all nine measured wall times. For a comparison against a fresh run, exclude the exit-driver digest and the `runtime_s` fields from the three global, three first-pass detailed and three second-pass rows. The comparison still checks the carrier, the other driver and script digests, the router inputs and the routing results.

```sh
compare_fields='del(.array_trial.exit_driver_sha256)
    | (.array_trial.stages[][], .array_trial.second_passes[]) |= del(.runtime_s)'
jq -S "$compare_fields" "$d/device-carrier/mim-exits-carrier.json" > "$work/committed-results.json" &&
jq -S "$compare_fields" /tmp/mim-exits-record.json > "$work/fresh-results.json" &&
diff -u "$work/committed-results.json" "$work/fresh-results.json"
```

#### Rebuild the historical JSON from the original runs

With the original build, reports, opened LEFs and nine saved run folders, use the producer from revision `f7fd6fcc198d69f3eed69b77f293e9af7d08b0e0`. Its copy of `mim_exits.py` has the digest in the committed record and reads the original metadata format. In the same shell, point `parent`, `out`, `work`, `lefs` and `tech` at the original inputs and runs using absolute paths. Then use the `record_mim_exits` function defined above with that checkout. The byte comparison includes the original timings and producer digest.

```sh
producer=/tmp/cryo-mim-exits-producer
git worktree add --detach "$producer" f7fd6fcc198d69f3eed69b77f293e9af7d08b0e0 &&
record_mim_exits "$producer" /tmp/mim-exits-historical.json &&
cmp /tmp/mim-exits-historical.json "$d/device-carrier/mim-exits-carrier.json"
```

`verification/test_mim_exits.py` needs no stream: it reads the keepouts the specimens' dummy casts off a stand-in carrier, the opened abstract, the wire a route draws inside a specimen, the record's refusals and the committed record against the repaired carrier and the committed array trial. With `MIM_EXITS_PARENT` set to a directory holding the repaired carrier as `candidate.def` and `candidate.gds`, `CARRIER_LEFS` to the carrier LEFs with the committed `mim.lef` and `PDK_ROOT` set, it also runs `open` on the real parent and requires the recorded GDS and DEF digests, the abstract and the three router inputs.

## The three ruled stages with the decoder's member enables

On the opened carrier each ruled stage leaves nets open where the decoder's member enables run ([above](#the-three-ruled-stages-on-the-opened-carrier)). Each of the 32 member-enable nets connects the controller to 21–26 of the 29 selector banks. The decoder drew their trunks on Metal2 and Metal3 along those banks' north contact rows and in the 4 µm above them, where the upper row keeps its own decoder controls. The nets the exits leave open are the ones these trunks enclose. `array_members.py` therefore routes each ruled stage on the opened carrier with every member enable ripped up and routed in the same run: the committed array trial's own input, script and readback (`array_trial.py`), with the 32 nets among those it opens, on OpenROAD `26Q3-1510-g6cb3f2b704` on two threads. It installs nothing and runs no native deck, because it changes nothing on the stream. [Record](device-carrier/array-members.json)

The native NMOS array runs from the opened carrier, and each of the other two from the state that run ended on, with the member enables ripped up again. Each ran once.

| Run | Follows | Array nets | Member enables | Fixed before | Routed | Open | Router findings | Iterations | Wall time |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Native NMOS array | the opened carrier | 120 | 32 | 550 | 152 | 0 | 0 | 9 | 644 s |
| Thick-oxide NMOS array | the native array | 168 | 32 | 670 | 198 | 2 | 4 | 62 | 2,029 s |
| Thick-oxide PMOS array | the native array | 224 | 32 | 670 | 256 | 0 | 0 | 39 | 1,089 s |

The native array closes where the stage alone left 15 nets open on 22 findings and a second pass none, and the thick-oxide PMOS array where it left 10 on 26; in each all 32 member enables close with it. The thick-oxide NMOS array closes 166 of its 168 nets and all 32 member enables, where the stage alone left 11 open on 24. Its two, `F1_256` and `F3_256`, are not a member enable's doing: each shorts `dut_array_nthick` itself, at x = 1,674.89 and 1,679.89 µm between y = 3,226.02 and 3,227.02 µm, and the stage alone names both against the same instance at the same two places. Their pins are 1 µm squares on Metal2 that the bank's abstract encloses in a 0.1 µm ring of its own Metal2 obstruction, and the router enters each from the west, through the ring; `F2_256` between them, ringed the same way, closes through a Via1 on Metal1 under its pin. Every global route ends in overflow, 6,062, 5,103 and 6,026 cells, mostly Metal3 at the selector banks, as the stages alone do (2,079, 914 and 1,816); the detailed router reports nothing on a closed run.

Routed with an array, the member enables leave the banks for the opened specimens. As the decoder drew them they hold 47,618 µm of Metal2 and 34,218 µm of Metal3 over the selector banks, 1,763 µm of Metal1 and 149 µm of Metal2 under `spec_454` and nothing under `spec_455`. Routed with the native array they hold 30,585 and 20,655 µm over the banks, and under `spec_454` 17,979 µm of Metal1 and 12,937 µm of Metal2 and under `spec_455` 24,144 and 2,959 µm; their wire falls from 311.5 mm to 263.2 mm.

Not measured here: the thick-oxide PMOS array after the thick-oxide NMOS array, or the reverse, and any native deck on a stream that carries these routes. The member enables are the decoder's, routed again: the decoder-routed carrier carries no antenna marker, and its repair left three other decoder nets under the limit of 400 by little ([record](device-carrier/decoder-antenna.json)), so the routing stage holds the member enables to the antenna deck with the arrays. The two pins of `dut_array_nthick` are the array bank's to open.

### Reproduction

Start from the opened carrier: fetch its DEF from the broker as in the section above. `/tmp/exit-lefs` is the carrier LEFs with the isolated-FET bank's exit abstract and the committed `mim.lef`, as there, and `abstracts` opens a copy. The three runs took 644 s, 2,029 s and 1,089 s on a shared worker at two threads, each with other runs beside it, and `record` under ten seconds.

```sh
export PYTHONPATH="$PWD"
export CRYO_EARLIER_SELECTION=1
d=flow/shuttle-stream
m=$d/device-carrier/mim-exits.artifacts.json
parent=/tmp/cryo-array-members-parent
work=/tmp/cryo-array-members
lefs=/tmp/mim-lefs
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
mkdir -p "$parent" "$work"
cp -r /tmp/exit-lefs "$lefs"
python "$d/mim_exits.py" abstracts "$lefs"
uvx --from klayout-tools==0.9.2 klt artifact get "$m#candidate.def" --repo 2AMLogic/gf180-cryo-char -o "$parent/candidate.def"
python "$d/array_members.py" stage "$parent/candidate.def" array-nnative "$work/array-nnative" "$lefs" "$tech"
python "$d/array_members.py" stage "$parent/candidate.def" array-nthick "$work/array-nthick" "$lefs" "$tech" --after "$work/array-nnative"
python "$d/array_members.py" stage "$parent/candidate.def" array-pthick "$work/array-pthick" "$lefs" "$tech" --after "$work/array-nnative"
python "$d/array_members.py" record "$parent/candidate.def" "$work" "$lefs" "$tech" /tmp/array-members.json
```

`stage` needs Docker and refuses a parent other than the opened carrier and a directory that is not fresh. It writes the starting DEF as `start.def` beside the router input. With `--after`, that state comes from the previous run's readback. `stage` mounts its private LEF snapshot read-only for OpenROAD and saves the SHA-256 of every `.lef` in that snapshot in `run.json` after readback. `record` requires a first-pass folder for every requested stage, rebuilds each starting DEF from the run it follows and verifies the saved LEF digests against the supplied LEFs. A second pass must follow the first pass of its own stage.

The committed record preserves the original measurements from `adc5d06c86ec3917dbc290f304f291c6230ccbfc`. Those runs saved digests for `mim.lef` and `dut_isofet_bank.lef`. To rebuild with the current driver, run the stages again to capture the full LEF digests. The comparison below checks the shared evidence, including the original two LEF digests, router inputs and results.

```sh
compare_fields='del(.member_driver_sha256)
  | .lef_sha256 |= { "mim.lef": .["mim.lef"], "dut_isofet_bank.lef": .["dut_isofet_bank.lef"] }
  | (.stages[]) |= del(.runtime_s)'
jq -S "$compare_fields" "$d/device-carrier/array-members.json" > "$work/committed.json" &&
jq -S "$compare_fields" /tmp/array-members.json > "$work/fresh.json" &&
diff -u "$work/committed.json" "$work/fresh.json"
```

`verification/test_array_members.py` needs no stream: it reads the member enables off a stand-in carrier, the rip, the nets a run carries, a member enable's wire by region and the committed record against the opened carrier and the committed drivers. With `ARRAY_MEMBERS_PARENT` set to a directory holding the opened carrier as `candidate.def`, `CARRIER_LEFS` to the opened LEFs and `PDK_ROOT` set, it also prepares the inputs the runs read from the real carrier and requires the first one's digest.

## The arrays as delivered

The three records above stand as the measurement of what stops the five array stages on the carrier: its two perimeter MIM specimens, which close every way north, and then the selector banks' north contact rows, where the decoder's member enables run. No array route was installed on the carrier and no stage was cut.

The stages are delivered in `cryo_char_block` v2, the 45-macro block of 3,048 × 1,700 µm that `layout/block/build_v2.py` builds and routes (PR #431, [block README](../../layout/block/README.md#status)). It places all five array banks and both perimeter MIM specimens on a plan of its own and routes its 1,412 nets in one OpenROAD run in two passes: the two supplies and the four MIM force nets on Metal1 to Metal5, and every other net on Metal1 to Metal4 under a blockage of the whole die on Metal5. The build refuses a route that leaves a net open or a TritonRoute finding, so it keeps no count beyond that refusal.

The v2 DEF connects the same 1,040 array nets the records above measure, 120, 168, 224, 240 and 288 to each bank, each from its array bank to the selector bank of its address. On the filled stream the Spot pool checked, record `20261215-012301-a403b5e-cryo-char-block-v2-a5` on GDS `472d9476…`, DRC, density and antenna report nothing, and the compare matches with a conductor of the layout for every one of the 1,040. `verification/test_block_v2.py` holds the DEF to those nets, stage for stage, and every passing record of the delivered bundle to a conductor for each.

The cut record proposed for the five stages (PR #428) was closed unmerged when v2 delivered them.

## Dummy metal clearance on the carrier that ships

The stage measures the carrier that ships, the stream of the MIM-exit stage above with GDS SHA-256 `bea4d28c…` (its parent was the mesh-island repair, `d44e0430…`), the head of the committed chain: `array-members.json` takes it as its parent and makes no stream, against the five native dummy metal decks and clears the dummy metal of every fill master around drawn wiring at every placement of it. [Record](device-carrier/trim-carrier-dummy.json)

The 1,185 dummy-to-drawn spacing findings of [issue #288](https://github.com/2AMLogic/gf180-cryo-char/issues/288) were counted on the 45-macro carrier at `c9356d2`, which no longer exists. Taken again on the stream that ships, the census is empty: the deck declares fifteen categories, three per metal, and reports no marker on any of them.

| Deck rule on the carrier that ships, GDS SHA-256 `bea4d28c…` | Metal1 | Metal2 | Metal3 | Metal4 | Metal5 |
|---|---:|---:|---:|---:|---:|
| `DM.n.3`, dummy metal to drawn metal of its layer, 2 µm | 0 | 0 | 0 | 0 | 0 |
| `DM.n.2b`, dummy metal line space, 0.98 µm | 0 | 0 | 0 | 0 | 0 |
| `DM.n.8`, dummy metal to FuseTop, POLYFUSE, FUSEWINDOW_D, PMNDMY, MTPMK and OTP_MK, 6 µm | 0 | 0 | 0 | 0 | 0 |

`trim_carrier_dummy.py` finds 39 cells under `chip_top` that hold dummy metal, each a `*__density_fill` master placed once: the fill under `ro_bank`, the two interior MIM specimens (`mim_452`, `mim_453`), the meander-via, MOS-capacitor, poly-resistor and area-diode banks with dummy on all five layers, the 29 selector banks and the isolated-FET bank with dummy on Metal1, Metal4 and Metal5, and the two perimeter MIM specimens (`mim_454`, `mim_455`), which the MIM-exit stage cleared of their Metal1 and Metal2 dummy and which keep Metal3, Metal4 and Metal5. No placement is turned or mirrored, and no drawn metal lies within 2 µm of any of their dummy. The trim removes nothing, so the stage saves the parent's own bytes: the stream is `bea4d28c…` before and after, and the deck replayed on the saved output reports the same fifteen empty categories.

The cut is `landing.trim_shared`, which extends the window mechanism the structure families trim through: `landing.placements` finds every transform of a shared master below the top cell, one per array element and at any Manhattan angle or mirror, and `trim_shared` cuts the master once by the union of the clearances its placements need. A dummy shape goes when drawn metal lies less than `DUMMY_SPACE_UM` from it at any placement, the distance `DM.n.3` measures, and what the cut leaves under `sturdy`'s minimums goes whole. The earlier `landing.trim` takes one keepout for a fill cell at the top cell's origin, and a cut made for one instance of a reused master alone fouls the wiring at another. `build` refuses another parent than the committed one and reads the saved stream back against its parent: no cell, layer table, instance, label or layer may differ beyond the dummy the record names, and a changed layer may only have lost the recorded area. `record` refuses a deck of another rule count and a marker on the saved stream. The readback also compares the database unit, every instance's whole placement (array vectors and counts included) and every label's whole transform, size and alignment. Dummy metal that the top cell owns is cut at the identity transform.

The record keeps the foundry deck results under `foundry_deck` and the wafer.space precheck apart under `wafer_space_precheck`, which this stage does not run: that status belongs to the shared die of `gf180-ws-run3`.

| Check on the carrier that ships | Result |
|---|---|
| Native dummy metal decks, 15 rules in deep mode, parent | no marker |
| Native dummy metal decks, 15 rules in deep mode, saved output | no marker, as on the parent |
| Fill masters and their placements | 39, each placed once, none turned or mirrored |
| Dummy metal removed | 0 nm² on each of Metal1 to Metal5 |
| Saved stream against its parent | the same bytes, `bea4d28c…` |

### Reproduction

Start from the carrier that ships: either build it as above, or fetch its GDS from the broker as in the section above. `build` takes a few seconds and `record` about twenty, most of it the two native runs. The native runs used KLayout 0.30.12 and the decks of the gf180mcuD PDK at `f6eeac7d…`.

```sh
export PYTHONPATH="$PWD"
d=flow/shuttle-stream
m=$d/device-carrier/mim-exits.artifacts.json
parent=/tmp/cryo-trim-dummy-parent
out=/tmp/cryo-trim-dummy
deck="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc"
mkdir -p "$parent" "$out"
uvx --from klayout-tools==0.9.2 klt artifact get "$m#candidate.gds" --repo 2AMLogic/gf180-cryo-char -o "$parent/candidate.gds"
python "$d/trim_carrier_dummy.py" build "$parent/candidate.gds" "$out" > "$out/build.stdout"
python "$d/trim_carrier_dummy.py" record "$out" "$parent/candidate.gds" \
    /tmp/trim-carrier-dummy.json --deck "$deck" --klayout "KLayout 0.30.12" \
    --pdk "gf180mcuD at f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
cmp /tmp/trim-carrier-dummy.json "$d/device-carrier/trim-carrier-dummy.json"
```

`build` leaves nothing in the stage directory but `candidate.gds` and `build.json`. `record` reads the stage directory and runs the five native dummy metal decks itself, on a digest-verified copy of the parent and of the saved stream: it takes no report from the caller, so a stale report or one made from another stream cannot be recorded under a stream's digest. It refuses a stage directory that holds other streams than its build record, a deck that leaves no report or alters its input, and a marker on the saved stream.

`verification/test_trim_carrier_dummy.py` needs no stream: it places one fill master as a turned two-element array and once mirrored, fouls different tiles at the two array elements and the Metal2 slab at the first, and requires the clearance to hold at every placement once the saved layout is reopened while a cut for one placement alone leaves the other fouled. It also requires a clean parent to keep its own bytes, the readback's refusal of a moved or resized array, a turned label and a changed database unit, the record's refusals (a dirty stream under a stale clean report, a swapped report) and the committed record against the carrier that ships, and requires that no committed record under `flow/` makes a newer stream from the pinned one, so the test fails when a later stage lands and the pin goes stale. With `TRIM_DUMMY_PARENT` set to a directory holding that carrier as `candidate.gds`, it also runs `build` on the real parent and requires the record's every field.

## Per-terminal readback of the isolated FETs on the repaired carrier

The carrier probe counts the signals that are one conductor and names the first five that are open. It does not say which terminal of which isolated FET reached which selector pin. `isofet_readback.py` reads that list off the saved GDS with the probe's own trace: `probe_carrier.trace` places the carrier, extracts its metal and follows every declared signal, and `probe` and the readback both report from what it returns. No route is drawn, no instance moves and no deck is run. The carrier is the antenna-repaired one, GDS SHA-256 `e729bf65…` and DEF `5942c437…`, whose probe record counts 582 of 1,638. [Record](device-carrier/isofet-readback.json)

Each of the sixteen devices, codes 401 to 416, has four nets: pair 1 its drain, 2 its gate, 3 its source and 4 its body, each declared from `dut_isofet_bank` to the pin of the selector bank that addresses its code, `sw_bank_25` for 401 to 415 and `sw_bank_26` for 416. The readback lists the code, the terminal, the net, the bank pin and the selector pin of each of the 64 paths, and counts a DUT complete when its four paths are each one conductor.

| Check on the unfaulted carrier | Result |
|---|---|
| Signals one conductor, counted as the carrier probe counts them | 582 of 1,638, the count `decoder-antenna.json` keeps |
| Isolated-FET paths one conductor from the bank pin to their selector pin | 64 of 64 |
| Complete four-terminal DUTs | 16 of 16; no gap to name |

### The open branch

The fault control follows `route_faults.py`. `open` takes one rectangle out of the top cell of a copy: 0.56 × 0.8 µm of Metal2 at x = 446.04 to 446.60 µm and y = 3,912.88 to 3,913.68 µm, on the 1.13 mm Metal2 trunk of `F1_401`, the drain of specimen 401, which runs alone at x = 446.32 µm from y = 3,346.0 to 4,480.6 µm west of every specimen. The cut lies at the middle of that run. `open` refuses a box that touches another conductor of its layer through any cell, one that is not one straight wire of one width, one over a via and one that is not on a wire of the top cell, and rewrites only the wire's own shapes, so the copy differs from the carrier by the 0.224 µm² it removes.

| Check on the copy with the branch open | Result |
|---|---|
| Signals one conductor | 581 of 1,638, one fewer than the carrier |
| The terminal the readback names as lost | `401 D F1_401`, from `dut_isofet_bank.F1_401` to `sw_bank_25.F1_401` |
| Every other isolated-FET path | 63 of 63 still one conductor; 15 of 16 DUTs complete, 401 alone incomplete |

The copy is not kept: the record holds its digest, `30010d9c…`, and what the readback showed on it. `record` refuses a carrier other than the committed antenna-repaired one, a readback that counts other signals than its probe record, and a copy that loses any net but `F1_401` or loses it without a signal. No route is installed and no saved stream changes. MetalTop, density and the full 763-rule decks and LVS were not run here, and die-level signoff remains open in [issue #91](https://github.com/2AMLogic/gf180-cryo-char/issues/91).

### Reproduction

Start from the antenna-repaired carrier: either build it as in the antenna-repair section above, or fetch its GDS and DEF from the broker as that section does. `/tmp/exit-lefs` is the carrier LEFs with the bank's exit abstract. The cut takes under a minute and each readback about five minutes, so `record` takes about ten. On 2026-12-07 the record was written from the broker's copy on a cloud worker, and the test module's replay on the same pair reproduced it.

```sh
export PYTHONPATH="$PWD"
export CRYO_EARLIER_SELECTION=1
d=flow/shuttle-stream
m=$d/device-carrier/decoder-antenna.artifacts.json
parent=/tmp/cryo-isofet-readback-parent
mkdir -p "$parent"
uvx --from klayout-tools==0.9.2 klt artifact get "$m#candidate.gds" --repo 2AMLogic/gf180-cryo-char -o "$parent/candidate.gds"
uvx --from klayout-tools==0.9.2 klt artifact get "$m#candidate.def" --repo 2AMLogic/gf180-cryo-char -o "$parent/candidate.def"
python "$d/isofet_readback.py" record "$parent/candidate.gds" "$parent/candidate.def" /tmp/exit-lefs /tmp/isofet-readback.json
cmp /tmp/isofet-readback.json "$d/device-carrier/isofet-readback.json"
```

To write the copy alone for a deck or a probe, run `python "$d/isofet_readback.py" open "$parent/candidate.gds" /tmp/open-isofet-401-drain.gds`. The standalone `open` command requires the parent GDS SHA-256 recorded in `device-carrier/isofet-readback.json`, where the readback verified that the cut opened `F1_401`. The `readback` command takes the same four arguments as `record` and writes the `intact` half. For all three commands, use an output file distinct from each GDS or DEF input, including through symbolic links and hard links.

`verification/test_isofet_readback.py` needs no stream: it reads the 64 paths and the counts off the declaration the interface addresses, an open terminal among them by its code and the DUTs left complete, cuts one wire on a one-cell stand-in and requires the four refusals, and runs `record` on two stand-in readbacks and requires its refusals. It also requires the committed record against the antenna-repaired carrier's record, the interface and the committed route archive. With `ISOFET_READBACK_PARENT` set to a directory holding the antenna-repaired carrier as `candidate.def` and `candidate.gds` and `CARRIER_LEFS` to the exit LEFs, it also runs `record` on the real carrier and requires the committed record.
