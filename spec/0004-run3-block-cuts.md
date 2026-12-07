# 0004 — The device characterization block of the shared Run 3 die, and the specimens it sheds

Status: RATIFIED on merge

On merge after independent EE and market review and operator approval of the same revision, this decision ratifies the shared-die allocation and delivery boundary (T1/T5), and the Run 3 coverage decision to omit PeriMIMC1 and PeriMIMC2 and reserve their codes (T2). Each cut row below requires a passing test on the rebuilt controller before the block can be accepted with that cut. T3 selection and T4 measurement qualification are open. A new push restarts review.

## Decision

The device characterization structures go to the wafer.space Run 3 die as one pad-free block, `cryo_char_block`, in the region the shared die's floorplan gives `cryo-char`: 3,048 × 1,000 µm, provisional ([2AMLogic/gf180-ws-run3](https://github.com/2AMLogic/gf180-ws-run3), `floorplan/regions.csv` at `c23f4003`). The block carries the readout controller, the 29 selection switch banks, MIM specimens 452 and 453 and the eleven specimen banks: 43 macros, 1.376 mm² of footprint in 3.048 mm².

The region plan omits two specimens under its fixed placement and channel budget.

| Reserved code | NIST module | Specimen | Footprint omitted from fixed plan | T3 precondition for accepting the cut |
|---|---|---|---|---|
| 454 | PeriMIMC1 | 20 arrays of 14 × 14 MIM plates | 937.0 × 781.2 µm | **Open.** On the rebuilt controller, 453 → 454 opens all paths and holds `READY` low. |
| 455 | PeriMIMC2 | 20 arrays of 9 × 9 MIM plates | 940.8 × 785.0 µm | **Open.** On the rebuilt controller, 453 → 455 opens all paths and holds `READY` low. |

The delivered controller uses the default `CUT_PATHS=0`. The committed bench [`tb_cut_codes.v`](../verification/tb_cut_codes.v), run by [`test_cut_codes.py`](../verification/test_cut_codes.py) on `cryo_char_ctrl.gl.v` (SHA-256 `edba685c…`) with the shuttle PDK cell models, selects 453 with `READY` high, then holds the reserved address and prints the outputs after each of four sampling edges. Edge 1 is the blank cycle (all open). From edge 2 `READY` is high and bank 28 is enabled; code 454 enables member 6 and code 455 member 7, with the complement enables the exact inverse. The bench counts 6 violations of the all-open requirement (edges 2–4 of each code), so both cut rows fail T3 on this delivery; `test_delivered_netlist_result_is_recorded` pins that result to the netlist digest and `test_delivered_netlist_opens_both_cut_codes` is an expected failure that turns into an unexpected success once the controller is re-synthesized. The same bench on `selector.v` with both mask bits set reports zero violations, so the bench can pass. [Synthesis request](../rtl/synth-request.json) · [Gate netlist](../rtl/cryo_char_ctrl.gl.v)

Re-synthesize with **both** mask bits set and repeat both transitions on the gate netlist used for the delivered macro. Start each transition with 453 selected and `READY` high. From the first sampling edge for the cut address and while it is held, require `READY`, all bank, member and ring enables low, and all complementary switch enables high. Bind the passing result to that controller revision and verify switch-path disconnection on the routed block. [Selection and readout](selection-readout.md)

The specimens themselves stand as built: their cells, their standalone DRC and LVS records and their extracted capacitances under [layout/mim](../layout/mim/README.md) are unchanged, and the selection switch bank that addresses them (bank 28) is unchanged. Restoring both devices in the full plan moves the 23 upper switch banks north by 865 µm, from y = 613.2 to 1,478.2 µm. Their decoder, bus and supply routes must accommodate the new positions. [Block floorplan](../layout/block/README.md)

**Coverage decision: accepted by the operator.** Omitting PeriMIMC1 and PeriMIMC2 loses both perimeter C–V measurements available on the NIST MPW-5 tile. The retained specimens have the same perimeter-to-area ratio (0.10 µm⁻¹), so the Run 3 region plan cannot support the perimeter fit. The GF180 perimeter coefficient remains a model assumption without an independent Run 3 measurement. The operator explicitly accepted cutting both specimens (454 and 455) for wafer.space Run 3 on 2026-12-07T21:26:44Z, after the Spot block-check evidence (`cryo4-blockcheck-20261207T181250Z`, record `20261207-211727-8568e73-cryo-char-block`) was recorded. T3 electrical acceptance still requires the passing gate-level and routed-switch checks above. [Operator acceptance](https://github.com/2AMLogic/gf180-cryo-char/pull/416#issuecomment-7496647860)

## Evidence

The fit study ([layout/block/fit-study.json](../layout/block/fit-study.json)) measures every master at its LEF abstract's size and places them by one fixed plan ([layout/block/floorplan.py](../layout/block/floorplan.py)):

| Scenario | Macros | Footprint | Fixed-plan outline | Fixed-plan share | Carrier-occupancy scaled height |
|---|---:|---:|---|---:|---:|
| The delivered block, 454 and 455 cut | 43 | 1.376 mm² | 3,048 × 1,000 µm | 45.2% | 899.3 µm |
| Restore 454 only (`keep_454`, 455 cut) | 44 | 2.108 mm² | 3,048 × 1,830 µm | 37.8% | 1,377.6 µm |
| Restore 455 only (`keep_455`, 454 cut) | 44 | 2.115 mm² | 3,048 × 1,830 µm | 37.9% | 1,381.9 µm |
| The full set (`full`) | 45 | 2.847 mm² | 3,048 × 1,830 µm | 51.0% | 1,860.2 µm |

The two perimeter MIMs occupy 52% of the full footprint. Restoring either 454 or 455 gives a second perimeter-to-area ratio (0.80 or 0.40 µm⁻¹ respectively, versus 0.10 µm⁻¹). That gives an effective two-geometry slope of capacitance per area versus perimeter per area. For a square plate of side `s`, an edge coefficient `c_edge` contributes `4*c_edge/s` to `C/A`, while an excess capacitance `q` per corner contributes `4*q/s²`. For a common `q`, fitting the two widths `s₁` and `s₂` with an area-plus-perimeter model biases the fitted edge coefficient by `q*(1/s₁ + 1/s₂)`. [Perimeter MIM placement decision](mim-perimeter-placement.md)

Each single-device scenario leaves about 2,050 µm free across its dedicated MIM band. Other non-banded placements remain untested.

The placed banks reach y = 922.2 µm in the 1,000 µm region, leaving 77.8 µm to the north edge. Even 454 alone is 781.2 µm tall and its 937.0 µm width exceeds the 579.36 µm free in the core band. Inserting its own band and channel moves the banks to y = 1,474.4 µm in `keep_454`. The geometry establishes the cut for this floorplan. The earlier carrier's 50.21% occupancy is only a comparison point for the scaled column. Its 4.000445 mm² of macros left 773 of 1,194 trial nets open across seven stages, so its routable occupancy is unknown. [Fit study](../layout/block/fit-study.json) · [Carrier placement and trial](../flow/shuttle-stream/README.md#carrier-with-the-eleven-specimen-banks)

Both outlines are placement estimates. The delivered block leaves 1.672 mm² (54.84%) for routing, power and keepouts. Issue #330 tracks the transistor-array routing risk.

## Scope

The operator moved these structures into a region of the shared Run 3 die on 2026-12-06. **This record supersedes [0001](0001-characterization-targets.md)'s standalone T1 die-size (`3,932 × 5,122 µm`) and 74-pad location rows and T5 standalone stream delivery** in favor of the shared Run 3 die: shared-die integration owns the T1 pad-location checks and full official wafer.space precheck on the assembled stream, and the T5 delivery of that stream and its log. The block provides its pad-free GDS, abstract, reference and block-level checks as inputs. [Shared-die integration, 2AMLogic/gf180-ws-run3#3](https://github.com/2AMLogic/gf180-ws-run3/issues/3)

For this Run 3 block, 0004 also supersedes the placement of 454 and 455 on a 175 µm window pitch and the associated standalone density carve-out. Both specimens are absent, and the earlier Metal2 budget assumed the 20.1397 mm² standalone die. The earlier decision documents the geometry and cell checks for the archived masters. Restoring either specimen on the shared die requires a new placement and density assessment against the assembled stream. [Perimeter MIM placement decision](mim-perimeter-placement.md)

The block's pins are the shared die's pad table and floorplan at the pinned commit: the nine measurement buses on the north edge, under their pads; `RO_OUT` and `READY` on the south edge, to `bidir[0]` and `bidir[1]`; `CLK` and `RST_N` from the shared clock and reset pads; `ADDR[0:9]`, `MEAS_EN` and `RO_EN` from the select register, on die; VDD and VSS from the template's supply pads. VDD and VSS are the only supplies; DVDD and DVSS are pad-ring rails the shared die ties to them.

**Oscillator receiver binding (no RO codes cut by 0004).** The oscillator bank's receiver controls, `read` and `read_b`, were previously assigned to the standalone package's `bidir[2]`, which is `SPI_SCLK` on the shared die. [Decision 0005](0005-oscillator-receiver-mode.md) names the shared-die binding: `SEL1[4]` (`ro_read_o` from `sel_reg.sv`) selects between isolated-current mode (`read=0`) and divided-frequency mode (`read=1`). All oscillator codes remain retained (not cut by 0004); adding the `ro_read_o` block-boundary port, routing `read`/`read_b` and the specimen/supply paths, verifying divided-frequency readout at `RO_OUT`, and ratifying Decision 0005 remain open.

## Verification

- The cut codes stay reserved: the structure map keeps rows 454 and 455 as built, and the block's manifest and fit study list both under `cut_codes`.
- The selector RTL supports `CUT_PATHS`. The gate-level result and the acceptance test for each cut are recorded above.
- The manifest binds the block GDS, LEF, DEF and reference. The reference describes placement and the wiring drawn to date, with 16 connected DEF nets and 3,981 unconnected pins. End-to-end measurement still requires bus trunks, bank risers, decoder and specimen routes, macro supply straps and the Decision 0005 receiver-mode port/routing. [Block manifest](../layout/block/manifest.json)
- **North-pin coupling.** Each 3 µm Metal4 pin overlaps 36 µm² of VSS and 12 µm² of VDD on Metal5. The nominal plate model (39.4 aF/µm²) gives 1.889 fF total, or 1.19 pA at 10 kHz and 10 mV RMS with both rails at AC ground. These are lower bounds at those conditions. The pin is only about 3.4 times the nominal dielectric spacing (~0.88 µm), and the extraction omits edge fringe. Another 1.61 fF would bring the pin alone to the full 3.50 fF (2.2 pA) area-diode allocation. Adding one nominal open switch (1.625 pA) to the plate estimate already gives about 2.82 pA. The area-diode C–V range remains unqualified pending an upper 95% bound for the complete routed path including fringe, switches, trunk and pads over metal/MIM corners and −40/25/125 °C. [Boundary extraction and replay](../layout/block/README.md#the-contract) · [C–V budget](selection-readout.md)
- **Geometry signoff.** Spot record `20261207-211727-8568e73-cryo-char-block` (group `cryo4-blockcheck-20261207T181250Z`) binds the delivered unfilled GDS `1735aafe…`, physical-port DEF `2978c526…` and SPICE `f781fc56…`. On the filled integration GDS `e93c5837…`, DRC, density and antenna each reported zero violations. LVS asserted the 27 top-level pin-to-net pairs by name (`anchor_top_level_pins=true`) and compared the 16 connected controller nets with all 43 macros abstracted and zero extracted devices. The `ctrl.clk` open control produced `OPEN_CTRL_CLK`. The pin names supply the correspondence for topologically equivalent nets. Independent evidence of pin identity and end-to-end power, selection and measurement continuity is still required. The earlier record `20261207-125613-c0c9dcc-cryo-char-block` used the prior DEF `78d6a295…` and filled GDS `dd173ef1…`. [Geometry signoff](../layout/block/records/20261207-211727-8568e73-cryo-char-block/record.md) · [LVS counts and pin-anchoring diagnostic](../layout/block/records/20261207-211727-8568e73-cryo-char-block/lvs.json)
