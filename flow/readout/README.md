# GF180D routed readout controller

The [macro LEF and five-macro power-grid trial](../controller-integration/README.md) verify the controller supply connections in the proposed die floorplan. The routed input is [cryo_char_ctrl.gds](cryo_char_ctrl.gds), with port names, coordinates and supply nets in the [routed DEF](cryo_char_ctrl.def). The controller occupies **249.47 × 249.47 µm** including its margin. The selector, eight divide-by-1,024 channels, their reset logic and the complementary switch-bank controls occupy a 52,074.5 µm² core. This build uses the default 1,024-bit `CUT_PATHS=0` mask in the mapped [controller](../../rtl/cryo_char_ctrl.gl.v). Changing a freeze mask requires a new synthesis and route.

The [route record](route.json) binds the 652-cell source netlist, request, DEF and GDS by SHA-256. Detailed routing returned zero markers. The DEF contains 2,858 placed components, including 450 taps, with VDD and VSS special nets. Physical clock-tree synthesis reached 64 selector sinks and twelve sinks on each of eight oscillator roots. The [full P&R report](pnr.report.json) records the nine clocks. The macro passes gate-level signal and supply LVS and structural supply ERC. The full die still needs I/O timing budgets, density closure and the shuttle precheck. [Readout layout tracker](https://github.com/2AMLogic/gf180-cryo-char/issues/17) · [Multi-clock CTS](https://github.com/2AMLogic/klayout-tools/issues/7945) · [Die handoff](https://github.com/2AMLogic/gf180-cryo-char/issues/4)

This record supersedes the 2026-11-26 route of the 576-cell controller (244.42 × 244.42 µm, 114 pins, 2,840 components), which #124's regenerated netlist left stale: that record bound `rtl/cryo_char_ctrl.gl.v` by hash, and the 80 added `bank_enable_b` and `member_enable_b` outputs had no placed pins. The re-route of 2026-12-01 ([record](../../layout/reroute/records/20261201-162337-a6b98ab-readout/record.json)) is the same recipe on the same pinned tools on the batch fleet; the outline grew with the utilization-based floorplan, and nothing in the request changed. Its replay is recorded as [`20261202-190812-cff1024-readout`](../../layout/reroute/records/20261202-190812-cff1024-readout/record.json): the job's final phase ran `flow/reproduce.py --reroute`, a second, independent route whose DEF, as-built netlist and GDS matched the bytes just recorded (`exit_codes.replay` 0), the replay evidence CI cannot run.

## Reproduce the layout

Use Python with `klayout-tools==0.9.2`, the KLayout Python package 0.30.14, OpenROAD `26Q4-1310-g98c6045c72` on PATH, and `PDK_ROOT` containing gf180mcuD at open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`. The route's toolchain of record is the batch fleet's heavy image, which carries that OpenROAD; the 2026-11-26 route used `26Q3-1510-g6cb3f2b704` through the `openroad/orfs@sha256:bb7f3169…` Docker image on a worker, a pin the fleet cannot reproduce (2am `batch-image.md`, "Toolchain of record"). A containerized OpenROAD needs the working directory, resolved temporary directory and PDK accessible at the same absolute paths as on the host. From the repository root:

```sh
python flow/reproduce.py
uv run --no-project --with "klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@4f24005b034d55051ddeded1510ef4b9d185554d" python flow/reproduce.py --reroute
```

`--reroute` replays the route and refuses a fresh DEF, as-built netlist or 1 nm stream that differs from the published bytes. The whole record, the route and every check below, is replayed as one Spot job, `layout/reroute/run.sh` ([layout/README.md](../../layout/README.md)): `flow/reproduce.py --record` is the step that rewrites `route.json` and the macro artifacts from a fresh route, and the job's `record` is the evidence that those bytes are a replay.

The route uses the pinned multi-clock KLT revision above. DRC, LVS, STA, ERC and tier grading use the released 0.9.2. The full replay checks the clock-tree log and physical metrics, then compares the new DEF and the timestamp-free 1 nm GDS with the published bytes. Conversion from the router’s 0.5 nm units compares the merged drawn masks by XOR on every layer and compares cell placements and labels on their original grid. Native DRC used the KLayout 0.30.12 executable of the pinned template's Nix dev shell. The [curated run](drc-curated.json) found zero markers across 72 checked rules. The [native DRC run](drc-klayout.json) found eight density markers on the macro alone, one each for DCF.1b, PL.8, M1.4 through M5.4, and MT.3. Its `environment.klayout_binary` is the install path on the host that produced the record. It is provenance only and not part of the reproduced bytes: the layout replay compares the DEF and GDS, not this record. Recheck after die assembly and fill.

```sh
macro=flow/readout/cryo_char_ctrl
klt drc "$macro.gds" --pdk gf180mcuD --deck gf180mcu --top cryo_char_ctrl --engine curated --format json
klt drc "$macro.gds" --pdk gf180mcuD --top cryo_char_ctrl --engine klayout --format json
```

## DRC claim and its limits (T1 digital item 3)

The [signoff manifest](../../signoff/block-manifest.json) binds the [curated DRC report](drc-curated.json) as digital item 3. The claim is that the KLT 0.9.2 curated `gf180mcu` deck reports `status: clean`, with zero violations over 72 checked rules, on `cryo_char_ctrl.gds`. It covers this macro and this deck only. **The macro is not clean on the native deck.** The grader decides on the report's `status` alone, so the coverage limits below are part of the claim. All four fields come from the report's `coverage` block.

- `layers_in_stream_without_rules`, 7 layers drawn in the stream with no rule in the deck: `0/0`, `21/10`, `34/10`, `36/10`, `63/63`, `81/10`, `204/10`.
- `rules_skipped`, 54 rules the deck carries but did not evaluate on this stream: `bjt.separation.comp.1`, `cap_mk.ongrid.1`, `comp.separation.guard_ring_mk.1`, `comp.tap_distance.nwell.lv.1`, `comp.tap_distance.psub.lv.1`, `diode_mk.ongrid.1`, `dnwell.ongrid.1`, `drc_bjt.ongrid.1`, `efuse_mk.enclosing.lvs_source.1`, `efuse_mk.ongrid.1`, `efuse_mk.space.1`, `esd.area.1`, `esd.holes_area.1`, `esd.overlap.comp.1`, `esd.separation.nplus.1`, `esd.separation.pplus.1`, `esd.space.1`, `esd.width.1`, `fusetop.ongrid.1`, `ldmos_xtor.enclosing.mvpsd.1`, `metal1.separation.guard_ring_mk.1`, `metal2.separation.guard_ring_mk.1`, `metal3.separation.guard_ring_mk.1`, `metal4.separation.guard_ring_mk.1`, `metal5.separation.guard_ring_mk.1`, `metaltop.ongrid.1`, `metaltop.separation.guard_ring_mk.1`, `metaltop.space.1`, `metaltop.width.1`, `mim.enclosing.fusetop.1`, `mim.enclosing.via4.1`, `mim.space.1`, `mim_l_mk.ongrid.1`, `mvpsd.ongrid.1`, `mvsd.ongrid.1`, `mvsd.separation.dnwell.1`, `mvsd.width.1`, `nwell.separation.guard_ring_mk.1`, `pad.enclosing.metal5.1`, `pad.ongrid.1`, `plfuse.ongrid.1`, `plfuse.separation.comp.1`, `plfuse.separation.esd.1`, `plfuse.separation.nplus.1`, `plfuse.separation.resistor.1`, `plfuse.separation.sab.1`, `poly2.enclosing.sab.1`, `poly2.separation.guard_ring_mk.1`, `res_mk.ongrid.1`, `resistor.ongrid.1`, `sab.ongrid.1`, `sab.separation.contact.1`, `sab.space.1`, `sab.width.1`.
- `deck_scope`, the 19 entries naming what the deck transcribes: `10.4.2 MIM Option B`, `10.7 DRC_BJT Mark Layer`, `7.12 Contact`, `7.13 Metaln`, `7.14 Vian`, `7.15 MetalTop`, `7.4 Nwell`, `7.5 Comp`, `7.7 Poly2`, `7.8 Nplus`, `7.9 Pplus`, `9.1 Bond Pad`, `EF`, `ESD`, `GR`, `MDN`, `MDP`, `OFFGRID`, `SB`.
- `unmodeled_rules`, 210 rules the deck does not model. They are listed in [the report](drc-curated.json).

The [native-deck report](drc-klayout.json) on the macro alone has 8 violations, one for each density rule `DCF.1b`, `M1.4`, `M2.4`, `M3.4`, `M4.4`, `M5.4`, `MT.3`, `PL.8`. These depend on die-level fill. This record does not show that they are closed on an assembled die, and no waiver is claimed.

The pinned grader does not require the report's input to match the GDS on disk for this item. After a one-byte change to a copy of the GDS, item 3 still graded `met`, with `input_verified: false`. The `--check` comparison against the committed signoff report failed on that drift. [`test_layout_and_drc`](../../verification/test_routed_readout.py) rejects the changed GDS directly, but CI does not run it.

## Divider clocks and supply crossing

The [ngspice bench](../../sim/readout/ring_clock.py) instantiates one gating NAND, 142 inverters and the output buffer from each selected cell family. The primary NIST codes 482, 483, 484 and 487 drive ports 0 through 3. The corresponding replicas drive ports 4 through 7. Codes 483 and 484 share a 9-track electrical model. Routing differences between specimens remain to be extracted.

In the original direct-load control each ring drove twelve 7-track DFF clock inputs. Its nominal 72 fF load combines the largest extracted port wire capacitance (31.529683 fF) with twelve 3.346 fF typical Liberty clock pins. The split-supply control replaces the lumped pin load with twelve transistor-level DFFs, monitors one toggle-connected DFF, and retains the 31.529683 fF wire load.

| GF180 ring family | Typical, 25 °C, 3.3 V at 120 ps step | Fast corner, −40 °C, 3.6 V at 0.625 ps step | Period used in STA |
|---|---:|---:|---:|
| Foundry 7-track | 43.59 MHz | 81.13 MHz | 12.0 ns |
| Foundry 9-track | 45.60 MHz | 80.65 MHz | 12.0 ns |
| OSU 12-track | 63.62 MHz | 101.09 MHz | 9.5 ns |

The [71 simulation cases](ring-clock-measurements.csv) record loads, supplies, process, temperature, timestep, run length and receiver transitions. The [24 timestep controls](ring-step-control.csv) used a 110 ns transient at the fast corner with the 72 fF load. The 5 ps run gave a shortest 12-track period of 9.911 ns. Finer steps yielded 9.897 ns at 2.5 ps and 9.892 ns at 0.625 ps. The timing constraints keep at least 2% period margin against the finest measured case in each family. Internal wire-load cases add 1 or 3 fF per stage. These are schematic models at specified PVT corners. Die routing, device variation and cryogenic operation require separate characterization.

In the direct-load control with VRO at 1.4 V and the receiver at 3.3 V, the typical 7-track ring oscillated at 11.37 MHz while the DFF captured zero of eight complete cycles, at both 120 ps and 40 ps timesteps. At 1.65 V the receiver toggled in every measured window at the tested points. This leaves voltage translation and its qualified supply range open for the die. ngspice 46 and the [model checksums](../../sim/readout/ring_inputs.json) identify the open_pdks build used here. The [eight independent PDK controls](ring-shuttle-controls.csv) repeat the nominal and fast runs and both split-supply cases with the wafer.space files. Its 7- and 9-track families reproduced the open_pdks results at the same 5 ps timestep and both missed all eight measured cycles at 1.4 V. Use `--pdk-source wafer-space --pdk /path/to/shuttle/gf180mcuD` for those cases. The pinned wafer.space bundle uses different transistor-model files and lists foundry 7- and 9-track libraries. The OSU 12-track source needs a separately pinned integration view. [Shuttle PDK](https://github.com/wafer-space/gf180mcu/tree/ac7d8696de96a4d708e768b607ae37f02207a354/gf180mcuD/libs.ref)

```sh
python sim/readout/ring_clock.py 12t ff -40 3.6 --pdk "$PDK_ROOT/gf180mcuD" --step-ns 0.005 --duration-ns 110
python sim/readout/ring_clock.py 7t typical 25 1.4 --pdk "$PDK_ROOT/gf180mcuD" --logic-supply 3.3 --load-ff 31.529683 --duration-ns 950
```

## Capture through the routed clock trees

Each oscillator now drives one seven-track root buffer, two leaf buffers and twelve clocked registers. The [routed receiver bench](../../sim/readout/routed_ring.py) reads the actual cell names, loads and connections from the DEF and uses the lumped SPEF capacitance of each of the four nets. It instantiates the library transistors and clocks a toggle-connected DFF on one leaf. The remaining DFFs and inserted dummy clock loads contribute their actual pin loads. The ring, ring output buffer and its internal wires are still schematic models. Each row of the [capture data](routed-ring-capture.csv) records the monitored clock windows and successful toggles.

At typical 25 °C with the ring at 1.4 V and the controller at 3.3 V, the 7- and 9-track specimens each captured 8/8 cycles and both 12-track specimens captured 17/17. This 82/82 across the eight ports supersedes the direct-load 0/8 at this PVT ([Divider clocks and supply crossing](#divider-clocks-and-supply-crossing)); the two benches measure different circuits. The 0/8 direct-load run hangs all twelve clock pins plus a 31.529683 fF lumped wire load straight on the ring output, whereas this bench presents the ring output a single buffer input over that port's extracted root net (4.85638 fF on port 0) and places the twelve clock pins behind one seven-track root buffer and two leaf buffers on the controller supply, loading each of the four nets with its extracted capacitance. No recorded run isolates which of these differences changes the verdict. At the fast −40 °C corner with the controller at 3.6 V, every ring still oscillated at 1.4 V, but none of the eight monitored DFFs followed the ring. This crossing needs a level translator or a measured, narrower operating range before the divider can serve as its readout.

The December 1 controller reroute changed the port 0 root-net load from 13.42368 to 4.85638 fF. A fresh ngspice 47 fleet sweep measured all five supply and temperature settings on all eight ports with the new DEF and SPEF. The measured capture counts in the table below reproduce the November 26 route at every setting. The CSV also records the new per-port wire loads, frequencies and minimum periods. [November 26 comparison data](https://github.com/2AMLogic/gf180-cryo-char/blob/13d942fc0f37e44a5fb9cd2ead4b1455cbcbbc2b/flow/readout/routed-ring-capture.csv)

The [dual-rail receiver](../../design/ro-crossing/README.md) restores capture at that fast corner with the extracted six-transistor cell. Its two supply-current measurements show the burden on the ring rail for die integration.

The [routed oscillator cores](../../design/rings/README.md) repeat this comparison with extracted ring wiring and device junctions. The accompanying current controls use the unloaded output of the same physical core.

| Process and temperature | Ring / controller supply | Captured / complete cycles across eight ports |
|---|---|---:|
| Typical, 25 °C | 1.4 V / 3.3 V | 82/82 |
| Typical, 25 °C | 1.65 V / 3.3 V | 134/134 |
| Fast, −40 °C | 3.6 V / 3.6 V | 52/52 |
| Fast, −40 °C | 1.4 V / 3.6 V | 0/158 |
| Slow, 125 °C | 1.4 V / 3.0 V | 72/72 |

```sh
python sim/readout/routed_ring.py 2 typical 25 1.4 --pdk "$PDK_ROOT/gf180mcuD" --logic-supply 3.3 --duration-ns 950 --step-ns 0.04
python sim/readout/routed_ring.py 2 ff -40 1.4 --pdk "$PDK_ROOT/gf180mcuD" --logic-supply 3.6 --duration-ns 950 --step-ns 0.04
```

## Extract and time the routed macro

Generate the SPEF from the committed GDS with the pinned extractor revision below. Its DEF identifier escaping is required by the OpenROAD reader. The [extraction record](extraction.json) binds its GDS, DEF and output SPEF. It recognized 8,042 devices and 194 ports. The extraction explicitly selects the GF180D 11K top-metal thickness. The RC model uses lumped resistance and capacitance per net. The timing and tier grader use the released KLT 0.9.2.

```sh
macro=flow/readout/cryo_char_ctrl
uvx --from 'git+https://github.com/2AMLogic/klayout-tools@ab8e93cca745e3bda20a826fd41864eecd5bd9dd' klt extract "$macro.gds" --pdk gf180mcuD --deck gf180mcu --top cryo_char_ctrl --deck-option metal_top=11K --parasitics --def-net-names --def-net-connections "$macro.def" --def-pins "$macro.def" --spef /tmp/cryo_char_ctrl.spef --no-netlist --format json > /tmp/cryo-extract.json
cmp /tmp/cryo_char_ctrl.spef "$macro.spef"
python flow/time_readout.py
```

`python flow/extract_readout.py`, with `KLT` naming that extractor, runs the same extraction and writes the SPEF and the [extraction record](extraction.json), which binds the SPEF and the DEF by hash; the job runs it in place of the two lines above.

The replay records a SHA-256 of the exact request, DEF and SPEF in each timing report. KLT also records its own DEF provenance. The [measured-period report](timing.report.json) times the selector at an assumed 100 ns and the eight asynchronous ring inputs at the per-family periods above. Each of the five Liberty corners annotated all 703 design nets with zero reader warnings. Worst setup slack is **+0.45205 ns** (slow, 125 °C, 3.0 V, `_247_/Q` to `_256_/D`). Worst hold is **+0.4746 ns** (fast, −40 °C, 3.6 V, `_293_/Q` to `_294_/D`). The [stress report](timing-stress.report.json) tightens the 12-track period to 9 ns and holds both foundry families at 12 ns. It records three slow/hot setup violations, worst **−0.04795 ns** from `_247_/Q` to `_256_/D`. Both runs leave 110 endpoints unconstrained, 45 more than the 2026-11-26 route: the switch-bank, member and ring enable outputs and the inverter-driven `*_b` outputs, macro I/O that needs system timing budgets. Timing closure, full-die DRC and full-die acceptance remain outstanding.

## Post-layout verification (T1 digital item 7)

Both benches passed on [the routed netlist](cryo_char_ctrl.asbuilt.v) with
zero delay and with the following SDF delays. Each row links to the two
`klt functional-verification` reports. The four annotated reports are the
digital item 7 evidence.

| Run | Selector | Ring readout |
| --- | --- | --- |
| Zero-delay control | [Pass](post-layout/selector.zero.report.json) | [Pass](post-layout/ring.zero.report.json) |
| [ff_n40C_3v60](post-layout/cryo_char_ctrl.ff_n40C_3v60.sdf), minimum delays | [Pass](post-layout/selector.ff_n40C_3v60.report.json) | [Pass](post-layout/ring.ff_n40C_3v60.report.json) |
| [ss_125C_3v00](post-layout/cryo_char_ctrl.ss_125C_3v00.sdf), maximum delays | [Pass](post-layout/selector.ss_125C_3v00.report.json) | [Pass](post-layout/ring.ss_125C_3v00.report.json) |

The [five-corner STA](timing.report.json) puts the same worst setup path at
+7.00185 ns slack at fast/cold and +0.45205 ns at slow/hot, the two extremes.
The [SDF request](post-layout/sta.json) selects these two corners from
[timing.json](timing.json) and keeps all nine clocks and the same DEF and SPEF.
The [export report](post-layout/sta.report.json) records the tool revisions,
input hashes and SDF hashes. The files above are byte copies of the outputs
under `.klt/sta/`. Each simulation report identifies the process corner in
`environment.sdf.file.path` and the triplet member in `environment.sdf.corner`.

The [selector bench](../../verification/selector_cocotb.py) holds `ro_clk` low
and checks all 1,024 addresses against the structure map with no cut paths.
The [ring bench](../../verification/tb_ring_readout.v) checks all eight
divide-by-1,024 channels, inactive inputs, asynchronous stops and restart.
Both use a 100 ns selector clock. The ring bench uses a 12 ns period on
every input, including the two constrained at 9.5 ns. The [fault controls](post-layout/faults.json)
change one flip-flop input apiece in temporary netlists at slow/hot. The
selector rejects address 1 and divider 7 goes high early at pulse 258.

**Annotation is partial.** Each report lists omitted arc types and counts in
`environment.sdf.dropped`. The [common omission list](post-layout/omissions.json)
names the affected instances and endpoints, comparing both SDF inputs passed
to Icarus with the export. All four runs have the same omissions.

- Icarus retains 1,097 of 2,409 IOPATH entries. It loses 1,012 conditional
  delays whose unconditional paths remain and 300 XOR/XNOR entries whose
  edge-sensitive paths it cannot match. Of 690 cells, 189 have no retained
  IOPATH, comprising 114 constant ties and those 75 XOR/XNOR gates.
- The lumped SPEF affects cell loading. All 1,577 INTERCONNECT entries
  in these exports are zero, including 33 bus-input and 687 internal bus
  entries removed for Icarus.
- Icarus ignores all 160 TIMINGCHECK sections. Setup and hold remain STA
  questions. The 110 unconstrained endpoints and assessment against the
  specification remain open for digital item 5. This simulation covers the
  controller macro only.

Replay from the repository root with Python 3.12, Icarus 13.0 (including
`-ginterconnect`), OpenROAD `26Q4-4849-gaa87c1b836` on PATH and `PDK_ROOT`
pointing to the pinned gf180mcuD install's parent. Use the separate klt
version below for SDF export and simulation. The signoff grader stays at 0.9.2.

```sh
uv venv flow/build/post-layout
uv pip install --python flow/build/post-layout/bin/python klayout-tools==0.10.9 -r verification/requirements.txt
PATH="$PWD/flow/build/post-layout/bin:$PATH" stdbuf -oL python -m flow.post_layout
```

The ring request compiles the bench first so its 1 ns timescale also applies
to the cell models. Only the zero-delay runs use `FUNCTIONAL`. Line buffering
keeps Icarus warnings separate from cocotb output for counting. Replay compares
the exports ignoring only OpenSTA's DATE line, runs the six checks with the
committed files and repeats the fault controls. Add `--record` to replace the
reports and SDF files.

The manifest hashes cover HDL sources. During `npm run check:ci`, the
[item 10 audit](../../signoff/attest/item10.json) runs the
[offline tests](../../verification/test_post_layout.py) that check the four
item 7 bindings, request and source hashes, Python bench, structure map and
exact SDF bytes including DATE. They also check the omitted paths against
both exports. A missing SDF or an unapplied annotation fails these tests.
The pinned grader rejects a passing zero-delay run as `not_post_layout`.

## Gate-level connectivity

The [LVS report](lvs.report.json) compares the physical GDS to the [as-built Verilog](cryo_char_ctrl.asbuilt.v) regenerated alongside the DEF. The comparison uses the foundry 7-track pin definitions, names extracted nets from the routed layout, and locates the 192 functional terminals using the DEF. The GDS, DEF, reference and [request](lvs.json) are all hash-bound in the report. The request selects GF180D 11K top metal.

The LVS reference is the router's own output netlist. OpenROAD resized and
remapped the [652 synthesized instances](../../rtl/cryo_char_ctrl.gl.v) to 690.
CI checks the as-built SHA-256 against the [route record](route.json) and
the simulation reports above. The operator-run `python flow/reproduce.py --reroute`
replays the pinned OpenROAD flow from the mapped controller and requires
byte-identical as-built Verilog, DEF and GDS (needs the PDK). Formal
equivalence between the mapped and routed netlists remains unchecked.

Both signal and supply verdicts are `match`. The signal compare has zero errors. Its five informational entries cover unused device classes in this standard-cell black-box comparison, pruning physical-only cells and anchoring public pins. All 2,858 placed instances participate in the VDD/VSS connectivity check, with zero findings. The library exposes these two rail names to the abstract compare. Separate VNW/VPW ties and internal transistor bodies require electrical-rule checking. KLT's reported body device count is zero for this comparison.

Run the following with the PDK and tools from the layout replay. It first compares the published macro, then inserts a real Metal2 bridge between the two closest same-row Metal2 ports (`addr[0]` and `bank_enable[18]` in this route, read from the stream) in a temporary copy of the GDS. A second control feeds divider 7's bit-zero DFF from ro_clk[6] in a temporary reference. Both controls must produce signal mismatches while the rail verdict remains matched.

```sh
python flow/check_lvs.py --negative-controls
```

## Structural supply check

The [ERC report](erc.report.json) uses the [metal and via stack and tap definitions](erc.json) to check VDD and VSS. Each rail has one connected island. A tap requires a drawn Contact cut (33/0) on diffusion with the appropriate implant. Drawn n-wells are checked for n-type taps connected to VDD. The substrate region is defined as the complement of n-well within the macro boundary and checked for p-type taps connected to VSS. KLT reports the latter as a well assertion. This check covers the digital macro. The findings-only run excludes antenna ratios.

**Layers the stream draws that the spec declares nowhere.** Item 11 requires quoting `erc_coverage.layers_in_stream_without_declaration` from [the ERC report](erc.report.json). For this run it is `["21/10", "63/63", "204/10"]`, with `provenance.deck` = `gf180mcu` (released), so the list is already limited to the curated routing stack. A record-level scan of `cryo_char_ctrl.gds` shows that all three are text-only: there is no polygon or path geometry on any of them. The deck's narrowing also drops four layers that do carry polygon geometry and that [erc.json](erc.json) declares nowhere across `stackup`, `vias` and `ties`: `0/0`, `55/0`, `112/1` and `204/0`. `204/0` is the drawn well counterpart of the declared n-well `21/0`, a pairing inferred from the stream's own labels (`204/10` carries the `VPW` well-bias pin names as `21/10` carries `VNW`), not read from a gf180mcu layer map; the scan finds one polygon on each layer in each of the same 63 cells and no overlap between the two. Because the `psub_vss` tie is declared with `well_complement_of: ["21/0"]`, the substrate region it checks covers wherever `204/0` is drawn by construction, without the spec declaring that layer. The spec gives the check no rule over `0/0`, `55/0` or `112/1`, and this record makes no claim about them beyond their presence in the stream. Per the scan, `21/10` holds 61 `VNW` pin labels and `204/10` holds 61 `VPW` pin labels, one of each in each of 61 standard-cell cells. `63/63` holds 252 vendor/product comment strings (for example `& Vendor GLOBALFOUNDRIES`) across 63 cells. The labels name the cells' own well-bias pins. The check does not read them, and it ties the wells by geometry (see the two opens below).

```sh
python flow/check_supply.py --negative-control
```

The control first flattens the stream and verifies that it passes. It then tests two independent opens. Removing 1,132 substrate contact cuts produces one missing VSS tie. Removing 1,698 n-well contact cuts produces 29 missing VDD ties. Both rail islands remain connected in each control.
