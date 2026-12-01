# 0003 — Source review of the `npfet_01v8` MOS-capacitor codes

Status: RATIFIED on merge

This record takes effect on merge after independent EE and market review and operator approval of the same revision. A push starts those reviews over. It changes no row or bound of decision 0001 or 0002.

## Decision

The workbook spelling `sky130_fd_pr__npfet_01v8` on `MOSCAP2` (code 418) and `MOSCAPOVL2` R3, R2 and R1 (codes 427–429) is the standard p-channel member of the seven-family sequence. The GF180 counterpart is `pfet_03v3`, as the [structure map](structure-map.md) already records. This is the independent source review the map required before generation; its gate sentence is removed on merge. The four codes keep their numbers and the map's source-catalog columns are unchanged.

| Code | NIST module | Source spelling | GF180 device |
|---|---|---|---|
| 418 | MOSCAP2 | `sky130_fd_pr__npfet_01v8` | `pfet_03v3` |
| 427 | MOSCAPOVL2/R3 | `sky130_fd_pr__npfet_01v8` | `pfet_03v3` |
| 428 | MOSCAPOVL2/R2 | `sky130_fd_pr__npfet_01v8` | `pfet_03v3` |
| 429 | MOSCAPOVL2/R1 | `sky130_fd_pr__npfet_01v8` | `pfet_03v3` |

## Evidence

- NIST dataset `mds2-2997` v1.1.2 (archive SHA-256 `3a2cd00d40a059ade77b36afbeb45bc819e77ca80858668226809e3e932a03e3`, pinned in [source_catalog.py](source_catalog.py)) holds one C–V sweep per MOS-capacitor module. `cap/moscap1.mdm` sweeps vbc from −1.8 V to +1.8 V in 361 steps; its capacitance is 0.35 pF at −1.8 V and 38.1 pF at +1.8 V, so the device accumulates under positive gate bias and is n-channel, as its `nfet_01v8` spelling states. `cap/moscap2.mdm` sweeps from +1.8 V to −1.8 V; its capacitance is 0.34 pF at +1.8 V and 36.9 pF at −1.8 V, so the device accumulates under negative gate bias and is p-channel. The review of PR #9 (2026-11-26) confirmed both files against the pinned archive.
- Both workbook sheets order the seven modules the same way: n, p, n-LVT, p-LVT, n-5 V, p-5 V and native n (`MOSCAP1`–`MOSCAP7`, `MOSCAPOVL1`–`MOSCAPOVL7`). Position 2 is the only one whose spelling does not itself name the channel; every other position alternates n, p. `MOSCAP2` and `MOSCAPOVL2` therefore stand for the standard-threshold p-channel device, which GF180D names `pfet_03v3` and which the map already assigns to those rows.
- The operator ruled on 2026-12-01 to build all 20 MOS-capacitor and overlap codes, with the goal of reproducing the SKY130 reference design in GF180, and commissioned this record as its first step (#118, attended `/fleet:decide` round `20261201-r23`, question `r23-cc118`, option `ratify_and_build`).

## Scope

Decision 0001 already counts codes 418 and 427–429 among its 372 ported rows (row T2). No row or bound of decision 0001 or 0002 changes.

The committed `design/moscap/` evidence still records the four codes as cut, with `npfet_review_recorded: false`, because it was generated under the gate. Removing the four codes from the bus-interface cut list, regenerating the cells and the 20-cell bank, reconciling the selection switches and routing, and re-recording that evidence land in a separate change after this record is ratified, tracked in #191.

[Decision 0001](0001-characterization-targets.md) · [Structure map](structure-map.md)
