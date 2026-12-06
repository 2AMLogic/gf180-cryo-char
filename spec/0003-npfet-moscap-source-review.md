# 0003 — Source review of the `npfet_01v8` MOS-capacitor codes

Status: RATIFIED on merge

This decision takes effect when the independently reviewed revision merges after operator ratification. Both the EE and market reviews apply to that revision.

## Decision

The NIST workbook spelling `sky130_fd_pr__npfet_01v8` identifies the standard-threshold p-channel device in the MOSCAP2 plate and the three MOSCAPOVL2 overlap structures. Use the GF180D `pfet_03v3` counterpart already assigned to all four codes in the [structure map](structure-map.md).

| Code | NIST module | Source spelling | GF180 device |
|---|---|---|---|
| 418 | MOSCAP2 | `sky130_fd_pr__npfet_01v8` | `pfet_03v3` |
| 427 | MOSCAPOVL2/R3 | `sky130_fd_pr__npfet_01v8` | `pfet_03v3` |
| 428 | MOSCAPOVL2/R2 | `sky130_fd_pr__npfet_01v8` | `pfet_03v3` |
| 429 | MOSCAPOVL2/R1 | `sky130_fd_pr__npfet_01v8` | `pfet_03v3` |

## Source evidence

The NIST MPW-5 archive (`mds2-2997`, SHA-256 `3a2cd00d40a059ade77b36afbeb45bc819e77ca80858668226809e3e932a03e3`) contains 361 measured bias points for each plate. In `cap/moscap1.mdm`, capacitance rises from 0.35 pF at −1.8 V to 38.1 pF at +1.8 V. In `cap/moscap2.mdm`, it rises from 0.34 pF at +1.8 V to 36.9 pF at −1.8 V. The opposite polarities of the high-capacitance ends support the n-channel reading for MOSCAP1 and the p-channel reading for MOSCAP2. The independent review on 2026-11-26 confirmed these sweeps. [NIST dataset](https://data.nist.gov/od/id/mds2-2997) · [Archive pin](source_catalog.py) · [PR #9 source review](https://github.com/2AMLogic/gf180-cryo-char/pull/9#issuecomment-7185241270)

The workbook lists the same seven families in the same order on the `MOSCAPs` and `MOSCAPOVLs` sheets. The standard n/p pair comes first, followed by the low-threshold pair, the high-voltage pair and the native n-channel device. The position and identical source spelling link MOSCAPOVL2/R3, R2 and R1 to the measured MOSCAP2 plate. [Structure map](structure-map.md)

## Scope

The operator ruled on 2026-12-01 to build all 20 ported MOS-capacitor and overlap codes to reproduce the SKY130 reference design in GF180. This decision completes the source review required before generation. Row T2 already includes these four codes in its 372 ported rows. No row or bound of Decision 0001 or 0002 changes. [#118 operator ruling, round `20261201-r23`](https://github.com/2AMLogic/gf180-cryo-char/issues/118#issuecomment-7314360409) · [Decision 0001](0001-characterization-targets.md)

The committed 16-cell bank records the earlier cut. Issue #191 covers enabling the four addresses, rebuilding the 20-cell bank, and updating its selection switches, routing and generated evidence after ratification. [Layout follow-up](https://github.com/2AMLogic/gf180-cryo-char/issues/191)
