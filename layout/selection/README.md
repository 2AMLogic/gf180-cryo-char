# Analog selection bus interface

The contract that connects a selected structure to the nine north analog
pads: which bus each terminal of every selection code lands on, what the
pins are called, the metal the pins and the buses are drawn on, and the
pitch and order of the bus tracks. `bus-interface.json` is the form the
generators read; this page is the same contract in prose. It implements
the pad order of [`spec/die-plan.md`](../../spec/die-plan.md) and the
terminal table of [`spec/selection-readout.md`](../../spec/selection-readout.md)
and changes nothing in `spec/`. Issue #90, first of its three PRs; the
structure macros of #83-#88 draw their force/sense pins against this file,
the switch banks (#90) connect to them, and the top netlist (#91) names its
nets from it.

## Buses and pads

| Track | Bus | North pad | Side | Pair |
|---:|---|---|---|---:|
| 0 | GUARD | analog[8] | guard | - |
| 1 | F1 | analog[0] | force | 1 |
| 2 | S1 | analog[1] | sense | 1 |
| 3 | GUARD | analog[8] | guard | - |
| 4 | F2 | analog[2] | force | 2 |
| 5 | S2 | analog[3] | sense | 2 |
| 6 | GUARD | analog[8] | guard | - |
| 7 | F3 | analog[4] | force | 3 |
| 8 | S3 | analog[5] | sense | 3 |
| 9 | GUARD | analog[8] | guard | - |
| 10 | F4 | analog[6] | force | 4 |
| 11 | S4 | analog[7] | sense | 4 |
| 12 | GUARD | analog[8] | guard | - |

The pad order is the ratified one. Force and sense are separate branches:
`sense_contact` in each class says whether a structure brings its own sense
contact (Kelvin: `separate`) or whether the sense branch leaves from the DUT
side of the force switch (`shared`). The one GUARD net supplies every guard
track and the banks' guard rings; `sim/readout/guard.spice` is the bench
behind that topology.

## Addresses

The ten-bit selection address is `ADDR[9:0]`. `ADDR[8:0]` is the structure-map
code, `ADDR[9]` the replica bit, `ADDR[9:4]` the decoder bank (0-63) and
`ADDR[3:0]` the member within it (0-15), as `rtl/selector.v` partitions them.
Precision resistors (456-463) and the four retained ring libraries (482, 483,
484, 487) place a second specimen at code + 512; nothing else does.

## Pin names

Every pin is `{bus}_{address}` with the address in exactly three decimal
digits, so a pin address is at most 999 although the selection address is ten
bits:

| Net | Name | Example |
|---|---|---|
| Pad net, top level | `{bus}` | `F1`, `GUARD` |
| Bank-local bus, between the isolation switch and the member switches | `{bus}_B{bank:02d}` | `F1_B02` |
| DUT pin, shared by the structure macro and the switch bank | `{bus}_{address:03d}` | `F1_045`, `S1_968` |

The 999 bound is recorded, not an accident of the present map: `probe.py` and
the tests parse three digits, and `bus_interface.py` refuses to generate a pin
above 999, so a class with a replica takes codes up to 487. The largest
connected address is 999 (ring 487 + 512); restoring a ring code from 488-493
with its replica would land at 1000-1005 and takes a contract change, not a
silent fourth digit.

A DUT pin is named for the bus pair and the contact role, so the name carries
its destination:

- Array n-channel FET, code 45 (bank 2, member 13): `F1_045` is the drain,
  `F2_045` the gate, `F3_045` the source; the body is the p-substrate at VSS
  and has no pin. Each is one contact; the force switch from `F{k}_B02` and
  the sense switch to `S{k}_B02` both attach to it. Array p-channel FET, code
  305: `F1_305`, `F2_305`, `F3_305` and `F4_305`, the last its own N-well.
  Isolated FET, code 401: the same four, `F4_401` its contacted LVPWELL in a
  DNWELL.
- Precision resistor, code 456 and its replica: `F1_456`, `S1_456`, `F2_456`,
  `S2_456` and `F1_968`, `S1_968`, `F2_968`, `S2_968`. Force and sense are
  separate contacts inside the force connections.
- Ring, code 482: `F1_482` is VRO, `F2_482` the local ground return. `en` and
  `out` are not bus pins (#89).
- MOS capacitor, code 417: `F1_417` is the gate; the strapped S/D/B is the
  p-substrate at VSS and has no pin. Overlap cell 424: `F1_424` the gate,
  `F2_424` the common S/D, its body the substrate. 422: `F1_422`, `F2_422`
  and `F3_422`, the last its isolated N-well.
- Code 511: the DUT-side `F{k}_511` and `S{k}_511` are joined by the short
  strap, on purpose. Code 510 leaves them open.

Per class, the JSON lists the terminal roles and their bus; `X` on the
isolated FETs and every supply tie (DNWELL pickup to VDD, guard to VSS,
well ties) are outside this interface. An array n-channel FET's body is the
chip's p-substrate, tied to VSS on its bank's one `VSS` pad; the isolated
NMOS body is `F4_{code}` through the buses and is not the substrate. A
class's `vss_roles` are the terminals it holds at VSS instead of on a bus:
only an n-channel body is the chip's p-substrate, so the array banks' 176
n-channel codes (`fet_substrate`: 1-80, 249-304, 361-400) carry bus pins for
D, G and S alone, and the MOS-capacitor bank's three n-channel plates
(`moscap_substrate`: 417, 421, 423) carry a bus pin for the gate alone and
its nine n-channel overlap cells (`moscap_substrate_body`) for the gate and
the common S/D. The array banks' 128 p-channel codes (`fet`, each body in an
N-well of its own) keep pair 4, as the four p-channel N-well bodies of the
capacitor bank (422, 439-441, `moscap_body`) keep pair 3. The map forbids a
selection switch on the substrate, and `test_bus_interface.py` checks the
twelve tied landings against `design/moscap/geometry.json` and the array
split against `design/array-banks/interface.json` and the banks'
`array_*.spice` references.

## Status of every code

`codes` holds one entry for each of 0-511. `built` codes carry their pins;
`dropped` codes quote the map's reason; `reserved` covers 0 and 494-509;
`calibration` covers 510 and 511 with `wiring` `open` or `short`. A code cut
from the build is listed in `CUT` in `bus_interface.py` with its reason, which
makes it `cut` with no pins: the address stays reserved and the selector's
`CUT_PATHS` synthesis mask is set to match when the controller is rebuilt.
`CUT` holds 418 and 427-429, the four `npfet_01v8` codes the MOS-capacitor
bank withholds pending the map's source review, and `test_bus_interface.py`
checks the set and its reasons against `design/moscap/geometry.json`. A
dropped, cut or reserved address has no pin anywhere in the design.

## Tracks

| Property | Value | Source |
|---|---|---|
| Pin layer, every macro's F/S/GUARD pin | Metal2, `36/0` | `gf180mcu_fd_io__asig_5p0.lef`: the pad's core-side access is eight Metal2 fingers, 2.54 µm wide on a 5.68 µm pitch; Metal3-5 are obstructed behind the bondpad |
| Trunk layer, the bus run along the north edge | Metal3, `42/0` | one Via2 (`38/0`, 0.26 µm) from the pad fingers and the bank pins |
| Width, space, pitch | 1.0, 4.0, 5.0 µm | chosen; the 13-track bundle is 61 µm wide, narrower than one 75 µm pad |
| Deck rules, Metal2 and Metal3 | width 0.28 (M.1), space 0.28 (M.2a), 0.3 to wide metal (M.2b), area 0.1444 µm² (M.3) | `rule_decks/metal.rb`, open_pdks `f6eeac7`, variant D |
| Metal2 thickness, height | 550 nm, starting 2.01 µm above the substrate | `tech/d25` |

The order interleaves GUARD so that each bus has GUARD on one side and its
equipotential partner on the other; no two differently biased buses are
adjacent. That is the geometry the shared-guard analysis assumes: a guard
tracking one terminal leaves the full bias across every other terminal's
guard insulation, and that insulation is GUARD, not another bus. The track
index increases with the analog pad index along the north edge, so the
fan-out to the pads never crosses. Pad centres are read from the configured
frame GDS (`layout/die.json`); this contract fixes order, layer and pitch,
not coordinates.

The pitch is not the minimum rule. First order, without fringing, two
parallel Metal2 tracks couple by `ε t L / s`: about 68 fF per millimetre at
the 0.28 µm minimum space, 4.7 fF at 4.0 µm and 1.9 fF at the 10 µm that
separates two neighbouring pairs. The area-diode C–V allocation in the
readout spec is 2.2 pA, 3.5 fF at 10 kHz and 10 mV RMS. These are estimates
that justify the choice; the extracted numbers from the routed tree replace
them in the third PR, and a miss is recorded, not waived.

## Using it

```python
from layout.selection import bus_interface

interface = bus_interface.load()
for address, pins in interface["codes"]["456"]["pins"].items():
    bank = int(address) >> interface["addressing"]["bank_shift"]
    ...  # F1_456 .. S2_456 reach bank 28, F1_968 .. S2_968 reach bank 60
```

Regenerate after a spec change or a recorded cut, and replay in CI:

```sh
python3 -m layout.selection.bus_interface          # rewrite bus-interface.json
python3 -m layout.selection.bus_interface --check  # exit 1 on any byte difference
python3 -m unittest discover -s verification -p test_bus_interface.py
```

## Connectivity probe

`probe.py` checks a flat model of the path, `{"nets": [...], "switches":
[...]}`, against the interface: every connected terminal reaches its force
bus and its sense bus from the DUT side of its force switch through exactly
one switch each and nothing else; every populated bank reaches each bus it
uses through one isolation switch; no net joins a force side to a sense side
except the 511 strap; no reserved address has a pin. The second PR feeds it
the switch banks' extracted netlist. Until then the tests run it on the
reference model the contract itself describes, which shows the probe accepts
that path and rejects a shorted bus, a sense branch on the bank side, a wire
in place of a switch and a pin on a reserved code. That is a test of the
probe, not layout evidence.

## Pin landing window

`landing.py` is the step every structure macro runs after its density fill so the
stubs above can land (issue #113). The decks merge dummy metal into drawn metal
and `DM.n.3` keeps dummy 2.0 µm from drawn metal on its own layer, so dummy fill
over a pin is a `DM.n.3` violation waiting for the stub. The step grows every
declared pin rectangle by half `width_um` plus 2.0 µm and cuts that window out
of the Metal1, Metal3, Metal4 and Metal5 dummy layers; Metal2 dummy is already
kept off the pin by the fill's own same-layer halo. Both the precision-resistor
bank (`design/resistors`) and the meander and via-chain bank (`design/meanders`)
apply it; the other macros that carry Metal2 pins (`ro_bank` and the ring and
readout cells inside it, `area_diode_bank`, and the supply pins of `isofet_bank`)
are measured in #125 / #113 and await the same step.

## Not in this contract

Switch sizing and the bank generators (second PR); the routing tree, the
sense-to-decoder clearance measured from the GDS, and the extracted
comparison against the readout budget (third PR); the structure families
themselves (#83-#88), oscillator banks (#89), die-level DRC and LVS (#91).
