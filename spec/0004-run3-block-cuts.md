# 0004 — The device characterization block of the shared Run 3 die, and the specimens it sheds

Status: proposed

This decision records, under their select codes, the specimens the block the shared die places does not carry, as T2 asks ("Publish any additional freeze cuts by ID") and as the die plan asks ("Record each cut under its original select code"). It takes effect when the independently reviewed revision merges after operator ratification.

## Decision

The device characterization structures go to the wafer.space Run 3 die as one pad-free block, `cryo_char_block`, in the region the shared die's floorplan gives `cryo-char`: 3,048 × 1,000 µm, provisional ([2AMLogic/gf180-ws-run3](https://github.com/2AMLogic/gf180-ws-run3), `floorplan/regions.csv` at `c23f4003`). The block carries the readout controller, the 29 selection switch banks, MIM specimens 452 and 453 and the eleven specimen banks: 43 macros, 1.376 mm² of footprint in 3.048 mm².

The proposed region plan omits two specimens under its fixed placement and channel budget.

| Code | NIST module | Specimen | Footprint | Reason |
|---|---|---|---|---|
| 454 | PeriMIMC1 | 20 arrays of 14 × 14 MIM plates | 937.0 × 781.2 µm | The evaluated full plan needs 3,048 × 1,830 µm with its channel budget |
| 455 | PeriMIMC2 | 20 arrays of 9 × 9 MIM plates | 940.8 × 785.0 µm | Area, as 454 |

Both codes stay reserved. The delivered controller has a zero cut mask. After a valid selection, either address can enable bank 28 and assert READY. The freeze acceptance test is to select 453, then 454 and 455 on the rebuilt controller and verify that each cut address opens every path and holds READY low. [Selection and readout](selection-readout.md)

The specimens themselves stand as built: their cells, their standalone DRC and LVS records and their extracted capacitances under [layout/mim](../layout/mim/README.md) are unchanged, and the selection switch bank that addresses them (bank 28) is unchanged. Restoring both devices in the full plan moves the 23 upper switch banks north by 865 µm, from y = 613.2 to 1,478.2 µm. Their decoder, bus and supply routes must accommodate the new positions. [Block floorplan](../layout/block/README.md)

**Coverage decision pending operator ratification.** Omitting PeriMIMC1 and PeriMIMC2 loses both perimeter C–V measurements available on the NIST MPW-5 tile. The retained specimens have the same perimeter-to-area ratio (0.10 µm⁻¹), so the Run 3 region plan cannot support the perimeter fit. The GF180 perimeter coefficient would remain a model assumption without an independent Run 3 measurement. The operator must accept this loss or request a different allocation or placement. [Market review](https://github.com/2AMLogic/gf180-cryo-char/pull/416#issuecomment-7480994112)

## Evidence

The fit study ([layout/block/fit-study.json](../layout/block/fit-study.json)) measures every master at its LEF abstract's size and places them by one fixed plan ([layout/block/floorplan.py](../layout/block/floorplan.py)):

| Scenario | Macros | Footprint | Outline | Share |
|---|---:|---:|---|---:|
| The delivered block, 454 and 455 cut | 43 | 1.376 mm² | 3,048 × 1,000 µm | 45% |
| The full set | 45 | 2.847 mm² | 3,048 × 1,830 µm | 51% |

The two perimeter MIMs occupy 52% of the full footprint. Restoring either 454 alone or 455 alone gives a second perimeter-to-area ratio (0.80 or 0.40 µm⁻¹ respectively, versus 0.10 µm⁻¹). Either would make separate area and perimeter coefficients identifiable again. Each single-device placement needs a dedicated band and rounds to 3,048 × 1,830 µm with these channels. The occupancy-scaled density estimates for the single restorations are 1,377.6 µm (keeping 454) and 1,381.9 µm (keeping 455), against 1,860.2 µm for the full set and 899.3 µm for the delivered set; both exceed the 1,000 µm region. Other placements remain untested.

The earlier carrier placed 4.000445 mm² of macros at 50.21% occupancy and left 773 of 1,194 trial nets open across seven stages. Applying that occupancy to the amended masters (2.846857 mm²) gives a full-set height estimate of 1,860 µm. The corresponding density estimate for the retained set is 899.3 µm. The fixed placements give the dimensions in the table, including 77.8 µm of north clearance for the delivered plan. [Carrier placement and trial](../flow/shuttle-stream/README.md#carrier-with-the-eleven-specimen-banks)

Both outlines are placement estimates. The delivered block leaves 1.672 mm² (54.84%) for routing, power and keepouts. Issue #330 tracks the transistor-array routing risk.

## Scope

The operator moved these structures into a region of the shared Run 3 die on 2026-12-06. The shared-die integration owns the T1 pad-location checks and full official wafer.space precheck on the assembled stream, and the T5 delivery of that stream and its log. The block provides its pad-free GDS, abstract, reference and block-level checks as inputs. [Shared-die integration, 2AMLogic/gf180-ws-run3#3](https://github.com/2AMLogic/gf180-ws-run3/issues/3)

The block's pins are the shared die's pad table and floorplan at the pinned commit: the nine measurement buses on the north edge, under their pads; `RO_OUT` and `READY` on the south edge, to `bidir[0]` and `bidir[1]`; `CLK` and `RST_N` from the shared clock and reset pads; `ADDR[0:9]`, `MEAS_EN` and `RO_EN` from the select register, on die; VDD and VSS from the template's supply pads. VDD and VSS are the only supplies; DVDD and DVSS are pad-ring rails the shared die ties to them.

The oscillator bank's receiver controls, `read` and `read_b`, were driven from the standalone package's `bidir[2]`. On the shared die that pad is SPI_SCLK. The measurement target uses pair 1 for VRO, pair 2 for the local return and `RO_EN` for ring selection. Divided-frequency measurement at `RO_OUT` is pending. The specimen and supply paths are open, and `read` and `read_b` lack the operator binding needed to enable the receiver. Verification requires routing and testing the external measurement path.

## Verification

- The cut codes stay reserved: the structure map keeps rows 454 and 455 as built, and the block's manifest and fit study list both under `cut_codes`.
- Selector RTL tests exercise `CUT_PATHS`. Controller re-synthesis with bits 454/455 set and verification of the delivered controller remain open.
- The manifest binds the block GDS, LEF, DEF and reference. The reference describes placement and the wiring drawn to date, with 16 connected DEF nets and 3,981 unconnected pins. End-to-end measurement still requires bus trunks, bank risers, decoder and specimen routes, macro supply straps and the receiver binding. [Block manifest](../layout/block/manifest.json)
- Each north Metal4 bus pin overlaps 36 µm² of VSS and 12 µm² of VDD on Metal5. The boundary extraction gives 1.889 fF of total plate coupling per pin. At 10 kHz and 10 mV RMS with both rails at AC ground, this consumes 1.19 pA of the 2.2 pA area-diode allocation. One open reference switch adds the 1.625 pA recorded in the selection-readout budget, so the two contributions total 2.82 pA, above the allocation before the trunk and pads are counted. The routed path therefore does not yet meet the area-diode allocation, and qualification of it remains open. The 1.889 fF value is one nominal boundary-only extraction; its 95% upper bound over metal and MIM corners and −40/25/125 °C is not yet derived. [Extraction and replay](../layout/block/README.md#the-contract) · [C–V budget](selection-readout.md)
- The Spot check of the Metal4 VDD edge tabs used the delivered unfilled GDS `1735aafe…`, DEF `2978c526…` (with explicit physical ports on all 27 pins) and the delivered reference. The filled artifact `block/20261207-211727-8568e73-cryo-char-block/cryo_char_block.gds` (`e93c5837…`) is the one to integrate. It matched all 27 boundary pins, detected the deliberate open and reported zero DRC, density and antenna violations. The earlier record, [20261207-125613-c0c9dcc](../layout/block/records/20261207-125613-c0c9dcc-cryo-char-block/record.md), ran DEF `78d6a295…`, which has no port shapes, and no longer binds the delivered DEF. [Geometry signoff](../layout/block/records/20261207-211727-8568e73-cryo-char-block/record.md)
