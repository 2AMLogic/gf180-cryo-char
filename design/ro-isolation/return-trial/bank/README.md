# Isolated oscillator bank

The GDS contains eight GF180D oscillators and their eight level shifters. The 21 existing bank contacts retain their socket positions. A new Metal2 pin, `vsub`, collects the common-substrate guards. The filled bank spans (0.35, 0.00) to (310.41, 421.56) µm.

Named-pin LVS against the transistor schematic matches 2,400 devices, 1,214 nets and 22 terminals. The mask probe traces 1,188 pickup contacts to the isolated local return and 4,208 to common substrate. Removing the deep wells and local P-wells in a fault copy reconnects all 5,396 pickups to the common substrate.

On the saved bank, the 616 thin-oxide gates occupy 16 VRO-biased deep Nwells. The thick-oxide gates occupy six VRO-biased wells (1,752 gates) and eight VPROG-biased wells (32 gates). The geometry probe traces every local P-well to VSS and each enclosed Nwell to the bias of its deep well. It also probes both positive supply pins. [Well and body counts](evidence.json)

Transistor extraction assigns the cores’ 1,184 NFET bodies to local VSS and their 1,168 PFET bodies to VRO. Across the eight shifters, 24 NFET bodies reach local VSS, eight PFET bodies reach VRO and 16 reach VPROG. The carrier-window check repeats the well-bias and oxide checks after placement. On the carrier the enable nets that select all eight addresses are routed to the two selector masters ([record](../../../../flow/shuttle-stream/isolated-ring/routed-controls.json)), and the start-up bench switches those gates with ideal levels, shared as routed ([record](../../../../flow/shuttle-stream/isolated-ring/kelvin-injection.json)). Package-current qualification still requires the routed receiver control. A nominal bench with the controller's own output stages driving the selector controls through the decoder stage's extracted wiring is recorded beside it ([record](../../../../flow/shuttle-stream/isolated-ring/driven-kelvin.json)).

The 30 routed bank nets passed the detailed router. The original filled block had 35 foundry antenna markers. Short upper-layer bridges divide long receiver-control wires while the lower metal is being fabricated. Two portions of the read networks also use intermediate metal to reduce the perimeter on Metal5. KLayout 0.30.12 reports zero violations across the 763 categories of the full native GF180D deck on the resulting bank. [Original isolated bank and four source masters](https://github.com/2AMLogic/gf180-cryo-char/tree/78f7e63/design/ro-isolation/return-trial)

The 22 Metal2 access rectangles have 2.5 µm of clearance to dummy metal on the other routing layers. The recorded bank metal densities range from 39.26% to 71.14%.

Run the electrical, pin-clearance and substrate-fault checks from this directory with KLayout Python 0.30.14, the project GF180D PDK and KLayout Tools revision `bf6a337c59b674a192977a218853bed5d01715f2`.

```sh
python check.py --klt /path/to/klt
gzip -dc ro_bank.gds.gz > /tmp/isolated-ro-bank.gds
klayout -b -r "$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc" \
    -rd input=/tmp/isolated-ro-bank.gds -rd report=/tmp/isolated-ro-bank.lyrdb \
    -rd variant=D -rd run_mode=deep -rd threads=2
```

## Build flow

`generate.py` rebuilds the mask from the committed oscillator and level-shifter masters. It reproduces the recorded SHA-256 `87600d0f…` and the committed `ro_bank.gds.gz` byte for byte. The steps are the scripts that built the mask on 2026-12-04, recovered from that session's working directory for [issue #312](https://github.com/2AMLogic/gf180-cryo-char/issues/312). [Recorded digests of every input, script and output](build-record.json)

| Step | Script in `build/` | Output |
|---|---|---|
| 7T and 9T islands | `island_ring.py`, fill, `strip_marker.py` | `islands/ro_7t_island.gds`, `islands/ro_9t_island.gds` |
| 12T island | `island_12t.py` (runs the fill itself) | `islands/ro_12t_island.gds` |
| Level-shifter islands | `island_shifter.py`, fill, `strip_marker.py` | `islands/efuse_ls_islands.gds` |
| 21 socket windows of the earlier bank | `socket_windows.py` | `route/socket.json` |
| Placement and router inputs | `place.py`, `abstract.py` | `route/placed.gds`, `route/bank.def`, `route/lef/`, `route/windows.json` |
| Detailed route | `route.tcl` in OpenROAD, or the recorded `routed.def` | `route/routed.def` |
| Routes drawn on the mask | `stream_bank.py` | `route/wired.gds` |
| Density fill, once | pinned `fill_partitions.py` | `filled.gds` |
| Antenna repairs | `antenna_jumper.py`, `antenna_bridges.py`, `antenna_lower.py` | `first.gds`, `third.gds`, `fourth.gds` |
| Cut at the 22 pin windows | `trim_landings.py` | `ro_bank.gds`, `ro_bank.gds.gz` |

`place.py` removes each island's own dummy fill, so the bank's fill comes from the single call after routing. The antenna repairs and the pin cut only remove fill tiles; nothing refills the bank.

```sh
python generate.py --pdk "$PDK_ROOT/gf180mcuD" --out /tmp/ro-bank --check
python generate.py --pdk "$PDK_ROOT/gf180mcuD" --out /tmp/ro-bank-routed --check --route fresh
```

Use Python 3.12 with the KLayout 0.30.14 module and the gf180mcuD PDK of open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`. The script fetches the density-fill script at its pinned revision and checks its SHA-256; pass `--fill-script /path/to/fill_partitions.py` for an offline build. `--check` fails unless every output matches `build-record.json` and the mask matches `evidence.json`. On the recording platform (`tools.platform`, `darwin-arm64`) with the recorded zlib it also requires the compressed stream to equal the committed file. On another host the digests of the ten outputs that hold density fill (`ro_bank.gds`, `ro_bank.gds.gz`, `filled.gds`, `first.gds`, `third.gds`, `fourth.gds` and the 7t and 9t island files) are not compared, because the pinned fill script's shape order follows the host (see below); `--check` instead requires `ro_bank.gds` to have the layout of the committed mask (KLayout `LayoutDiff`, no tolerance) and still compares every other digest exactly. `--strict` refuses that relaxation. A build takes about ten seconds. [Pinned fill generator](https://github.com/2AMLogic/gf180-efuse-otp/blob/5ff12fe481ca9c52c653896f298aea3241184c51/layout/fill_partitions.py)

By default the flow reads the recorded router output, `build/routed.def` (SHA-256 `f2688f90…`), so it needs no container. `--route fresh` reruns OpenROAD through Docker in the recorded image, `openroad/orfs@sha256:80baaa19…`, with the committed `route.tcl`. On 2026-12-05 three fresh routes each reproduced the recorded `routed.def` byte for byte, with zero router violations, and the mask built from each has the recorded digest. Those runs used one host, which emulates the image's linux/amd64 on arm64 with four router threads. Another host has not been tried, and neither has pulling the image by that digest from a registry.

The recovered scripts keep their logic. These are the changes:

- Paths are arguments. The masters are read from `design/ro-isolation`, `design/ro-crossing` and `design/bank`, and the technology LEF and layer map from the PDK. The record pins the digests of both PDK files.
- `socket_windows.py` is new. The original placement read the 21 contact windows from a carrier record made from `design/bank/ro_bank.gds`. The script derives them from that bank with the carrier view's rule, and its output equals the windows the original read.
- `trim_landings.py` was an unsaved inline step that read the 22 pin rectangles from a carrier abstract of the bank. It now reads `route/windows.json`. Those rectangles equal the abstract's and the `windows_nm` of [evidence.json](evidence.json).
- Nine scripts import the deterministic GDS save options from `layout.gds` (`save_options`) instead of `layout.selection.route.options`, which main moved there; the options are the same, and the replay shows the mask is unchanged.
- `stream_bank.py` no longer writes an LVS request. `check.py` builds its own.
- The compressed stream was written by Python 3.9, and later releases write a different gzip header for the same call. `generate.py` writes that header itself. The deflate bytes are zlib's and were recorded with zlib 1.2.12. A different zlib gives other bytes for the same mask, so `--check` compares the compressed stream with the committed file only under the recorded zlib; on any zlib it requires the generated stream to decompress to the generated mask.
- The pinned `fill_partitions.py` iterates `Region.inside()` without sorting, so the order of the dummy shapes in each filled stream depends on the host's C++ library. The record was made on `darwin-arm64`. A `linux-x86_64` build with KLayout 0.30.14 and the recorded PDK writes `ro_bank.gds` with SHA-256 `9c11295c…` instead of `87600d0f…`: the 819 `22/4` and 819 `30/4` fill polygons are the same set in another record order, and `LayoutDiff` finds no difference. Code that reads the mask by digest must use the committed `ro_bank.gds.gz`, not a rebuild on another platform.

The step scripts import `assemble`, `specimen_banks`, `selection_power`, `layout.carrier` and `layout.selection` from this repository. The record lists their digests at the recorded build. A later revision of those modules is held to the mask by the replay test below.

`verification/test_isolated_bank_generator.py` checks without tools that the record, the committed mask, the recorded route, the masters and the step scripts agree. Where the KLayout module and the PDK are present it also runs the whole flow against the record (exact digests on the recording platform, layout identity with the filled digests skipped elsewhere), and then moves one route segment and requires every later digest to differ. Hosted CI has no PDK and skips that replay. Set `RO_BANK_FRESH_ROUTE=1` to include the OpenROAD rerun.

The mask bytes did not change, so DRC, LVS and the substrate probes above were not rerun for the generator. The carrier takes this generator's `ro_bank.gds` through `RO_BANK_GDS` and holds it to the digest in `evidence.json`, so a build of another fill order than the recording platform's is refused there; unset, it reads the committed `ro_bank.gds.gz`, which the replay holds equal to the generator output. [Carrier flow](../../../../flow/shuttle-stream/README.md#oscillator-return)
