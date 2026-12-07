# 0004 — The device characterization block of the shared Run 3 die, and the specimens it sheds

Status: proposed

This decision records, under their select codes, the specimens the block the shared die places does not carry, as T2 asks ("Publish any additional freeze cuts by ID") and as the die plan asks ("Record each cut under its original select code"). **This record scopes to the shared-die region placement and the cut list (codes 454 and 455)**; controller re-synthesis for T3's cut-code `READY`-low check remains an open delivery gate, not waived by this record. It takes effect when the independently reviewed revision merges after operator ratification.

## Decision

The device characterization structures go to the wafer.space Run 3 die as one pad-free block, `cryo_char_block`, in the region the shared die's floorplan gives `cryo-char`: 3,048 × 1,000 µm, provisional ([2AMLogic/gf180-ws-run3](https://github.com/2AMLogic/gf180-ws-run3), `floorplan/regions.csv` at `c23f4003`). The block carries the readout controller, the 29 selection switch banks, MIM specimens 452 and 453 and the eleven specimen banks: 43 macros, 1.376 mm² of footprint in 3.048 mm².

The proposed region plan omits two specimens under its fixed placement and channel budget.

| Code | NIST module | Specimen | Footprint | Reason |
|---|---|---|---|---|
| 454 | PeriMIMC1 | 20 arrays of 14 × 14 MIM plates | 937.0 × 781.2 µm | The evaluated full plan needs 3,048 × 1,830 µm with its channel budget |
| 455 | PeriMIMC2 | 20 arrays of 9 × 9 MIM plates | 940.8 × 785.0 µm | Area, as 454 |

Both codes stay reserved. **T3 cut-code compliance is not yet met by the delivered controller**: the delivered `cryo_char_ctrl` was synthesized with `CUT_PATHS=0`, so after a valid selection either address can still enable bank 28 and assert `READY`, violating T3 / [Selection and readout](selection-readout.md) ("cut codes stay disconnected with READY low"). Re-synthesizing `cryo_char_ctrl` with bits 454 and 455 set in `CUT_PATHS` and verifying that selecting 453, then 454 and 455 opens every path and holds `READY` low remains a required freeze gate.

The specimens themselves stand as built: their cells, their standalone DRC and LVS records and their extracted capacitances under [layout/mim](../layout/mim/README.md) are unchanged, and the selection switch bank that addresses them (bank 28) is unchanged. Restoring both devices in the full plan moves the 23 upper switch banks north by 865 µm, from y = 613.2 to 1,478.2 µm. Their decoder, bus and supply routes must accommodate the new positions. [Block floorplan](../layout/block/README.md)

**Coverage decision: accepted by the operator.** Omitting PeriMIMC1 and PeriMIMC2 loses both perimeter C–V measurements available on the NIST MPW-5 tile. The retained specimens have the same perimeter-to-area ratio (0.10 µm⁻¹), so the Run 3 region plan cannot support the perimeter fit. The GF180 perimeter coefficient remains a model assumption without an independent Run 3 measurement. The operator explicitly accepted cutting both specimens (454 and 455) for wafer.space Run 3 on 2026-12-07T21:26:44Z, after the Spot block-check evidence (`cryo4-blockcheck-20261207T181250Z`, record `20261207-211727-8568e73-cryo-char-block`) was recorded. [Operator acceptance](https://github.com/2AMLogic/gf180-cryo-char/pull/416#issuecomment-7496647860). The market review's escalation (F1) is answered by this acceptance. [Market review](https://github.com/2AMLogic/gf180-cryo-char/pull/416#issuecomment-7480994112)

## Evidence

The fit study ([layout/block/fit-study.json](../layout/block/fit-study.json)) measures every master at its LEF abstract's size and places them by one fixed plan ([layout/block/floorplan.py](../layout/block/floorplan.py)):

| Scenario | Macros | Footprint | Fixed-plan outline | Fixed-plan share | Carrier-occupancy scaled height |
|---|---:|---:|---|---:|---:|
| The delivered block, 454 and 455 cut | 43 | 1.376 mm² | 3,048 × 1,000 µm | 45.2% | 899.3 µm |
| Restore 454 only (`keep_454`, 455 cut) | 44 | 2.108 mm² | 3,048 × 1,830 µm | 37.8% | 1,377.6 µm |
| Restore 455 only (`keep_455`, 454 cut) | 44 | 2.115 mm² | 3,048 × 1,830 µm | 37.9% | 1,381.9 µm |
| The full set (`full`) | 45 | 2.847 mm² | 3,048 × 1,830 µm | 51.0% | 1,860.2 µm |

The two perimeter MIMs occupy 52% of the full footprint. Restoring either 454 alone or 455 alone gives a second perimeter-to-area ratio (0.80 or 0.40 µm⁻¹ respectively, versus 0.10 µm⁻¹), making separate area and perimeter coefficients identifiable again. Under the fixed band plan with these channels, each single-device scenario still needs a dedicated perimeter-MIM band and rounds to 3,048 × 1,830 µm (37.8% / 37.9% occupancy, leaving ~2,050 µm of free band width); scaled at the older carrier's 50.21% occupancy, single-device restoration estimates **1,377.6 µm** (`keep_454`) or **1,381.9 µm** (`keep_455`), versus **1,860.2 µm** for the full set and **899.3 µm** for the delivered 43-macro set. Other non-banded placements remain untested.

The earlier carrier placed 4.000445 mm² of macros at 50.21% occupancy and left 773 of 1,194 trial nets open across seven stages. The fixed placements give the dimensions in the table, including 77.8 µm of north clearance for the delivered plan. [Carrier placement and trial](../flow/shuttle-stream/README.md#carrier-with-the-eleven-specimen-banks)

Both outlines are placement estimates. The delivered block leaves 1.672 mm² (54.84%) for routing, power and keepouts. Issue #330 tracks the transistor-array routing risk.

## Scope

The operator moved these structures into a region of the shared Run 3 die on 2026-12-06. **This record supersedes [0001](0001-characterization-targets.md)'s standalone T1 die-size (`3,932 × 5,122 µm`) and 74-pad location rows and T5 standalone stream delivery** in favor of the shared Run 3 die: shared-die integration owns the T1 pad-location checks and full official wafer.space precheck on the assembled stream, and the T5 delivery of that stream and its log. The block provides its pad-free GDS, abstract, reference and block-level checks as inputs. [Shared-die integration, 2AMLogic/gf180-ws-run3#3](https://github.com/2AMLogic/gf180-ws-run3/issues/3)

The block's pins are the shared die's pad table and floorplan at the pinned commit: the nine measurement buses on the north edge, under their pads; `RO_OUT` and `READY` on the south edge, to `bidir[0]` and `bidir[1]`; `CLK` and `RST_N` from the shared clock and reset pads; `ADDR[0:9]`, `MEAS_EN` and `RO_EN` from the select register, on die; VDD and VSS from the template's supply pads. VDD and VSS are the only supplies; DVDD and DVSS are pad-ring rails the shared die ties to them.

**Oscillator receiver binding (no RO codes cut by 0004).** The oscillator bank's receiver controls, `read` and `read_b`, were previously assigned to the standalone package's `bidir[2]`, which is `SPI_SCLK` on the shared die. [Decision 0005](0005-oscillator-receiver-mode.md) names the shared-die binding: `SEL1[4]` (`ro_read_o` from `sel_reg.sv`) selects between isolated-current mode (`read=0`) and divided-frequency mode (`read=1`). All oscillator codes remain retained (not cut by 0004); adding the `ro_read_o` block-boundary port, routing `read`/`read_b` and the specimen/supply paths, verifying divided-frequency readout at `RO_OUT`, and ratifying Decision 0005 remain open.

## Verification

- The cut codes stay reserved: the structure map keeps rows 454 and 455 as built, and the block's manifest and fit study list both under `cut_codes`.
- Selector RTL tests exercise `CUT_PATHS`. Controller re-synthesis with bits 454/455 set and verification of the delivered controller remain open (T3 gate, above).
- The manifest binds the block GDS, LEF, DEF and reference. The reference describes placement and the wiring drawn to date, with 16 connected DEF nets and 3,981 unconnected pins. End-to-end measurement still requires bus trunks, bank risers, decoder and specimen routes, macro supply straps and the Decision 0005 receiver-mode port/routing. [Block manifest](../layout/block/manifest.json)
- **North-pin boundary coupling (nominal plate-only estimate; corner bound pending).** Each north Metal4 bus pin overlaps 36 µm² of VSS and 12 µm² of VDD on Metal5. A nominal parallel-plate boundary extraction (uniform 39.4 aF/µm², no fringe term at `w/t ≈ 3`, no metal/MIM corner or −40/25/125 °C sweep) gives 1.889 fF per pin, or **1.19 pA** at 10 kHz and 10 mV RMS with both rails at AC ground — before trunk, switch, and pad loading. Because [selection-readout.md](selection-readout.md) already records 1.625 pA for one open switch (`1.19 + 1.625 = 2.82 pA`, exceeding the 2.2 pA area-diode allocation before trunk and pad parasitics), no positive headroom is claimed here; an upper 95% bound over metal/MIM corners and temperature and qualification of the complete routed path remain **pending**. [Extraction and replay](../layout/block/README.md#the-contract) · [C–V budget](selection-readout.md)
- **Geometry signoff.** Committed record `20261207-211727-8568e73-cryo-char-block` (Spot group `cryo4-blockcheck-20261207T181250Z`) checked the delivered unfilled GDS `1735aafe…`, the delivered physical-port DEF `2978c526…` and SPICE `f781fc56…`. It matched all 27 boundary pins, detected `OPEN_CTRL_CLK`, and reported 0/0/0 DRC/density/antenna violations on the filled GDS `e93c5837…`, which is the integration artifact. The earlier record `20261207-125613-c0c9dcc-cryo-char-block` ran the prior DEF `78d6a295…` (filled artifact `dd173ef1…`) and does not bind the delivered DEF. [Geometry signoff](../layout/block/records/20261207-211727-8568e73-cryo-char-block/record.md)
