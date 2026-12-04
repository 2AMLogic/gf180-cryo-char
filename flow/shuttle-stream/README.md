# Cryo controller and four MIM specimens in the configured shuttle frame

This integration replaces the diagnostic core and its two SRAMs with the routed cryo controller, four GF180D MIM specimens (addresses 452–455), 257 pad-control tie cells and 47 well taps. It uses the nine-analog-pad frame from PR #43 and the pad-to-core power routes from PR #48. It preserves the 1,140 I/O and filler placements, seal, five identification marks and all 74 package terminals in the 3,932 × 5,122 µm outline.

## Rebuild and inspect the unfilled GDS

Run `flow/padframe-power/replay.sh /path/to/power`. Supply the printed `run.*` directory to the stream builder. The optional third argument is a local copy of the configured frame GDS. Without it, the builder fetches the pinned frame from the KLT artifact broker.

```sh
flow/shuttle-stream/replay.sh /path/to/power/run.XXXXXXXX /path/to/output
```

The builder checks the source digests, places the GDS masters, and maps the routed DEF to physical metal and cut layers. A round-trip polygon comparison rejects geometry that changes on the 1 nm stream grid. A GDS master is placed only when its outline spans exactly the LEF `SIZE` the router reserved for its DEF master, so the `mim_45N_kelvin` to `mim_45N` substitution cannot hide a resized macro, and any carrier instance that is an array or carries magnification is rejected. A fresh read of the saved file compares the 25 complete master hierarchies, including geometry and instance properties, to the respective source GDS files. It also rejects a carrier top cell that draws on anything but the copied `0/0` and `81/10` and the routing layers the DEF replaces: the configured frame's top cell carries the replaced core's rails, straps and 74 terminal pin boxes on `34/0`, `36/0`, `42/0`, `46/0` and `81/0`, which the stream drops because the routed DEF supplies that metal instead. The replay checks the final stream SHA-256 and the per-layer route measurements against `reference.json`.

The evidence archive contains the saved GDS, both net-probe reports, the probe script and instructions for repeating the rail-bridge fault. Its positive run resolved 91,036 named probes, all 16 digital connections and all 18 supply bonds. A 0.6 µm-wide Metal4 bridge joined the two supply components and the same verifier rejected that stream.

The four MIM cells are placed. Switched Kelvin wiring, the remaining characterization structures and oscillators, pad/ESD qualification, full-die LVS and official shuttle acceptance remain open under issue #4. The stream serves as an integration candidate for those checks.

Fetch the review archive with the project KLT pin and verify its digest on retrieval.

```sh
uvx --from klayout-tools==0.9.2 klt artifact get \
    flow/shuttle-stream/evidence.artifacts.json --repo 2AMLogic/gf180-cryo-char -o five-macro-stream.tar.gz
```

The archived `probe.sh` accepts the same power-run directory, a physical GDS and the output JSON path. The archive README gives both positive and fault-control commands.

## Whole-die density fill

The pinned open_pdks revision `792ef67037d74c8c51811eab3ce23cf793491296` and the wafer.space template's locked KLayout 0.30.12 produced the filled candidate. The deck used eight threads and the template's `Metal2_ignore_active=true`. The archive contains its output, invocation, deck digests and tool versions. Read back both streams with the pinned KLayout Python package to verify all seven dummy masks and compare the rest of the die hierarchy. `--reference` fails the readback unless its report reproduces `fill-reference.json`, both stream digests and the seven polygon counts, so the fill claim is machine-gated like the unfilled one. Omit it only to measure a new fill before recording it.

```sh
uvx --from klayout-tools==0.9.2 klt artifact get \
    flow/shuttle-stream/filled.artifacts.json --repo 2AMLogic/gf180-cryo-char -o cryo-filled-five-macro.tar.gz
mkdir -p /tmp/cryo-fill-review
tar -xzf cryo-filled-five-macro.tar.gz -C /tmp/cryo-fill-review
uv run --no-project --python 3.12 --with klayout==0.30.14 python flow/shuttle-stream/check_fill.py \
    /path/to/unfilled/chip_top.gds /tmp/cryo-fill-review/filled/chip_top.gds /tmp/cryo-fill-review/readback.json \
    --reference flow/shuttle-stream/fill-reference.json
```

The measured digests and polygon counts are in `fill-reference.json`. The new geometry is confined to the COMP, POLY2 and Metal1–5 dummy datatypes. The official diagnostic precheck submission used that exact filled GDS.

That precheck failed: 418 KLayout DRC findings and 12 antenna findings, located and attributed in `findings-93-five-macro-precheck.json` (issue #93). Every DRC finding is in the unfilled stream's drawn metal, none in the fill, and all 418 trace to the padframe-power special-net geometry that `flow/padframe-power/connect.py` now writes differently. The stream, the fill and `fill-reference.json` here still describe the failing candidate until the padframe-power replay is re-run with the router and the precheck is repeated; `layout/die.json` stays on the empty template until a record passes.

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

The placement preview puts the 29 physical selection banks, four capacitor specimens and the 249.47 µm readout controller inside the original 1,140-instance I/O frame. Fixed analog and power metal comes from the new carrier DEF. OpenROAD imports nine pad buses and eight capacitor nets with 217 terminals, 90 decoder nets with 822 bank inputs, and the 273 pad and static-control nets. [Placement image](figures/compact-carrier-placement.png) · [Saved GDS measurements](selection-carrier/placement.json) · [Routing input](selection-carrier/carrier-input.def.gz)

The original north and west pad-control rows overlapped the compact blocks. Ten tie groups moved together with their taps, followpin rails and via stacks. All 65 moved cells remain on the placement grid. The streamer compares all 34 macro hierarchies with their physical sources and rejects a static tie or tap overlapping a macro.

The full-die metal connectivity check traced the nine analog pads to all 184 bank bus contacts, and the eight VDD and ten VSS bonds to all 87 bank supply contacts. It found eight separate capacitor plates at the 16 force and sense accesses. All 363 digital signal nets remain open in this placement preview. KLayout repeated this check on the GDS with the corrected supply vias from #254. Spot group `cryo90-moved-ties-carrier-probe-20261204c` checked the preceding layout. The earlier official five-macro precheck applies to the GDS in #251. [Full-die connectivity report](selection-carrier/physical-interfaces.json)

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
cmp /tmp/placement.json flow/shuttle-stream/selection-carrier/placement.json
```

The full detailed router runs on the Spot pool. Set `CARRIER_INPUT`, `CARRIER_LEFS` and `CARRIER_OUTPUT` before invoking `openroad -no_init -exit flow/shuttle-stream/selection-carrier/route.tcl`. Stream its routed DEF with the same command and omit `--placement-preview`. Run `probe_carrier.py chip_top.gds routed.def /tmp/carrier-lefs probe.json` to trace the package bonds, all bank contacts, capacitor isolation and digital endpoints on the resulting GDS. It applies the GF180D deck's FUSEtop exclusion to ordinary via connectivity over the MIM dielectric. The die-level LVS, native DRC and official wafer.space precheck still apply to the final artifact.

## Carrier with the eleven specimen banks

The next placement contains 45 core macros. It brings the five transistor-array banks, isolated transistors, MOS capacitors, area diodes, precision resistors, metal and via chains, and ring oscillators into the same die as the controller, selection banks and MIM capacitors. The 11 added bank footprints total 0.481844 mm². All 45 macros occupy 3.950894 mm² in the same 2,886.8 × 2,760.0 µm bounding rectangle. Its open fraction is 50.41%. [Annotated placement](figures/specimen-carrier-placement.png) · [Full-die KLayout rendering](figures/specimen-carrier-masks.png) · [Placement manifest](device-carrier/placement.json) · [Input DEF](device-carrier/input.def.gz)

A separate geometry-only placement fits the same 45 unrotated footprints into **1,591.98 × 2,556.12 µm, with 2.91% open area**. A MaxRects search supplied the initial arrangement. CP-SAT then moved subsets of the rectangles and compacted the rest. KLayout independently checked dimensions against the full-die GDS and all 990 pairs for at least 4 µm clearance. The packing allows the controller, capacitors and banks to move, and reserves no tracks for signal escape, analog buses or the power grid. The physical candidate retains the 50.41% open placement. [Both arrangements at the same scale](figures/packing-comparison.png) · [45 coordinates](device-carrier/packed-footprints.csv)

A second arrangement retains the 4 µm clearance and the same 2.91% open area while reducing the summed half-perimeter wirelength of 1,363 core-to-core signal nets. Using 3,472 actual GDS pin positions, the integrated floorplan measures 2.380 m, the first area-only packing 1.655 m, and the placement after swapping blocks 1.559 m. This last arrangement reduces the estimate by 34.5% from the integrated floorplan. The estimate omits nets to the package, the power network, fixed analog routes, congestion and routing detours. Run `packing_wirelength.py /tmp/receiver.gds /tmp/receiver.def /tmp/carrier-lefs` with the two packing CSVs as its final arguments. [Alternative placements](device-carrier/packed-low-wirelength.csv) · [Pin-to-pin estimates](device-carrier/packing-wirelength.json)

```sh
python flow/shuttle-stream/check_packing.py /tmp/receiver.gds flow/shuttle-stream/device-carrier/packed-footprints.csv
```

Each added master retains the source GDS as a child. Its routing view brings the published contact names to the top of the macro and checks each pin window against actual metal. This includes the 64 Metal3 labels inside the isolated-FET bank's sixteen children. Reading back the saved GDS checks each new hierarchy and every earlier pad, bank, controller, tie and marker against its source. The placement search uses specimen-to-selector pin distance, keeps the fixed analog wiring clear and interrupts the upper metal supply grid around each new block. Eleven fixed routes attach nine specimen bias terminals and two substrate-connected diode selector terminals to stripes with a continuous Metal4–Via4–Metal5 path to the corresponding outer ring. Their metal and via geometries match an independent DEF readback on each routing layer.

The input describes 1,636 signal nets, including 1,273 for the eleven added banks. Each precision resistor has independent force and sense paths. The eight oscillator enable/clock pairs follow the controller port order. The diode bank joins the anodes of 445 and 450 to its substrate rail. The ring bank exposes a shared metered supply and local return. Addresses 468, 474 and 481 each expose four Kelvin pins in the restored 48-pin meander bank. The saved placement passed a conductor check on 11 specimen bias contacts, 87 selector supply contacts, 184 bank-to-bus contacts, eight isolated MIM plates and 1,286 specimen contacts. At this stage the 1,636 regular signal nets are open. [Physical interface report](device-carrier/physical-interfaces.json)

To reproduce, start with the 34-macro placement GDS, its input DEF and technology/LEF directory from the preceding section. Run from the repository root with KLayout Python 0.30.14.

```sh
export PYTHONPATH="$PWD"
python flow/shuttle-stream/specimen_banks.py /tmp/device-views.gds /tmp/carrier-lefs /tmp/device-contacts.json
python flow/shuttle-stream/place_specimens.py /tmp/carrier-input.def /tmp/carrier-placement.gds \
    /tmp/device-views.gds /tmp/device-contacts.json /tmp/carrier-lefs \
    "$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt" \
    /tmp/device-carrier.def /tmp/device-carrier.gds /tmp/device-placement.json
cmp /tmp/device-placement.json flow/shuttle-stream/device-carrier/placement.json
```

### Oscillator measurement mode

The south `bidir_PAD[2]` bond drives RO_READ. The GF180 input pad enables its receiver and weak pull-down. A floating or low fixture input selects supply-current measurement. A high input selects frequency readout. Keep RO_EN low during mode changes. Both controls retain independent nets. [Interface decision](https://github.com/2AMLogic/gf180-cryo-char/pull/259)

The next stage reuses the powered tap row beside pad802 for one 7-track inverter. It fixes the two receiver paths and all seven pad-control ties in the full DEF. OpenROAD detailed routing reported zero violations for those nine nets, using Metal1, Via1 and Metal2. The manufacturer cell models, wired from the emitted full-die SPICE reference, pass an initially released input, drive high, release from high and drive low. The saved-mask probe reaches the bond and pad, both bank gates, all seven tie outputs and both supply rails at each of the eight standard cells. A 0.8 µm break in the complement's Metal2 trunk at (1,809.92 µm, 1,350.4 µm) makes the probe report an open on `ro_read_b`. [Route geometry and hashes](device-carrier/receiver-routing.json) · [Saved-mask connectivity](device-carrier/receiver-interfaces.json)

The candidate has 1,490 placed instances, of which 45 are core macros. Nine of its 1,638 regular nets pass the conductor check at this stage. The other 1,629 require full-carrier routing. Full-die fill, DRC, LVS and wafer.space precheck remain open. Re-extracting the nine receiver nets after the selection-power Via4 correction reproduced every SPEF record except its timestamp. The emitted SPICE reference remained byte-identical. A nominal transient uses the complete foundry pad, actual high and low ties, inverter, the nine routed nets' distributed resistance and capacitance, one extracted 7T oscillator and shifter, and the loaded divider clock tree. At 25 °C, 3.3 V logic and 1.8 V VRO, the oscillator ran at 13.186 MHz in all three modes. The first divider stage toggled once in all four measured windows with the pin high and in zero of four windows with the pin low or released. The released case drew 23.35136 µA from VRO, 0.02993 µA above the paired bare oscillator. This point models one oscillator and omits the other seven gate loads, the external fixture, package parasitics and coupling to future routes. [Nominal receiver measurements](device-carrier/receiver-measurements.json) · [Nominal interconnect SPEF](device-carrier/receiver.spef) · [Separate oscillator corner and mismatch measurements](../../design/ro-isolation/README.md)

```sh
export PYTHONPATH="$PWD"
d=flow/shuttle-stream
pdk="$PDK_ROOT/gf180mcuD"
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


To regenerate the wire parasitics, import the assembled receiver DEF and its LEFs into OpenROAD, run the following commands with the published GF180D nominal rules, and pass the result to the bench with `--spef`. The recorded extractor image ID is `sha256:80baaa1948a240f8d394f03d80ff1762e86dd3810205dac2b9ce41896df94774`. OpenRCX reported 42 resistance segments, 42 capacitance nodes and 29 coupling capacitances. The SPEF header includes the extraction time.

```tcl
extract_parasitics -ext_model_file $::env(PDK_ROOT)/gf180mcuD/libs.tech/librelane/rules.openrcx.gf180mcuD.nom
write_spef /tmp/receiver.spef
```

At 3.3 V, the pad, ties, inverter and extracted receiver wires were also simulated against a 100 pF fixture with a 10 Ω driver and 100 nA of leakage into the released pin. With the GF180 typical, slow and fast MOS models at −40, 25 and 125 °C and nominal passives, all nine cases selected current measurement through 0.9599 V input and frequency readout from 1.2000 V. The DC sweep used 10 mV steps and required both internal controls to reach 10% or 90% of the logic supply. After the driver released from high, the slowest return to valid current mode was 16.711 µs. These simulations describe this load and model range. Physical fixture impedance, colder operation and package behavior still need qualification. Run `measure_pad_release.py /tmp/receiver.spice /tmp/release.json --pdk "$PDK_ROOT/gf180mcuD" --ngspice /path/to/ngspice-46` and compare with the saved results. [Nine fixture simulations](device-carrier/fixture-release.json)

### Oscillator bank current and frequency

The eight-ring bench enables address 482 and leaves the other seven rings stopped. All eight level shifters draw from the modeled supplies. The selected branch drives the extracted divider clock tree and the other seven branches see their own routed output capacitances. At 25 °C, 1.8 V VRO and 3.3 V logic, releasing the mode pin gave 23.3505 µA with the selected ring running and 0.00217 µA with every ring stopped. The 23.3484 µA change gives the fixture a nominal restart check while the frequency output is quiet. In a matched run with the active ring disconnected from its receiver, the same bank drew 23.3205 µA. The receiver therefore added 30.0 nA at this operating point. With mode high the first divider stage toggled in all four measured windows. These are nominal circuit simulations. Package parasitics and cryogenic behavior still require measurement. [Four bank simulations](device-carrier/bank-receiver-measurements.json)

```sh
python flow/shuttle-stream/measure_bank_receiver.py /tmp/receiver.spice /tmp/bank.json \
    --pdk "$PDK_ROOT/gf180mcuD" --ngspice /path/to/ngspice-46
cmp /tmp/bank.json flow/shuttle-stream/device-carrier/bank-receiver-measurements.json
```

## Static pad-control routing

The receiver stage fixes nine of the die's 1,638 regular signal nets. The next build routes the other 250 static pad controls with all 1,490 instances and all special nets present. OpenROAD finished with zero detailed-router violations. Reinstalling those paths on the complete DEF gives 259 connected regular nets and leaves 1,379 for subsequent routing. KLayout reads back the saved masks and traces the 184 bank bus contacts, 87 bank supply contacts, 1,286 specimen terminals, eight capacitor plates and both RO_READ paths. [Route record](pad-control-routing/routing.json) · [Mask connectivity](pad-control-routing/interfaces.json)

After building the receiver stream above, reproduce the pad-control stage with KLayout Python 0.30.14.

```sh
export PYTHONPATH="$PWD"
d=flow/shuttle-stream
p="$d/pad-control-routing"
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
python "$d/fixture_routes.py" apply /tmp/receiver.def /tmp/receiver.gds /tmp/carrier-lefs \
    "$tech" "$p/routes.def.gz" /tmp/pad-control.def /tmp/pad-control.gds /tmp/pad-control.json
cmp /tmp/pad-control.json "$p/routing.json"
python "$d/probe_carrier.py" /tmp/pad-control.gds /tmp/pad-control.def /tmp/carrier-lefs \
    /tmp/pad-interfaces.json --placement-preview
cmp /tmp/pad-interfaces.json "$p/interfaces.json"
```

To repeat the route in OpenROAD, generate the focused input with `python "$d/fixture_routes.py" prepare /tmp/receiver.def /tmp/pad-router.def`. Set `CARRIER_INPUT` to that DEF, `CARRIER_LEFS` to the carrier LEF directory, and `CARRIER_OUTPUT` to an existing output directory. Run `openroad -no_init -exit "$p/route.tcl"` with the OpenROAD image recorded above. The checked-in compressed DEF contains the NETS section of the router output. The build requires the original terminals and preserves the exact fixed geometry on the pre-existing receiver nets. Cutting 0.8 µm from the Metal2 route centered at (2,538.48 µm, 470.00 µm) on a copy of the saved die made the full-carrier probe identify the open on `static_pad1016_A`.

## Oscillator and Kelvin signal routing

Eighteen further signals connect the eight oscillator enables, eight clock returns and the two metered supply connections. Routing these on the static pad-control build gives 277 connected signals. [Oscillator routing](oscillator-routing/routing.json) · [GDS connectivity](oscillator-routing/interfaces.json)

The Kelvin build starts from the nine-net receiver GDS. It routes the same 250 static pad controls and 18 oscillator signals together with 48 separate force and sense connections on the twelve metal and via specimens. The completed GDS has 325 connected regular signals of 1,638. Routing all three groups together allowed the router to move pad and oscillator wires around the Kelvin escapes. A trial that fixed all 277 existing routes first left a short between F1_480 and F1_481, even though the router reported zero detail violations. [Joint routing](meander-routing/routing.json) · [Physical interfaces](meander-routing/interfaces.json)

Each specimen is a continuous metal conductor with four independently routed access points. The GDS check first traces the actual GF180D metal and vias on the full die and separately extracts the twelve intrinsic conductors in the original specimen bank. A second full-die trace substitutes the 48 metal landing windows for the bank's internal conductors. It preserves every carrier wire over the bank and requires the path from each selector to reach only its intended window. A deliberate Metal2 connection between F1_465 and S1_465 makes this check fail. The bank's device-level comparison also checks the resistor elements and all 48 named contacts. [Specimen verification](https://github.com/2AMLogic/gf180-cryo-char/pull/261)

Use the same LEFs, technology and nine-net receiver stream as above, and the 259-net pad-control stream for the oscillator-only run.

```sh
export PYTHONPATH="$PWD"
d=flow/shuttle-stream
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
for stage in oscillators fixture-and-kelvin; do
    case "$stage" in
        oscillators) parent=/tmp/pad-control; record="$d/oscillator-routing" ;;
        fixture-and-kelvin) parent=/tmp/receiver; record="$d/meander-routing" ;;
    esac
    python "$d/fixture_routes.py" apply "$parent.def" "$parent.gds" /tmp/carrier-lefs \
        "$tech" "$record/routes.def.gz" "/tmp/$stage.def" "/tmp/$stage.gds" \
        "/tmp/$stage.json" --stage "$stage"
    cmp "/tmp/$stage.json" "$record/routing.json"
    python "$d/probe_carrier.py" "/tmp/$stage.gds" "/tmp/$stage.def" /tmp/carrier-lefs \
        "/tmp/$stage-interfaces.json" --placement-preview
    cmp "/tmp/$stage-interfaces.json" "$record/interfaces.json"
done
```

To regenerate either router input, run `fixture_routes.py prepare PARENT.def subset.def --stage STAGE`. Use the same OpenROAD command and environment as for the pad-control route.

## Passive-bank carrier wiring

The MOSCAP, precision-resistor and area-diode banks add 103 signal nets to the 325-net carrier. Reading the saved mask through all five metals gives 428 connected signals out of 1,638. The full-metal and independent meander-port checks agree, including all 48 Kelvin connections. The carrier retains the existing oscillator bank. Its shared-substrate return is tracked in [issue 269](https://github.com/2AMLogic/gf180-cryo-char/issues/269).

Use the fixture-and-Kelvin output above as the parent. The compressed route record preserves the original 325 routes. The build checks every terminal, use, and fixed route before streaming the additions.

```sh
p="$d/passive-routing"
python "$d/fixture_routes.py" apply /tmp/fixture-and-kelvin.def /tmp/fixture-and-kelvin.gds \
    /tmp/carrier-lefs "$tech" "$p/routes.def.gz" /tmp/passives.def /tmp/passives.gds \
    /tmp/passives-routing.json --stage passives
cmp /tmp/passives-routing.json "$p/routing.json"
python "$d/probe_carrier.py" /tmp/passives.gds /tmp/passives.def /tmp/carrier-lefs \
    /tmp/passives-interfaces.json --placement-preview
cmp /tmp/passives-interfaces.json "$p/interfaces.json"
```

OpenROAD preserved the FIXED records on a first attempt but crossed fixed metal with new wires. Preparing this stage adds 6,679 explicit metal and via blockages. Use the same router image and LEFs as for the pad controls, with `CARRIER_GLOBAL_ROUTE_ARGS='-allow_congestion -congestion_iterations 10'`.

```sh
python "$d/fixture_routes.py" prepare /tmp/fixture-and-kelvin.def /tmp/passive-router.def \
    --stage passives --protect-fixed /tmp/carrier-lefs "$tech"
```

The raw router writes its DEF and reports one Metal2 spacing violation between F2_422 and F3_422. Run `python "$p/pin_access.py" refine "$CARRIER_OUTPUT/routed.def" /tmp/passive-routes.def.gz` and compare the result with `$p/routes.def.gz`. The refinement requires that exact router finding and original access geometry. It moves the last via and Metal2 segment 0.24 µm onto the center of the F3_422 pin.

The native GF180D metal1–3 and via1–2 decks found one M2.2a marker in the original 24 × 24 µm pin window and zero after the repair. The before and after KLayout report databases are in `passive-routing/`. Recreate the window with `python "$p/pin_access.py" crop /tmp/passives.gds /tmp/pin.gds`. The whole-die signoff remains open. The full-carrier negative control is `python "$p/pin_access.py" bridge /tmp/passives.gds /tmp/bridged.gds`. Run the same carrier probe on the bridged copy to exercise a passive wire touching an existing fixed route.

## Package power on the 428-signal carrier

The populated carrier inherited 232 native metal and via rule markers at the supply landings. Extending the 108 Metal2 pad straps to the far edges of their landing pads removes 216 Via2 enclosure markers. The repair checks each north/south finger against the adjacent Metal4 mesh. Two fingers require a 5 nm shift and narrower Via3 and Via4 arrays. All 18 supply pads retain six working fingers with 904 landing cuts in total. Two pairs of adjacent grounded Via4 arrays at x = 1360.98 µm also receive a Metal4 bridge across their 0.24 µm gap. The repaired mask passes the 52 native GF180D Metal1–Metal5 and Via1–Via4 rules. [Measurements](device-carrier/package-power.json)

Starting with the passive-bank DEF and GDS above, run the following from the repository root. For each of the six fingers per pad, the checker verifies the pad contact, Metal2 strap, cut count and overlap between the last via enclosure and the assigned VDD or VSS ring. The fault control opens one strap and checks a fresh report for that finger. The carrier probe checks the package, selector banks, specimens and four-terminal connections on the saved file.

```sh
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
for gds in /tmp/passives.gds "$out/candidate.gds"; do
  klayout -b -r "$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc" \
    -rd "input=$gds" -rd "report=$out/$(basename "$gds" .gds).lyrdb" -rd variant=D \
    -rd run_mode=deep -rd threads=3 -rd decks=metal1,metal2,metal3,metal4,metal5,via1,via2,via3,via4
done
```
