# Specification

Decision 0001 defines the structure population, measurement limits, electrical interface and die plan for the GF180 port. The decision takes effect when the operator ratifies the independently reviewed revision and it merges.

- [0001 — Characterization targets](0001-characterization-targets.md)
- [Source map, GF180 counterparts and drops](structure-map.md)
- [Selection, readout and leakage acceptance](selection-readout.md)
- [Full-slot pad assignment and die plan](die-plan.md)
- [Perimeter MIM window pitch](mim-perimeter-placement.md) (ratified on merge; fixes the 175 µm window pitch and amends the 454/455 placement and standalone cell-DRC text in the structure map)
- [0002 — Oscillator VRO supply-current operating window](0002-oscillator-vro-window.md) (ratified V2A qualified VRO 1.4 V at the recorded corners. Decision 0005 proposes retaining that result as simulation evidence and requiring fixture or silicon measurements for qualification. The 1.8 V study remains tracked in #81.)
- [0003 — Source review of the `npfet_01v8` MOS-capacitor codes](0003-npfet-moscap-source-review.md) (ratified on merge: confirms codes 418 and 427–429 as `pfet_03v3`; changes no row or bound of 0001)
- [0004 — The device characterization block of the shared Run 3 die, and the specimens it sheds](0004-run3-block-cuts.md) (proposed: the pad-free `cryo_char_block` for the shared die's 3,048 × 1,000 µm region, and the cut of MIM specimens 454 and 455 for area; moves T1's die outline and pad locations to the shared die's region, moves T5's stream delivery to `gf180-ws-run3`, and cuts two T2 specimens under T2's freeze-cut-by-ID clause)
- [0005 — Oscillator receiver mode from the select register](0005-oscillator-receiver-mode.md) (proposes `SEL1[4]` for mode selection and leaves `bidir[2]` unconnected, amending the die-plan interface and readout procedure. Adds a separate 100 nA package-to-bare acceptance test and narrows 0002's V2A qualification. PR #416 holds 0004.)
