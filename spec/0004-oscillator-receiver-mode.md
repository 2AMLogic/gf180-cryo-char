# Decision 0004 — Oscillator receiver mode at the package

Status: RATIFIED

South bidirectional bond 2 supplies a fixture input named `RO_READ`. It is the existing `bidir_PAD[2]` bond on `pad802`. The operator selected this interface on 2026-12-03. It gives the fixture independent control of oscillator drive (`RO_EN`) and receiver isolation while retaining all 74 package bonds. [Interface decision](https://github.com/2AMLogic/gf180-cryo-char/issues/257)

| Fixture at powered RO_READ | Receiver gates (read, read_b) | Measurement |
| --- | --- | --- |
| Low or released | 0, 1 | Disconnect the level shifter from the oscillator and clamp the receiver input to local ground. The selected oscillator can run for supply-current measurement. |
| High | 1, 0 | Couple the oscillator to the receiver. Count the divided RO_OUT after READY and oscillator settling. |

The bidirectional cell operates as a digital input with its weak pull-down enabled. Tie IE and PD high and OE and PU low. Its Y output drives `read` and the input of a GF180 7-track inverter. The inverter drives `read_b` from the core logic supply. Meter oscillator current on VRO through the force and sense pairs. The receiver logic draws from the logic supply.

Stop the oscillator with RO_EN low before changing RO_READ. Set or release RO_READ, let the input and its complement settle, then enable the selected oscillator. Read a frequency only with RO_READ high. Drive RO_READ at levels compatible with the powered digital pad. The default in the table applies to a released, powered input. Other selection, supply and guard requirements follow Decision 0001, and the qualified VRO window follows Decision 0002.

Acceptance requires the two receiver gate connections in the saved die and its reference netlist, tests for both driven states and release, and extracted current and frequency controls. The fixture must identify this bond separately from RO_OUT and READY. [Die pad table](die-plan.md) · [Measurement procedure](selection-readout.md) · [Receiver circuit](../design/ro-isolation/README.md)
