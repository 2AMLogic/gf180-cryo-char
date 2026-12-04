# Oscillator bank

The bank assembles the eight ring specimens of the [structure map](../../spec/structure-map.md) into one placeable macro. Each specimen is one committed [read-variant core](../ro-isolation/README.md) with its [level shifter](../ro-crossing/README.md) placed beside the receiver switch, and each `rx` output reaches its shifter input on Metal3 and leaves as a logic-domain clock. The four built library entries occupy the two placement groups the map describes: the primary group `ro_bank_r1` and the replica group `ro_bank_r2` that `ADDR[9]` selects. In each group the cores stack bottom to top in map order and abut at their committed outlines, with 483 and 484 at separate placements. The committed cores and shifter are instantiated unchanged except that their perimeter fill and pin labels give way to a bank-level fill and bank-level terminals. [Generator](generate.py)

## Codes 482–493

| Code | NIST library | Specimen | Status |
|---|---|---|---|
| 482 | sky130hd | Foundry 7-track | Built at 482 and replica 994 |
| 483 | sky130hs | Foundry 9-track | Built at 483 and replica 995; separate placement from 484 |
| 484 | sky130hvl | Foundry 9-track | Built at 484 and replica 996; separate placement from 483 |
| 485 | sky130osu12Ths | — | Dropped — no GF180D library with this track height and speed/threshold class. |
| 486 | sky130osu12Tls | — | Dropped — no GF180D library with this track height and speed/threshold class. |
| 487 | sky130osu12Tms | OSU 12-track | Built at 487 and replica 999 |
| 488 | sky130osu15Ths | — | Dropped — no GF180D library with this track height and speed/threshold class. |
| 489 | sky130osu15TIs | — | Dropped — no GF180D library with this track height and speed/threshold class. |
| 490 | sky130osu15Tms | — | Dropped — no GF180D library with this track height and speed/threshold class. |
| 491 | sky130osu18Ths | — | Dropped — no GF180D library with this track height and speed/threshold class. |
| 492 | sky130osu18TIs | — | Dropped — no GF180D library with this track height and speed/threshold class. |
| 493 | sky130osu18Tms | — | Dropped — no GF180D library with this track height and speed/threshold class. |

The generator derives this table from the map rows into [ro_bank.codes.json](ro_bank.codes.json) and writes every row as a comment of the [reference netlist](ro_bank.spice). Dropped codes stay reserved: they have no instance, pin or terminal. `generate.py --cut <address>=<reason>` removes one specimen and its two pins and records the address with its reason under its code. A code with one address cut keeps `"status": "built"`, since its replica still has an instance, pin and terminal; a code cut at both addresses is recorded as `"status": "cut"` with both addresses under `"cut"` and a `"cut_reasons"` entry for each, and stays reserved like a dropped code. The uncut table carries no `"cut_reasons"`. A cut set that would empty a placement group, `ro_bank_r1` or `ro_bank_r2`, is refused, because the straps join both groups' rails. The record's cut controls build with 487 cut and match 1,062 nets, 2,100 devices and 19 terminals with replica 999 still present, then with 487 and 999 cut and match 911 nets, 1,800 devices and 17 terminals with code 487 recorded as cut.

Both recorded controls cut the OSU 12-track code. The other three families' full-code cuts were smoke-run on 2026-12-01 at `f4ef44d`, built into scratch and not recorded: 482/994 (Foundry 7-track), 483/995 and 484/996 (Foundry 9-track) each passed the fill on every layer, abstracted to a 17-pin LEF and matched **911 nets, 1,800 devices and 17 terminals**, the size of the 12-track full-code control, with the cut code recorded as cut and its four pins absent; no family needs its own recorded control. The generator pins `klt lef-abstract --cell-library` to the 7-track library for every build, and that choice is inert because the library lends only the tech LEF header: re-abstracting each smoke stream with the 9-track and 12-track libraries gives a byte-identical LEF, 482/994 included with no 7-track instance left.

## Terminals

Twenty-one terminals, named by selection code: `en_<code>` and `ro_clk_<code>` for the eight addresses, the shared receiver controls `read` and `read_b`, and the shared supplies `vro`, `vprog` and `vss`. Controller port `i` serves the specimen below; the controller's `ring_enable[i]` drives `en_<code>` and `ro_clk_<code>` returns to its `ro_clk[i]`.

| Port | Address | Core | Group |
|---:|---:|---|---|
| 0 | 482 | Foundry 7-track | R1 |
| 1 | 483 | Foundry 9-track | R1 |
| 2 | 484 | Foundry 9-track | R1 |
| 3 | 487 | OSU 12-track | R1 |
| 4 | 994 | Foundry 7-track | R2 |
| 5 | 995 | Foundry 9-track | R2 |
| 6 | 996 | Foundry 9-track | R2 |
| 7 | 999 | OSU 12-track | R2 |

All pins are on Metal2. The sixteen `en` and `ro_clk` pins and the `read`/`read_b` pins sit on the south edge in an 11.5 µm span per group, facing the controller whose `ro_clk` and `ring_enable` ports are on its north edge; `vss`, `vro` and `vprog` sit on the north edge. The [socket descriptor](ro_bank.socket.json) and the [LEF abstract](ro_bank.lef) carry the coordinates. `vprog` is the controller supply of the shifters' cross-coupled stage and keeps its eFuse library name; `vro` feeds the cores and the shifters' low-side inverters; `vss` is the common return.

**Supply switch.** Only the receiver switch is built. The VRO and ground force/sense switches, their buses and the Kelvin sense belong to #90; the bank exposes `vro` and `vss` as pins and will follow that published interface. No die-plan pad is assigned to `read` or `read_b` yet; the mode control's pad and distribution remain open as [recorded](../ro-isolation/README.md).

## Physical verification

The transistor comparison matches the netlist generated from the map rows at **1,213 nets, 2,400 devices and 21 same-name terminals**, with gate length and width compared and the 5 V library wrappers mapped to their 6 V model cards. Severing the receiver route of 487 adds a 1,214th net and fails the comparison. Extraction ties 1,208 NFET bodies to `vss`, 1,176 PFET bodies to `vro` and the 16 thick-oxide shifter PFET bodies to `vprog`; no body resolves to an anonymous well. [Record](verification.json)

The assembled bank passes the native GF180D deck with **zero markers across the 763 categories** of the complete variant-D run. The curated deck reports only the two OSU 12-track findings inherited from the 12-track cores, **588 `nplus.enclosing.comp.1` and 292 `pplus.space.ncomp.1`**, exactly twice the per-core counts in the [rings record](../rings/README.md), and nothing from the bank routing. They remain recorded as violations and are not waived. The bank-level fill closes every density rule the fill script tracks. [Fill report](ro_bank.fill.json)

**Landing window.** The bank's fill gets the [pin landing window](../../layout/selection/README.md#pin-landing-window) every structure macro runs after its fill. The [bus interface](../../layout/selection/README.md) reaches a pin with one Via2 stub from a 1.0 µm trunk on Metal3, and the decks merge dummy metal into drawn metal, so dummy fill over a pin is metal the stub lands on: `DM.n.3` keeps dummy 2.0 µm from drawn metal on its own layer. The pinned fill kept Metal2 dummy off the pins but covered all **26** of them, the 0.4 µm × 1.0 µm `en` and `ro_clk` pads and the 0.9 µm × 1.0 µm `read`, `read_b` and supply pads that each carry one `36/10` label, with Metal1 and Metal5 dummy at 100 %, five with Metal3 dummy and five with Metal4 dummy. `generate.py` cuts the landing window out of `34/4`, `42/4`, `46/4` and `81/4` after the fill runs, with the shared step in [`layout/selection/landing.py`](../../layout/selection/landing.py): every declared pad grown by 2.5 µm, the trunk's half width plus `DM.n.3`, clipped to the outline, a 189.77 µm² window over 0.23 % of the macro; a cut piece left under MetalTop's `MT.1` or `MT.4` goes whole rather than staying as a sliver. The declared pad is what the [LEF abstract](ro_bank.lef) gives the integrator for each pin, and the window is cut around it rather than along the Metal2 rails and verticals that run on from it inside the bank: a stub lands only on the declared rectangle, and `DM.n.3` measures dummy against drawn metal on its own layer. The untrimmed build is the control: 26 of 26 pads under dummy; the committed stream has **0 of 26** on all four layers and the whole window clear. The trim takes Metal1 56.16 → 55.93 %, Metal3 38.21 → 38.17 %, Metal4 60.17 → 60.13 % and Metal5 80.51 → 80.28 %, all above the 30 % bound; Metal2 stays at 34.60 % because its own-layer halo already keeps it off the pins. [Record](verification.json)

The bank routing uses Metal3 for the stubs, Metal4 for each signal vertical that starts above y = 140 µm down to that line and Metal2 below it, and Metal4 straps to join the two groups' `vss`, `vro`, `vprog`, `read` and `read_b` rails. The split keeps each 3.3 V gate under the antenna ratio of 400: the 12-track enable input exceeded it with a single 284 µm Metal4 vertical, and the receiver gates exceeded it while the group straps were Metal3.

## Placement

The outline is **201.32 × 403.86 µm, 0.0813 mm²**, two 98.81 µm groups with a 3.7 µm gap. The proposed placement puts its lower-left corner at (1600, 2205) µm: 55.53 µm above the controller the [trial floorplan](../../flow/controller-integration/README.md) places at (1600, 1900) µm, inside the core rectangle of the [die plan](../../spec/die-plan.md). The die plan gives no numeric analog-bus boundary, so the check takes the band north of y = 3000 µm as the analog bus region, below the lowest north-edge specimen of that trial at y = 3100 µm; the bank's top edge is 391.14 µm south of it. The bank's die-level routes, supply straps and precheck are #4's integration.

## Replay

Use the gf180mcuD variant of open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` and the pinned KLT 0.9.2 with the KLayout 0.30.14 Python binding. Run from this directory.

```sh
uv run --script generate.py --pdk "$PDK_ROOT/gf180mcuD" [--fill-script /path/to/fill_partitions.py] [--cut <address>=<reason>]... [--no-trim]
uv run --script verify.py --pdk "$PDK_ROOT/gf180mcuD"
```

The generator checks the digests of the three committed cores, the shifter and the shared GF180 fill script against their records before reading them. `--cut` takes one built address and the reason it is left unbuilt; everything after the first `=` is the reason, so a reason may contain `=`. An address without a reason, a blank reason, an address that is not a built specimen, the same address twice, or a cut set that empties `ro_bank_r1` or `ro_bank_r2` is refused before anything is read. `--no-trim` leaves the fill over the pins, the untrimmed control for the landing check. `verify.py` regenerates into scratch and compares the GDS, netlist, LEF, socket, fill report and code table byte for byte, then repeats the transistor comparison, the severed-receiver control, both cut controls, the extraction and both DRC decks, then builds the untrimmed control and measures the landing window: dummy over every declared pad on the control, none on the committed stream, the whole window clear, the LEF abstract declaring the first pad of each net, and the metal density after the cut against the fill report's bounds. Add `--record` to replace the views and the record. The pin measurement also runs in CI without the PDK: `python3 -m unittest discover -s verification -p 'test_bank.py'` replays it on the committed stream.

## Not done here

Die integration, the padring and the precheck (#4); the force/sense buses and switches (#90); the VRO window (decision 0002, #64) and the 1.8 V supply current (#81). The die-level routes between the bank and the controller are not extracted or simulated; the [measured benches](../ro-isolation/README.md) exclude them.
