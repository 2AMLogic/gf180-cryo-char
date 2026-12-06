# Analog selection path

The analog selection path of issue #90, in its three PRs. The
[bus interface](#buses-and-pads) is the contract that connects a selected
structure to the nine north analog pads: which bus each terminal of every
selection code lands on, what the pins are called, the metal the pins and
the buses are drawn on, and the pitch and order of the bus tracks.
`bus-interface.json` is the form the generators read. The
[switch banks](#switch-banks) are that contract as layout: one
transmission-gate leaf and 29 placeable bank macros, generated and verified
by `switch_banks.py` and recorded in `switch-banks.json`. The
[routing](#routing-to-the-pads) places the banks under the north edge and
connects them to the pads and to the four MIM specimens, extracted and
recorded in `routing.json` by `route.py`. All three implement
the pad order of [`spec/die-plan.md`](../../spec/die-plan.md) and the
terminal table of [`spec/selection-readout.md`](../../spec/selection-readout.md)
and change nothing in `spec/`. The structure macros of #83-#88 draw their
force/sense pins against the interface and connect to the banks' DUT pins;
the top netlist (#91) names its nets from it.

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
  p-substrate at VSS and has no pin. P-channel plate 418: `F1_418` the gate,
  `F2_418` the strapped S/D/B on an N-well of its own. Overlap cell 424:
  `F1_424` the gate, `F2_424` the common S/D, its body the substrate. 422 and
  the p-channel overlap cells 427-429: `F1`, `F2` and `F3` of the code, the
  last its isolated N-well.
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
N-well of its own) keep pair 4, as the seven p-channel N-well bodies of the
capacitor bank (422, 427-429, 439-441, `moscap_body`) keep pair 3; its
p-channel plate 418 (`moscap`) keeps its strapped S/D/B, on an N-well of its
own, on pair 2. The map forbids a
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
`CUT` is empty. It held 418 and 427-429, the four `npfet_01v8` codes, until
Decision 0003 confirmed them as `pfet_03v3` and #191 built them, and
`test_bus_interface.py` checks the set and its reasons against
`design/moscap/geometry.json`. A
dropped, cut or reserved address has no pin anywhere in the design.

A cut is recorded only in `CUT`, never in the map: the target column of a cut
row keeps its built form, so every family generator still reads its kind, and
`Dropped` is the only disposition that column states. `test_bus_interface.py`
refuses a target column that begins with `Cut`.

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
except the 511 strap; no reserved address has a pin. `test_bus_interface.py`
runs it on the reference model the contract itself describes, which shows
the probe accepts that path and rejects a shorted bus, a sense branch on the
bank side, a wire in place of a switch and a pin on a reserved code: a test
of the probe. `test_switch_banks.py` runs it on the extracted switch banks
below, which is the layout evidence.

## Switch banks

`switch_banks.py` builds the banks from `bus-interface.json` and proves
them; `switch-banks.json` is the record and `switch_banks.gds` the stream,
with every macro also present as a `banks/sw_bank_NN.lef` abstract and its
`klt.socket/1` descriptor. The switch is the two-transistor reference of
[`spec/switch-reference.spice`](../../spec/switch-reference.spice): one
`nfet_03v3` and one `pfet_03v3`, W = L = 1 µm, one finger, AD = AS = 0.5 µm²
and PD = PS = 3 µm, drawn by the PDK's own `mos_array` PCell with a tap ring
around each device. The script reads those cards from the spec file, so the
reference netlist and the layout cannot drift from it. The NMOS gate and body
sit on `vss` and the PMOS well on `vdd`, the deck's off state; every switch in
every bank is at the reference geometry. That is the spec's *reference
leakage control*, not a sizing: the ring force switch is to be sized from
the observed peak current, which does not exist yet, and this port keeps the
reference geometry everywhere rather than invent one.

### The leaf

`sw_tg` places the PFET mirrored beside the NFET so the two drains face each
other between the tap rings. Both sources leave at the bottom edge on
Metal2 (`a`, the bank side), both drains join on one spine between the rings
(`b`, the DUT side), and each gate lands on its own Metal2 stub (`gn`, `gp`)
where the bank's control strap arrives. The NMOS tap ring reaches the bottom
edge on Metal1 (`vss`) and the PMOS well ring the top edge (`vdd`). The leaf
is 11 × 5.5 µm and routes on Metal1 and Metal2 only.

### Floorplan

A bank is a grid of switches. Every populated member gets a column, the
isolation switches the column after the last one, and every force/sense pair
a slot: the force switch fills the lower half of the slot, the sense switch
the upper half, mirrored. For a shared-contact class the two DUT-side spines
are joined by a Metal2 strap across the interface, so the sense branch leaves
from the DUT side of the force switch; a Kelvin class leaves the two apart
and gives each its own pin. The short calibration 511 is strapped the same
way, which is the spec's short metal strap; 510 stays open.

Each bank-local bus is one straight Metal2 run: the force track above every
channel's centre line, the sense track below it, so a `F{k}_B{bank}` track
collects the source branches of every force switch on that pair and nothing
else. The control straps are Metal3: `men<m>` over the NFET gates and
`men_b<m>` over the PFET gates of member `m`'s column, `ben` and `ben_b`
over the isolation column. Every DUT pin and the bank's global buses leave
on Metal2 pads along the top edge, each on its own Metal3 riser through the
fill band; the controls leave along the bottom edge; `vdd` is the west pad
and `vss` the west and east pads. The pin layer is the contract's Metal2.

### Controls

A transmission gate needs both polarities, and the selector registers only
the one-hot `bank_enable[63:0]` and `member_enable[15:0]`. The banks take
the complements as pins and the decoder owes them: `ben`/`ben_b` per bank
from `bank_enable[addr >> 4]`, `men<m>`/`men_b<m>` from `member_enable[m]`,
shared by every bank because the isolation switch is what selects the bank.
No logic is placed inside the banks; #119 tracks the decoder change.

### What was checked

Every bank: `klt lvs` matches `switch_banks.spice` with W and L compared on
both devices and every pin corresponding by name; the native GF180D deck
(`gf180mcu.drc`, variant D, all decks) reports zero violations across its
763 categories on the filled macro, and the curated deck is clean; `klt
extract` reads every transistor at the reference card's W, L, AD, AS, PD and
PS, every NMOS body on `vss` and every PMOS body on `vdd`; the extracted
netlist passes the probe against the interface narrowed to that bank; the
abstract covers every pin. The complete path, assembled from the 29
extractions joined on the pins the die shares, is 2,664 switches and 5,328
transistors and passes the probe whole. Two faults drawn on bank 00's real
layout are caught by both the probe and LVS: a Metal3 strap between the
`F1_B00` and `S1_B00` tracks (a force/sense short) and a Metal2 wire from a
DUT spine to its source branch (a switch bypassed).

**Landing window.** The fill gets the [pin landing window](#pin-landing-window)
every structure macro runs after its fill (#113, here #150): the bus
interface reaches a pin with one Via2 stub from a 1.0 µm trunk on Metal3, and
the decks merge dummy metal into drawn metal, so dummy fill over a pin is
metal the stub lands on: `DM.n.3` keeps dummy 2.0 µm from drawn metal on its
own layer. The pinned fill kept Metal2 dummy off the pins but covered all
**2,372** pads the 29 abstracts declare with Metal4 and Metal5 dummy at
100 %, all but the 29 west `vss` pads with Metal1 dummy, and the 58 supply
pads with Metal3 dummy.
`switch_banks.py` records the Metal2 pad under every pin label and, once the
fill has run, cuts the window out of `34/4`, `42/4`, `46/4` and `81/4` with
the shared step in [`landing.py`](landing.py): every declared pad grown by
2.5 µm, the trunk's half width plus `DM.n.3`, clipped to the outline, and a
cut piece left under MetalTop's `MT.1` or `MT.4` goes whole rather than
staying as a sliver. The declared pad is the first pad of each net, the
rectangle the socket descriptor and the LEF abstract give the integrator, and
the generator refuses a bank whose abstract declares any other rectangle; the
east `vss` pad, which the descriptor does not name, stays as drawn. On the
0.8 µm exit pitch the pads of a column merge into one strip, so the cut takes
a 3.3 µm-deep band out of the fill along the top and bottom edges of every
column rather than 2,372 holes: 30,106.1 µm² over the 29 banks, 4.41 % of
their 683,047 µm². The
untrimmed fill is the control: 2,372 of 2,372 pads under dummy; the committed
stream has **0 of 2,372** on all four layers and every window clear. The cut
takes Metal1 from at least 50.44 % to at least 46.98 %, Metal3 at its
tightest on `sw_bank_28` from 31.45 to 30.60 %, and Metal4 and Metal5 from at
least 87.01 % to at least 82.94 %, every metal above the fill script's 30 %
bound, which the generator checks after the cut; Metal2 is untouched, its
own-layer halo already keeping it off the pins. Both decks stay clean on the
trimmed macros. Per-bank figures: `landing` in the record, replayed with the
stream checks in CI.

| Bank | Addresses | Members | Slots | Buses | Switches | Outline (µm) | LVS nets / devices / pins |
|---|---|---:|---:|---:|---:|---|---|
| 00 | 1–15 | 15 | 3 | 6 | 96 | 292 × 87 | 91 / 192 / 85 |
| 01 | 16–31 | 16 | 3 | 6 | 102 | 307 × 87 | 96 / 204 / 90 |
| 02 | 32–47 | 16 | 3 | 6 | 102 | 307 × 87 | 96 / 204 / 90 |
| 03 | 48–63 | 16 | 3 | 6 | 102 | 307 × 87 | 96 / 204 / 90 |
| 04 | 64–79 | 16 | 3 | 6 | 102 | 307 × 87 | 96 / 204 / 90 |
| 05 | 80–95 | 16 | 4 | 8 | 134 | 307 × 101 | 115 / 268 / 107 |
| 06 | 96–111 | 16 | 4 | 8 | 136 | 307 × 101 | 116 / 272 / 108 |
| 07 | 112–127 | 16 | 4 | 8 | 136 | 307 × 101 | 116 / 272 / 108 |
| 08 | 128–143 | 16 | 4 | 8 | 136 | 307 × 101 | 116 / 272 / 108 |
| 09 | 144–152 | 9 | 4 | 8 | 80 | 202 × 101 | 74 / 160 / 66 |
| 15 | 249–255 | 7 | 3 | 6 | 48 | 172 × 87 | 51 / 96 / 45 |
| 16 | 256–271 | 16 | 3 | 6 | 102 | 307 × 87 | 96 / 204 / 90 |
| 17 | 272–287 | 16 | 3 | 6 | 102 | 307 × 87 | 96 / 204 / 90 |
| 18 | 288–303 | 16 | 3 | 6 | 102 | 307 × 87 | 96 / 204 / 90 |
| 19 | 304–319 | 16 | 4 | 8 | 134 | 307 × 101 | 115 / 268 / 107 |
| 20 | 320–335 | 16 | 4 | 8 | 136 | 307 × 101 | 116 / 272 / 108 |
| 21 | 336–351 | 16 | 4 | 8 | 136 | 307 × 101 | 116 / 272 / 108 |
| 22 | 352–367 | 16 | 4 | 8 | 122 | 307 × 101 | 109 / 244 / 101 |
| 23 | 368–383 | 16 | 3 | 6 | 102 | 307 × 87 | 96 / 204 / 90 |
| 24 | 384–399 | 16 | 3 | 6 | 102 | 307 × 87 | 96 / 204 / 90 |
| 25 | 400–415 | 16 | 4 | 8 | 134 | 307 × 101 | 115 / 268 / 107 |
| 26 | 416–418, 421–429 | 12 | 4 | 8 | 62 | 247 × 101 | 71 / 124 / 63 |
| 27 | 436–446 | 11 | 3 | 6 | 56 | 232 × 87 | 63 / 112 / 57 |
| 28 | 450–463 | 14 | 2 | 4 | 60 | 263 × 59 | 84 / 120 / 80 |
| 29 | 465–468, 471–474, 478–479 | 10 | 2 | 4 | 44 | 203 × 59 | 72 / 88 / 68 |
| 30 | 480–484, 487 | 6 | 2 | 4 | 28 | 143 × 59 | 40 / 56 / 36 |
| 31 | 510–511 | 2 | 2 | 4 | 12 | 83 × 59 | 22 / 24 / 18 |
| 60 | 968–975 | 8 | 2 | 4 | 36 | 173 × 59 | 60 / 72 / 56 |
| 62 | 994–996, 999 | 4 | 2 | 4 | 20 | 113 × 59 | 28 / 40 / 24 |


The 29 macros take 683,047 µm², 0.68 mm², about 5.3 % of the 3,047 × 4,233
µm core; the density-fill band that lets a standalone macro clear the deck's
density rules is about half of each outline.

### Replay

Use the gf180mcuD variant of open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`
and KLayout CLI on PATH. The script pins KLT 0.9.2, the KLayout 0.30.14
binding and the SHA-256 of the shared GF180 fill script; it builds every bank
twice and requires identical bytes before it checks anything. A full record
or replay is about fifteen minutes on a shared host.

```sh
uv run --script layout/selection/switch_banks.py --pdk "$PDK_ROOT/gf180mcuD" --record
uv run --script layout/selection/switch_banks.py --pdk "$PDK_ROOT/gf180mcuD"
python3 -m unittest discover -s verification -p test_switch_banks.py
```

Pass `--fill-script /path/to/fill_partitions.py` for an offline build and
`--only N ...` to build and check single banks.

## Pin landing window

`landing.py` is the step every structure macro runs after its density fill so the
stubs above can land (issue #113). The decks merge dummy metal into drawn metal
and `DM.n.3` keeps dummy 2.0 µm from drawn metal on its own layer, so dummy fill
over a pin is a `DM.n.3` violation waiting for the stub. The step grows every
declared pin rectangle by half `width_um` plus 2.0 µm and cuts that window out
of the Metal1, Metal3, Metal4 and Metal5 dummy layers; Metal2 dummy is already
kept off the pin by the fill's own same-layer halo. The precision-resistor
bank (`design/resistors`), the meander and via-chain bank (`design/meanders`),
the oscillator bank (`design/bank`, at its 26 declared Metal2 pads; the ring
and readout cells inside it are covered by the bank's own fill),
`area_diode_bank` (`design/diodes`, #148; its 9 bank pads and every specimen
pad, trim on by default and `--no-trim` the untrimmed control, in the
[diodes README](../../design/diodes/README.md#physical-verification)),
`isofet_bank` (`design/isolated-fets`, #171; its 2 Metal2 supply pads at the
perimeter corners, trim on by default and `--no-trim` the untrimmed control, in
the [isolated-FET README](../../design/isolated-fets/README.md#physical-verification))
and the 29 switch banks above (at their 2,372 declared pads on 0.8 µm pitch,
where the pads of a column merge into one strip) apply it.

## Routing to the pads

`route.py` builds `selection_top`, the die-level cell of the selection path in
the coordinates of the configured frame, and proves it; `routing.json` is the
record and `routing.gds` the stream. It places the 29 banks of
`switch_banks.gds`, draws the 13-track trunk of the interface in the channel
between the core and the pad ring, connects all bank bus pins through shared
Metal4 risers, lands every bus on its pad's core-side fingers, and routes
bank 28's eight MIM DUT pins to the four MIM specimens of the five-macro
stream, placed as their LEF pin rectangles (`mim-abstract.json`, read from the
stream's `floor/mim.lef`). It changes nothing in `spec/`, in the interface or
in the banks.

The proof is `route_verify.py`, the sibling `route.py` loads once the stream is
written (so `--build-only` never needs it): the extractions, the probe and its
fault controls, the sense-bus clearance, both DRC decks and the off-branch
loading, reading the builder's geometry rather than a copy of it.

### Floorplan

The carrier's Metal5 package labels assign the first two analog pads in reverse numerical order from west to east. F1 uses `analog_PAD[0]` at x = 668.5 µm and S1 uses `analog_PAD[1]` at x = 488.5 µm (pad origins). The router reads all nine positions and eight Metal2 fingers per pad from [the carrier readback](pad-access.json). Each labelled landing must cover its eight fingers for the first 0.5 µm inside the cell and clear every other analog pad. To repeat the readback on the five-macro GDS used by the wafer.space precheck, run `python -m layout.selection.pad_access chip_top.gds`. [Carrier precheck record](https://github.com/2AMLogic/gf180-cryo-char/pull/251)

| Element | Placement (µm) |
|---|---|
| Trunk | 13 Metal3 tracks at 5 µm pitch, starting at y = 4679. The five GUARD tracks span x = 488 to 3483. Each force and sense track ends 0.5 µm beyond its outermost via centres. |
| Pad landings | a Metal2 bar across the eight ASIG5V fingers of each pad, 0.5 µm into the pad cell at y = 4746; one Metal2 stub per pad with a Via2 where it meets its tracks (GUARD's stub takes all five) |
| Bank rows | Two rows span the north edge, with their pin edges at y = 4660 and 4555. Seven more banks extend the column at x = 1777–2084 down to y = 3709. Bank 28 sits at the west end of the north row. The 247 µm bank 26 sits at the east end of the north row, x = 3138–3385, above bank 27; bank 60 sits at x = 1592–1765 above bank 30. |
| West margin | The eight MIM routes leave bank 28 through the channel at x = 442–490. |
| MIM specimens | Codes 454 and 455 flank the central bank column at x = 490 and 2096. Their south edges align at y = 3419.8. The 12 µm routing channel above 454 carries eight Metal3 tracks at 1 µm pitch. The taller 455 extends 3.8 µm into the channel below its top-plate route. Codes 452 and 453 sit below the central column at x = 1787 with a 26 µm gap between them. |

The tight rectangle around all 29 banks and four MIM specimens measures
**2896.0 × 1240.2 µm**. The bank outlines and full MIM LEF footprints occupy
3.4128744 mm². The tighter channels and common south edge of the large
capacitors reduce the empty area from 0.2421008 to **0.1775046 mm²**, or **4.94%** of the
rectangle. The regression test reads the instance placements from `routing.gds`
and checks the unrounded fraction against 5%.

![The 29 switch banks and four capacitor footprints occupy 95.06% of their bounding rectangle along the north edge of the shuttle floorplan.](figures/compact-selection.png)

The drawing shows the placement before #191 moved bank 26 to the east column.

Bank 26 is the one bank that changed size when codes 418 and 427-429 were
built: 247 µm wide instead of 187 µm. At its former F1 axis it started at
x = 1525 µm, 56 µm into bank 25, and the 188 µm that the two 4 µm gaps leave
between banks 25 and 06 holds neither it nor the 232 µm bank 27. It therefore takes the 342 µm slot at the
east end of the north row, the only one that fits it. Bank 27 drops to the
second row beneath it and bank 60 (173 × 59 µm) takes bank 26's former slot
above bank 30. The east column's F1 axis moves 15 µm east, to x = 3356 µm,
which keeps the 4 µm gap from bank 62 and leaves 95 µm to `X_END`. No row
changes height, so the central column, the seven rows below it and the four
MIM positions are untouched.

The 29 banks form eleven columns. Each bank makes a short Metal2 connection to
a Via2/Via3 stack above its north edge. Banks in the same column align their
F1 pins, so each bus needs one vertical Metal4 wire and one trunk via per
column that uses it. The 184 bank connections reach the trunks on 76 shared
wires. The central column shares nine banks' risers. Bank 28 breaks out to
the west above the north row. The two northern rows use a 4 µm gap for their
bus vias. The seven banks between the large capacitors retain 16 µm between rows.

| Routed signal geometry | Original placement (`6b9e217`) | First shared columns (`c808ad5`) | 6.63% open | 4.84% open | 4.94% open |
|---|---:|---:|---:|---:|---:|
| Eight horizontal Metal3 trunks | 20.203 mm | 15.921 mm | 19.197 mm | 19.197 mm | 20.023 mm |
| Vertical Metal4 bus wiring, coincident shapes counted once | 31.177 mm | 16.876 mm | 16.429 mm | 15.177 mm | 15.274 mm |
| Longest F4 path from pad landing to bank pin | 1926.7 µm | 888.7 µm | 1474.7 µm | 1468.7 µm | 1836.7 µm |
| Longest S4 path from pad landing to bank pin | 1747.5 µm | 709.5 µm | 1295.5 µm | 1289.5 µm | 1657.5 µm |
| Sum of extracted bus-to-ground capacitances | 3.407 pF | 2.248 pF | 2.451 pF | 2.375 pF | 2.439 pF |

The last column is longer on F4 and S4 because bank 26, which carries pair 4,
now sits at the east end, 368 µm beyond the outermost pair-4 riser of the
placement before it. The capacitance figures use the same KLT 0.9.2 GF180 lumped extraction on
the pin-only routing view with `metal_top=11K`. `pin_only_bus_capacitance` records each bus's effective
ground capacitance and modeled vertical-overlap coupling in fF. Device, powered
pad and fixture loading require separate measurements.

Bank 28's MIM routes use Metal3 to cross the west margin and run east toward
the specimens. The two approaches to 453 pass outside those of 452 to reach
the lower specimen. The bottom plates connect on Metal3. Each top-plate approach
uses Metal4 to cross the horizontal supply stripes and rises to Metal5 at
each force and sense contact. This keeps the long approaches clear of the
power mesh.

### Five-macro power-grid clearance

The full Metal4 and Metal5 rail shapes from the connected five-macro OpenROAD
trial are in `trial-grid.gds`. The export used the recorded LEFs for both PDK
revisions and the local `openroad/orfs` image at `sha256:80baaa1948a240f8d394f03d80ff1762e86dd3810205dac2b9ce41896df94774`.
The two-case replay matched every field of the controller-integration evidence
except the local tool's version string (`unknown`). On the previous layout, the routed metal overlapped
VDD or VSS at 27 places on Metal4 and 30 on Metal5. The routing replay checks
the revised stream against both supplies with a 1 µm clearance for drawn
metal and the 2 µm dummy-metal clearance. Across the banks and MIM approaches
it also reserves the continuous stripe lanes through the former MIM locations,
including the areas exposed by moving the large specimens. The placed bank
copies have 18 signal-riser windows and cut their Metal4/Metal5 fill around the
power grid. The stream tests compare the bank hierarchy to the source after
accounting for these fill cuts.

To recreate the reference grid, add `--connected-shapes /tmp/connected.txt`
to the controller-integration replay, then run the following from the repo root.
The trial checks the controller grid and four MIM outlines. The pad-frame
power extensions and full-die fill are checked on the assembled die.
[Controller-integration replay](../../flow/controller-integration/README.md#replay)

```sh
uv run --no-project --with klayout==0.30.14 python layout/selection/trial_grid.py /tmp/connected.txt /tmp/trial-grid.gds
cmp /tmp/trial-grid.gds layout/selection/trial-grid.gds
```

### Extraction and probe

The transistor extraction of 29 filled banks does not finish on this host
inside `klt extract` (`--abstract-cells` and `--hierarchical-cells` both stall
in device extraction past nine minutes; [2AMLogic/klayout-tools#8419](https://github.com/2AMLogic/klayout-tools/issues/8419)),
so the record is hierarchical. `klt extract` runs on a byte-reproducible pin-only sibling of
`selection_top`, each bank reduced to its recorded pin pads and labels, which
extracts in two seconds; and every windowed bank of `routing.gds` is extracted
in place as its own top. In the combined model a bank's global bus, `vdd` and
`vss` pins carry the bank number (`F1@05`), so the complete path joins banks
through the routed metal only and never through a shared name. The probe
passes on it: 2,226 top nets, 5,328 devices, 2,664 switches.

| Evidence | Result |
|---|---|
| Buses | one extracted net per bus from its landing to every bank that carries the pin: F1/S1/F2/S2 30 positions each (29 banks and the landing), F3/S3 24, F4/S4 12, GUARD the landing alone |
| MIM specimens | each of the eight nets carries bank 28's DUT pin and its approach label; the net traced from the DUT pad through the stream covers both pin rectangles of its specimen |
| Controls | Cutting the shared F1 riser disconnects banks 05 and 24. Bridging F1 to S1 triggers 30 probe violations. |
| Sense clearance | The nearest drawn metal lies **1277.380 µm** from the trial decoder and **812.940 µm** from the trial oscillator. Both minima occur at (1766.2, 3421.8) µm on the Metal5 contact of `F1_454`. The check traces S1–S4 from the pad landings and all eight MIM DUT nets from the pin rectangles. |
| Native DRC | 771 categories; the eight whole-top density rules alone (DCF.1b, M1.4–M5.4, MT.3, PL.8), which the die fill sets; a control pair of Metal2 lines 0.1 µm apart is reported as M2.2a |
| Curated DRC | clean |

### Loading against the readout budget

The spec asks for every physically connected off branch a selected terminal
looks into. From the extracted tree: on each of the terminal's buses, the
isolation switches of the other banks on that bus and the other member
switches of its own bank, and the same on the sense bus for a shared-contact
class. The record multiplies that population by the committed single-branch
controls at their worst condition (the deck's off controls, FF/125 °C, far
terminal at 3.3 V: 42.28 pA DC into the instrument; one branch, 12.00 pA AC)
and sets the result against the class allocation. It is a bound from the
extracted population and the recorded controls, not a whole-tree simulation;
that simulation with mismatch Monte Carlo is the remaining step.

| Measurement class | Worst code | Bank | Off branches | Loading | Allocation | | Verdict |
|---|---:|---:|---:|---:|---:|---:|---|
| FET drain, gate or body (array n-channel) | 16 | 01 | 246 | 10.4 nA | 5 fA | ×2.1e6 | miss |
| FET drain, gate or body (p-channel, isolated) | 96 | 06 | 296 | 12.5 nA | 5 fA | ×2.5e6 | miss |
| Area diode I–V | 450 | 28 | 164 | 6.9 nA | 5 fA | ×1.4e6 | miss |
| Area MOS C–V | 417 | 26 | 78 | 936 pA | 3.5 pA | ×267 | miss |
| Area MOS C–V | 418 | 26 | 150 | 1.80 nA | 3.5 pA | ×514 | miss |
| Overlap MOS C–V | 422 | 26 | 202 | 2.42 nA | 18 pA | ×135 | miss |
| MIM C–V | 452 | 28 | 164 | 1.97 nA | 4.1 pA | ×480 | miss |
| Precision poly R | 456 | 28 | 164 | 1.97 nA | 4.9 pA | ×402 | miss |
| Metal line R | 465 | 29 | 148 | 1.78 nA | 13 pA | ×137 | miss |
| Via-chain R | 478 | 29 | 148 | 1.78 nA | 74 pA | ×24 | miss |
| RO VRO current | 482 | 30 | 132 | 5.6 nA | 100 nA | ×0.06 | within |

Every DC class misses by the ratio the single-switch controls already
showed, carried to the whole tree; every C–V and resistance class misses by
two orders of magnitude. Each miss is recorded by code, bank, condition and
sign in `routing.json` and is not waived: the per-branch current is the
reference switch's at the reference geometry, which the issue forbids
changing here, and the die's matched-blank calibration is what the spec
says closes the gap. The record also carries the drawn length of every net
by layer (`F1` uses 2,665.5 µm of Metal3 and 2,178 µm of Metal4) for the resistance
extraction.

### What is name-joined, and what is open

`vdd`, `vss` and the member controls join by name in the model: the supplies
are not routed here (the supply grid is #91's integration) and the decoder
routes the controls (#119, #124). The pad cells are not instantiated; the
landings sit on the fingers' core-side ends at the frame's pad positions, and
the die assembly places `gf180mcu_fd_io__asig_5p0` over them. The decoder and
oscillator regions are the two recorded placements, not placed macros.

### Replay

Use the pinned gf180mcuD variant and KLayout CLI on PATH; a record or a
replay is about three minutes on a shared host.

```sh
uv run --script layout/selection/route.py --pdk "$PDK_ROOT/gf180mcuD" --record
uv run --script layout/selection/route.py --pdk "$PDK_ROOT/gf180mcuD"
python3 -m unittest discover -s verification -p test_routing.py
```

`--mim-lef path/to/floor/mim.lef` rewrites `mim-abstract.json` from the
stream's input archive. The `--build-only` option verifies that the two builds produce identical bytes and checks the physical pad landings before writing the stream.

## Not in this directory yet

The whole-tree simulation of the routed path with mismatch Monte Carlo and
the die fill that sets the eight whole-top densities; the structure families
themselves (#83-#88), oscillator banks (#89), the decoder and supply routing,
die-level DRC and LVS (#91).

The corrected package landing build and a full second extraction and DRC replay both completed in project runner job `cryo90-selection-package-replay-20261204a-s00`. The resulting selection GDS has SHA-256 `264e61b39e66361f98258e46529c4d110eafef627c284579b6299de8753f2d01`.
That stream, with the 8-member bank 26 at its former column, is the selection
the committed carrier trials consumed and keep a copy of
(`flow/shuttle-stream/earlier-selection/`). #191 re-recorded the routing with
the 12-member bank 26 at the east column: selection GDS SHA-256
`89ea25b6e3cc98632905b4b3974653ea17680152459375f2760c4bcf54f797eb`.
