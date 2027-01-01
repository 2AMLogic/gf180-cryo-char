# The device characterization block for the shared Run 3 die

Issue #405. One pad-free hard macro, `cryo_char_block`, that the shared die
([2AMLogic/gf180-ws-run3](https://github.com/2AMLogic/gf180-ws-run3), issue #3
there) places in the `cryo-char` region of its floorplan: x 0–3,048 µm and
y 3,238–4,238 µm from the core origin, 3,048 × 1,000 µm, provisional. The
block's origin is its south-west corner.

## The contract

`contract.json` is the interface the shared die reads; it pins the shared-die
commit it was read against (`c23f4003`, `floorplan/regions.csv` and
`docs/pad-table.md`).

| | |
|---|---|
| Top cell | `cryo_char_block` |
| Outline | 3,048 × 1,000 µm, origin (0, 0), 1 nm database |
| Macros | 43: the readout controller, the 29 selection switch banks, MIM specimens 452 and 453, the eleven specimen banks; beside them the receiver's two standard cells |
| Pins | 28: 9 on the north edge, 17 on the south, VSS and VDD as rings |

| Pin | Side | Layer | Direction | Goes to | Connected inside the block |
|---|---|---|---|---|---|
| S1, F1, F2, S2, F3, S3, F4, S4, GUARD | N, west to east under the shared die's north pads | Metal4 | INOUT | the shared measurement bus | not yet: the bus trunk and the bank risers are not routed |
| RO_OUT, READY | S | Metal2 | OUTPUT | `bidir[0]`, `bidir[1]` | yes, to `ctrl.ro_out`, `ctrl.ready` |
| CLK, RST_N | S | Metal2 | INPUT | `clk_pad`, `rst_n_pad` | yes, to `ctrl.clk`, `ctrl.rst_n` |
| ADDR[0:9], MEAS_EN, RO_EN | S | Metal2 | INPUT | the select register, on die | yes, to the controller's own pins |
| RO_READ | S, under the ring bank | Metal2 | INPUT | the select register's `SEL1[4]`, on die | yes, to `dut_ro_bank.read` and the inverter `ro_mode_inv`, which makes `read_b` |
| VSS | ring flush with the boundary; pin segments on the east and west sides | Metal5 | GROUND | the template's ground pads | the ring only: the macros' VSS is not strapped yet |
| VDD | four edge tabs per east and west side, connected by Via4 to the inner ring | Metal4 | POWER | the template's supply pads | the ring only |

The south pins sit where the controller's own pins are: each is a Metal2 stub
from the controller pin it is bound to (`contract.json`, `bound`) straight
down to the south edge, 0.28 µm wide at the controller's 1.1 µm pitch. The
shared die continues each one on Metal2 from below. `RO_READ` follows the
same rule 330 µm further west: its stub rises from the south edge into the
ring bank's own `read` pin, under that pin's label, at x = 599.72–600.00 µm.

Supplies: VDD is the 3.3 V nominal core supply and the isolated-NMOS deep-Nwell
pickup potential; VSS is the common return. The block is pad-free, so DVDD and
DVSS are not its pins; the shared die ties them to VDD and VSS at the pads.
`contract.json` records how each macro's supply pins bind to the two rails;
the oscillator bank's `vprog` is VDD and its `vsub` is VSS, while its `vss` is
the isolated local return that selection pair 2 measures, not the block's VSS.

Each VDD tab is 4 µm wide on Metal4. It passes under the Metal5 VSS ring
and reaches the VDD ring through four Via4 cuts, centered 22 µm inside the
edge. VSS accepts a Metal5 stripe directly at the edge. A fixture extending
2 µm wide stripes from outside both edges to all 16 published ports had
zero violations on the pinned GF180D `all,-antenna,-density,-cup` selection.

Each 3 µm wide north bus pin crosses both Metal5 rings. The nominal plate
terms are 1.417 fF to VSS and 0.472 fF to VDD. Their sum, 1.889 fF,
gives a lower bound of 1.19 pA at 10 kHz and 10 mV RMS with both rails
at AC ground. The extraction omits edge fringe. An additional 1.61 fF
would consume the entire 2.2 pA area-diode allocation at the pin alone.
The plate term plus one nominal open switch already draws about 2.82 pA.
The area-diode C–V range awaits qualification on the complete routed path
over process and temperature. [C–V allocation](../../spec/selection-readout.md)

To reproduce the boundary contribution from the repository root with
KLayout 0.30.14 and klayout-tools 0.9.2, extract the top's own metal and
read the bus-to-supply `Ccc_` elements in the SPICE output. The input is the
GDS `manifest.json` names, as `layout.stored` resolves it. If that revision
cannot be read, nothing is extracted and no earlier output is left.

```sh
mkdir -p layout/_work &&
rm -f layout/_work/boundary.gds layout/_work/boundary.spice &&
python - <<'PYTHON' &&
import klayout.db as db
from layout import stored
layout = db.Layout()
layout.read(str(stored.named("block").path))
block = layout.cell("cryo_char_block")
block.clear_insts()
block.write("layout/_work/boundary.gds")
PYTHON
klt extract layout/_work/boundary.gds --deck gf180mcu --parasitics --top-cell-pins \
    -o layout/_work/boundary.spice
```

**Oscillator mode control.** The standalone package drove the ring bank's
receiver controls (`read`, `read_b`) from `bidir[2]`. On the shared die that
pad is SPI_SCLK, so no pad drives them. [Decision 0005](../../spec/0005-oscillator-receiver-mode.md)
(status: proposed) names the source: select-register bit `SEL1[4]`, the
`ro_read_o` output of the shared die's `sel_reg.sv`, reset 0 = current mode.
The block now carries it (`layout/block/receiver.py`, #257). `RO_READ` is a
south input bound to `dut_ro_bank.read`. In the margin under the bank one
controller-supply GF180 7-track `inv_1` (`ro_mode_inv`) makes `read_b`: its
input faces the `RO_READ` stub across a Metal2 arm, its output stripe stands
under the bank's `read_b` pin, and a `filltie` (`ro_mode_tap`) abuts it for
both well taps. Via1–Via4 stacks on the tap's followpins land on the VSS and
VDD rings overhead. `RO_EN` is untouched: `ctrl.ro_en` still starts the
selected ring in either mode. The target uses pair 1 for VRO and pair 2 for
local return. In shared-die release A.5, a buffer connects `ro_read_o` to
`RO_READ`. [A.5 wiring](https://github.com/2AMLogic/gf180-ws-run3/blob/A.5/src/chip_core.sv#L124-L235)

The root block's `contract.json` records `status: bound-unratified`. Decision
0005 ratification, the specimen and supply routes to `RO_OUT`, and verification
of divided-frequency readout remain open for this block.

## What fits, and what the full set needs

`fit.py` rebuilds `fit-study.json` from the catalogue and the contract; every
footprint is the master's LEF abstract size.

| Group | Macros | Footprint |
|---|---:|---:|
| Selection banks | 29 | 0.683 mm² |
| MIM 452, 453 | 2 | 0.075 mm² |
| MIM 454, 455 | 2 | 1.471 mm² |
| Readout controller | 1 | 0.062 mm² |
| Specimen banks | 11 | 0.556 mm² |
| All | 45 | 2.847 mm² |

| Scenario | Macros | Footprint | Outline | Footprint share | Fits the region |
|---|---:|---:|---|---:|---|
| `region` (the delivered block) | 43, codes 454 and 455 cut | 1.376 mm² | 3,048 × 1,000 µm | 45% | yes, 77.8 µm north margin |
| `full` | 45 | 2.847 mm² | 3,048 × 1,830 µm | 51% | no |

The perimeter MIMs measure 937 × 781 µm (454) and 941 × 785 µm (455).
Keeping either one requires a dedicated band in the current plan. The
`keep_454`, `keep_455` and `full` placements each measure 3,048 × 1,830 µm
with the specified channels. The fit study's occupancy-scaled density
estimates are 1,377.6 µm for `keep_454` and 1,381.9 µm for `keep_455`; both
exceed the 1,000 µm region. Restoring both moves the 23 upper switch banks
north by 865 µm and requires rerouting their connections.

The earlier carrier placed 4.000445 mm² of masters at 50.21% occupancy.
Applying that density to the current 2.846857 mm² full population gives an
estimated height of 1,860 µm. For the retained population it gives 899.3 µm.
The earlier routing trial left 773 of 1,194 nets open across seven stages.
The 77.8 µm north margin measures clearance above the placed banks. Routing
and power continuity still need verification. [Carrier and routing trial](../../flow/shuttle-stream/README.md#carrier-with-the-eleven-specimen-banks)

The operator accepted the loss of both perimeter C–V sweeps for Run 3.
Codes 452 and 453 both have a perimeter-to-area ratio of 0.10 µm⁻¹, so
their measurements cannot separate the area and perimeter coefficients.
The GF180 perimeter coefficient remains a model assumption for Run 3.
Codes 454 and 455 stay reserved. The delivered controller asserts `READY`
for both. Acceptance of each cut requires re-synthesis with both mask bits
set and a passing test of that address on the rebuilt controller. [Decision 0004](../../spec/0004-run3-block-cuts.md)

Both outlines are placement estimates. The region plan leaves 1.672 mm²
(54.84%) for routing, power and keepouts. The transistor-array routing of #330 is the open
risk, and neither outline includes the shared die's own straps around the
block.

## The floorplan

`floorplan.py` is a fixed plan, not a search. South to north: the **core
band** (controller, the two small MIMs and the specimen banks; the controller
at the south of its column so its pins reach the south edge; the wide meander
bank's column stacks the second MIM, the isolated FETs and the six short
switch banks), a **140 µm channel** for the decoder routes and the power
straps, then the **banks band**: the other 23 switch banks in three rows,
tallest and widest first. The `full` scenario adds a **perimeter-MIM band**
between the two.

## Build, check, replay

Rebuild everything from the committed masters with KLayout Python 0.30.14,
from the repository root:

```sh
PYTHONPATH=$PWD uv run --no-project --python 3.12 --with klayout==0.30.14 \
    python -m layout.block.fit                                   # fit-study.json
PYTHONPATH=$PWD uv run --no-project --python 3.12 --with klayout==0.30.14 \
    python -m layout.block.build --install                       # GDS, LEF, DEF, reference, manifest
```

`build` reads the switch banks, the controller and the MIM specimens from
their committed GDS and rebuilds the eleven specimen banks' routing views
from `design/` (`flow/shuttle-stream/specimen_banks.py`), places them, draws
the boundary pins, streams the receiver (`layout/block/receiver.py`: two
standard cells the controller's own stream already holds, and their wiring)
and writes, under `layout/block/`: `cryo_char_block.gds.gz`
(the stream, written without a timestamp), `cryo_char_block.lef`,
`cryo_char_block.def`, `cryo_char_block.spice`, `pins.json`, `lvs.req.json`
and `manifest.json`. The manifest binds every file by SHA-256, records the
outline, every macro's place and source digest, the pins, the receiver's
cells, nets and wiring, and what the block connects.
`verification/test_block.py` replays the study and the reference, follows
`RO_READ` from the south edge to `read` and the inverter's input, `read_b`
from the inverter's output to the bank, and both rails from the two cells to
their rings, and checks the committed GDS, LEF and DEF against each other and
the contract.

The block-level check runs on the Spot pool as one job
(`layout/blockcheck/run.sh`, the die check's job with `--top`): the job fills
the stream with the pinned GF180D dummy fill (density is judged after fill,
and a hard macro carries its own fill because the shared die's filler cannot
reach under it), reads the fill back, generates the reference from the DEF
and the GDS's labels, compares (`klt lvs`, every boundary and supply pin
anchored by name), runs the open control on `ctrl.clk`, runs the three
precheck deck selections on the filled stream and replays both reports. The
record goes under `records/`; a passing record stores the filled stream in
the artifact store as `block/<record>/cryo_char_block.gds`.

The fill deck fills the top cell's bounding box less a border that is the
seal ring's on a die (26 µm; the COMP-void rule exempts the seal ring there).
A pad-free block has no seal ring, so the job gives the deck a wrapper whose
boundary is that much larger and moves the seven fill cells back into the
block (`layout/block/fill.py`), and the fill reaches the block's own edge.

```sh
layout/blockcheck/run.sh check &&
mkdir -p layout/_work &&
python3 -m layout.stored get block layout/_work/block.gds &&
layout/blockcheck/run.sh submit --gds layout/_work/block.gds --def layout/block/cryo_char_block.def \
    --label cryo-char-block --top cryo_char_block --break ctrl.clk \
    --budget lvs=900,drc=2400,density=800,antenna=900
```

Each step runs only when the one before it succeeded, so a refused retrieval
submits nothing. With the group `submit` printed:

```sh
layout/blockcheck/run.sh collect GROUP --wait 540
layout/blockcheck/run.sh record layout/_work/runs/GROUP/s00
```

A compare on a host takes seconds and needs only `klt` and the committed
request (the pinned release for a verdict; any release for a look):

```sh
mkdir -p /tmp/block && cd /tmp/block && git init -q . &&
(cd "$REPO" && python3 -m layout.stored get block /tmp/block/cryo_char_block.gds) &&
cp "$REPO"/layout/block/{cryo_char_block.spice,lvs.req.json} . &&
klt lvs lvs.req.json --format json -o lvs.json
```

`layout.stored get` writes the unfilled GDS `manifest.json` names (`block`,
`block-v1` or `block-v2` for the three bundles): today the committed gzip,
decompressed. A rebuilt block is over the 5 MB tracked-layout limit, so
`build --install` and the v1 and v2 builders send its raw stream to the
artifact store and the manifest names that revision instead. The v1 and v2
builders state in its summary that the route passed. With `--reuse-route` they
take the saved DEFs only under `or_out/route.json`, which a passing route
writes for its exact inputs and both DEFs, and otherwise route again. Use a
separate output path. `get` refuses to overwrite any of the five tracked layouts.
It clears a previous output before fetching the stored GDS under
[custody](../README.md#layouts-over-5-mb-issue-488), so a failed retrieval
exits 1 and leaves no stale output to replay. The filled
stream a passing record stores as `block/<record>/cryo_char_block.gds` is a
different object and is never taken for it.

### How the reference models a macro

Every macro is a black box whose pins are the labels in its own GDS. A
black box says one thing about its interior: which of its labels share metal.
The layout extraction joins those pins, so the reference joins them too:
`pin-groups.json` declares the groups (`pins --join`), `pins.json` records
both the declaration and the conductors the GDS shows, and `emit` puts a
group on one net. Three masters carry such groups, each part of the master's
own verified design: the diode bank shorts the anodes of 445 and 450 to its
substrate rail, the meander bank's force and sense pads share the ends of
one metal run, and calibration code 511 joins its force and sense contacts.
Everything else about a macro's interior is its own LVS record's business;
this compare is about the wiring between macros and to the boundary.

## Status

- Built and committed: the contract, the fit study, the GDS, the LEF, the
  DEF and the reference, bound by `manifest.json`.
- Integrate the verified filled GDS for the chosen delivery from [the artifact registry](../artifacts.json):
  - **Run 3 Slot A v2 block (`layout/block/v2/`, `3,048 × 1,700 µm`, `45` macros, `386` active codes including [Decision 0007](../../spec/0007-thin-oxide-native-nmos.md)'s `13` thin-oxide + `27` thick-oxide native NMOS split in `array_nnative`):** `block/20261215-012301-a403b5e-cryo-char-block-v2-a5/cryo_char_block.gds` (`45,158,582` bytes, SHA-256 `472d9476c66a54fc88e4b19db6efd15dfdd6e22157a4a7a1b65b097808920181`), checking delivered unfilled GDS `20e91faf…` (`cryo_char_block.gds.gz` `bf1d24bd…`), DEF `186560d0…` and SPICE `abc1996c…` (Spot group `cryo4-blockcheck-20261214T173524Z`; DRC/density/antenna `0` violations, LVS `match` across all `28` boundary pins, `ctrl.clk` open control `OPEN_CTRL_CLK`). [V2 block-check record](records/20261215-012301-a403b5e-cryo-char-block-v2-a5/record.md) (supersedes `--no-artifact` record [`20261214-180046-a403b5e-cryo-char-block-v2-a5`](records/20261214-180046-a403b5e-cryo-char-block-v2-a5/record.md) by adding the verified artifact-registry entry).
  - **Root boundary-connected block (`layout/block/`, `3,048 × 1,000 µm`, `43` macros including `array_nnative` with Decision 0007's `13` / `27` split):** `block/20261215-012300-a403b5e-cryo-char-block-a5/cryo_char_block.gds` (`66,363,928` bytes, SHA-256 `f29df24078ded497ac802e96af137de95d9b54ddef2c55c6013aae97870f09f0`), checking delivered unfilled GDS `aeda0127…` (`cryo_char_block.gds.gz` `16a59864…`), DEF `0e8aec3f…` and SPICE `df450a26…` (Spot group `cryo4-blockcheck-20261214T173500Z`; DRC/density/antenna `0` violations, LVS `match` across all `28` boundary pins and `20` connected nets with `45` abstract cells and zero extracted devices, `ctrl.clk` open control `OPEN_CTRL_CLK`). [Root block-check record](records/20261215-012300-a403b5e-cryo-char-block-a5/record.md) (supersedes `--no-artifact` record [`20261214-174414-a403b5e-cryo-char-block-v1-a5`](records/20261214-174414-a403b5e-cryo-char-block-v1-a5/record.md) by adding the verified artifact-registry entry).

    Earlier record [`20261208-023501-0d7db9a-cryo-char-block`](records/20261208-023501-0d7db9a-cryo-char-block/record.md) (`6914c5cf…`, unfilled `ade8f452…`) bound the pre-Decision-0007 stream; `20261207-211727-8568e73` (`e93c5837…`) bound the block before the receiver; `20261207-125613-c0c9dcc` ran DEF `78d6a295…` without port shapes.
- **Compact array-free v1 block (`layout/block/v1/`, `3,048 × 1,000 µm`, `38` macros, [Decision 0006](../../spec/0006-run3-array-bank-cuts.md)):** omits all five transistor-array banks (including `array_nnative`) and masks codes `1–152, 249–400, 454, 455` (`80093142…`, record [`20261208-015448-92722cf-cryo-char-block-v1`](records/20261208-015448-92722cf-cryo-char-block-v1/record.md)).
- Three things the deck needed to fill a pad-free block cleanly, all in the
  job: the wrapper that cancels the seal-ring border, poly2 fill dropped
  where no dummy COMP covers it (DPF.1, two shapes in the oscillator bank),
  and the fill readback on the block's own top cell.
- Open inside the block: the bus trunk and the bank risers, the decoder
  routes from the controller to the banks, the specimen nets from the banks
  to the selection banks, and the supply straps from the rings to every macro
  but the receiver's two cells. Until they are routed the
  codes those nets serve are not selectable; the reference says so (every pin
  nothing connects is its own net). #330, #90, #295 and #300 track the
  routing.
- Decision 0004 ratifies the Run 3 allocation, delivery boundary and coverage
  decision on merge of the independently reviewed, operator-approved revision.
  Both electrical cut-code tests remain open. [Decision 0004](../../spec/0004-run3-block-cuts.md)
