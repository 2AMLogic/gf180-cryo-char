# Decision 0004 — Oscillator receiver mode at the package

Status: RATIFIED

South bidirectional bond 2 supplies a fixture input named `RO_READ`. It is the existing `bidir_PAD[2]` bond on `pad802`. The operator selected this interface on 2026-12-03. It gives the fixture independent control of oscillator drive (`RO_EN`) and receiver isolation while retaining all 74 package bonds. [Interface decision](https://github.com/2AMLogic/gf180-cryo-char/issues/257)

| Fixture at powered RO_READ | Receiver gates (read, read_b) | Measurement |
| --- | --- | --- |
| Low or released | 0, 1 | Disconnect the level shifter from the oscillator and clamp the receiver input to local ground. The selected oscillator can run for supply-current measurement. |
| High | 1, 0 | Couple the oscillator to the receiver. Count the divided RO_OUT after READY and oscillator settling. |

The bidirectional cell operates as a digital input with its weak pull-down enabled. Tie IE and PD high and OE and PU low. Its Y output drives `read` and the input of a GF180 7-track inverter. The core logic supply powers this inverter, which drives `read_b`, and the high side of all eight level shifters (VPROG). VRO powers the shifter input stages in both modes. [Oscillator bank netlist](../design/bank/ro_bank.spice)

With the receiver isolated, the VRO force meter still includes residual shifter current and the effect of the pass switches loading the running ring. Compare the entire isolated VRO current with the paired bare-ring current at the same sensed VRO and operating conditions. In the bench, subtract the grounded shifter’s separately measured VRO current only from the bare control. Decision 0002 applies the 100 nA allowance to the magnitude of this difference. Its qualified point is 1.4 V at the recorded corners. Qualification at 1.8 V is pending, and 2.6 V and 3.6 V remain exceeded allocations. [Paired current measurements](../design/ro-isolation/README.md#current-measurement-and-readout) · [Decision 0002](0002-oscillator-vro-window.md)

Hold RO_EN low while changing RO_READ. Drive the pin to DVSS for low or DVDD for high (nominally 0 V and 3.3 V). On release, the weak pull-down must discharge the fixture capacitance and hold the powered pin low under fixture leakage. Before asserting RO_EN, observe RO_READ at the package and require it to stay within the qualified low or high input range for the worst-case delay through the pad and both receiver control paths. Qualify and record those voltage limits and that delay at the intended supply, temperature and fixture load. The foundry’s published DC limits cover DVDD from 4.5 to 5.5 V. READY reports address selection. [Pad electrical characteristics](https://github.com/google/globalfoundries-pdk-libs-gf180mcu_fd_io/blob/2aeec51ea2824b6cc0b396acfc39f4535f40b23a/docs/electrical.rst)

Acceptance requires the two receiver gate connections in the saved die and its reference netlist, tests for both driven states and release, and extracted current and frequency controls. In the isolated control, verify that the ring runs and the shifter output stays below the divider input threshold. The fixture must identify RO_READ separately from RO_OUT and READY and follow Decision 0001 for selection, supplies and guarding. [Die pad table](die-plan.md) · [Measurement procedure](selection-readout.md#ring-oscillator-measurements) · [Receiver circuit](../design/ro-isolation/README.md)
