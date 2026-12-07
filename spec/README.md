# Specification

Decision 0001 defines the structure population, measurement limits, electrical interface and die plan for the GF180 port. The decision takes effect when the operator ratifies the independently reviewed revision and it merges.

- [0001 — Characterization targets](0001-characterization-targets.md)
- [Source map, GF180 counterparts and drops](structure-map.md)
- [Selection, readout and leakage acceptance](selection-readout.md)
- [Full-slot pad assignment and die plan](die-plan.md)
- [Perimeter MIM window pitch](mim-perimeter-placement.md) (ratified on merge; fixes the 175 µm window pitch and amends the 454/455 placement and standalone cell-DRC text in the structure map)
- [0002 — Oscillator VRO supply-current operating window](0002-oscillator-vro-window.md) (ratified on merge as V2A: qualified at VRO 1.4 V only, 1.8 V pending in #81; changes no row or bound of 0001)
- [0003 — Source review of the `npfet_01v8` MOS-capacitor codes](0003-npfet-moscap-source-review.md) (ratified on merge: confirms codes 418 and 427–429 as `pfet_03v3`; changes no row or bound of 0001)
- [0005 — Oscillator receiver mode from the select register](0005-oscillator-receiver-mode.md) (proposed: select-register bit `SEL1[4]` selects isolated supply-current measurement or frequency readout and `bidir[2]` stays unconnected; changes the die-plan interface and the ring-oscillator readout procedure of 0001 and no bound; numbered 0005 because open PR #416 holds 0004)
