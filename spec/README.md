# Specification

Decision 0001 defines the structure population, measurement limits, electrical interface and die plan for the GF180 port. The decision takes effect when the operator ratifies the independently reviewed revision and it merges.

- [0001 — Characterization targets](0001-characterization-targets.md)
- [0004 — Oscillator receiver mode at the package](0004-oscillator-receiver-mode.md)
- [Source map, GF180 counterparts and drops](structure-map.md)
- [Selection, readout and leakage acceptance](selection-readout.md)
- [Full-slot pad assignment and die plan](die-plan.md)
- [Perimeter MIM window pitch](mim-perimeter-placement.md) (ratified on merge; fixes the 175 µm window pitch and amends the 454/455 placement and standalone cell-DRC text in the structure map)
- [0002 — Oscillator VRO supply-current operating window](0002-oscillator-vro-window.md) qualifies added receiver current in paired single-ring simulations at 1.4 V under V2A. Whole-bank package accuracy awaits Decision 0004’s physical controls. The 1.8 V study is complete. Extending the ratified window is pending. [1.8 V results](../design/ro-isolation/vro-window-1p8v.md#verdict-at-18-v)
- [0003 — Source review of the `npfet_01v8` MOS-capacitor codes](0003-npfet-moscap-source-review.md) (ratified on merge: confirms codes 418 and 427–429 as `pfet_03v3`; changes no row or bound of 0001)
