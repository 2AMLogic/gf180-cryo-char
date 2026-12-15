# Specification

Decision 0001 defines the structure population, measurement limits, electrical interface and die plan for the GF180 port. The decision takes effect when the operator ratifies the independently reviewed revision and it merges.

- [0001 — Characterization targets](0001-characterization-targets.md)
- [Source map, GF180 counterparts and drops](structure-map.md)
- [Selection, readout and leakage acceptance](selection-readout.md)
- [Full-slot pad assignment and die plan](die-plan.md)
- [Perimeter MIM window pitch](mim-perimeter-placement.md) (ratified on merge; fixes the 175 µm window pitch and amends the 454/455 placement and standalone cell-DRC text in the structure map)
- [0002 — Oscillator VRO supply-current operating window](0002-oscillator-vro-window.md) (ratified V2A qualified VRO 1.4 V at the recorded corners. Decision 0005 proposes retaining that result as simulation evidence and requiring fixture or silicon measurements for qualification. The 1.8 V study remains tracked in #81.)
- [0003 — Source review of the `npfet_01v8` MOS-capacitor codes](0003-npfet-moscap-source-review.md) (ratified on merge: confirms codes 418 and 427–429 as `pfet_03v3`; changes no row or bound of 0001)
- [0004 — The device characterization block of the shared Run 3 die, and the specimens it sheds](0004-run3-block-cuts.md) (ratified on merge for the shared-die allocation, T1/T5 delivery boundary and T2 coverage loss at reserved codes 454 and 455. Supersedes their standalone perimeter-MIM placement for Run 3. Acceptance of each electrical cut requires a passing test on the rebuilt controller.)
- [0005 — Oscillator receiver mode from the select register](0005-oscillator-receiver-mode.md) (proposes `SEL1[4]` for mode selection and leaves `bidir[2]` unconnected, amending the die-plan interface and readout procedure. Adds a separate 100 nA package-to-bare acceptance test and narrows 0002's V2A qualification.)
- [0007 — Thin-oxide native-Vt NMOS subset in `array_nnative`](0007-thin-oxide-native-nmos.md) (ratified on merge: removes `Dualgate` `55/0` on codes `368–373` and `387–393` in `layout/block/v2/` and root `layout/block/` to characterize DRC-legal `NAT.4` thin-oxide native-Vt NMOS specimens labelled `nfet_03v3_nvt_unofficial` — not a PDK device and without a foundry SPICE model — while retaining 27 `nfet_06v0_nvt` specimens across 4 widths and all `W × L` corners; `layout/block/v1/` omits `array_nnative` and masks those codes per Decision 0006.)
