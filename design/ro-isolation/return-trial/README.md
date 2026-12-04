# Isolated return on the 12T oscillator

This standalone trial for [issue 269](https://github.com/2AMLogic/gf180-cryo-char/issues/269) adds an isolated p-well inside deep Nwell and a separately contacted substrate guard to the 12T read ring. All 162 original return pickups reach the local p-well. All 332 outer guard contacts reach the substrate. Removing both well masks joins the return to the bulk through all 494 contacts. The revised master measures 69.70 × 132.10 µm. Its left edge extends 1.10 µm beyond the original master.

The GF180D foundry run with all 763 rule categories completed with zero markers. Transistor-level LVS matched all 294 MOS devices, 153 nets and seven pins. The 148 NFET bodies reach local VSS and all 146 PFET bodies reach VRO. The seventh pin, vsub, exposes the guard for connection to package ground. The other two ring families, level shifters and integration into the eight-ring bank remain with issue 269. [Evidence](evidence.json)

Use Python with KLayout 0.30.14 from this directory to replay the isolation and the fault. The builder verifies the fill generator digest before running it.

```sh
curl -fsSL https://raw.githubusercontent.com/2AMLogic/gf180-efuse-otp/5ff12fe481ca9c52c653896f298aea3241184c51/layout/fill_partitions.py -o /tmp/ro-fill.py
python build.py /tmp/ro-fill.py /tmp/ro-isolated.gds
cmp /tmp/ro-isolated.gds ro_12t_island.gds
python probe.py ../ro_12t_read.gds --expect bypassed
python probe.py ro_12t_island.gds --expect isolated
python probe.py ro_12t_island.gds --write-fault /tmp/ro-bypassed.gds --expect bypassed
```

Use KLayout 0.30.12 with the project GF180D PDK for the native DRC. The LVS reference retains the original circuit and declares its additional independent guard terminal. The substrate probe checks the physical pickups at that terminal.

```sh
klayout -b -r "$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc" \
    -rd input=ro_12t_island.gds -rd report=/tmp/ro-isolated.lyrdb \
    -rd variant=D -rd run_mode=deep -rd threads=1
sed 's/^\.subckt ro_12t_read en rx read read_b vro vss$/.subckt ro_12t_read en rx read read_b vro vss vsub/' \
    ../ro_12t_read.spice > /tmp/ro_12t_guard.spi
klt lvs - --format json < lvs.json
```

## Mixed supply and oxide domains

The adjacent `ro_7t_island.gds`, `ro_9t_island.gds` and `efuse_ls_islands.gds` streams extend the standalone trial to the other three masters. Each contains separate deep Nwells for the 3.3 V and 5/6 V devices and an external guard connection. The thin receiver island on the 7T and 9T rings has a dedicated deep-Nwell pickup and Metal5 VRO feed. The level shifter retains separate positive supplies. All three streams pass native GF180D DRC with 763 categories and zero markers. Seven-pin LVS on each ring matches 294 devices and 153 nets. Six-pin LVS on the shifter matches six devices and eight nets. The shifter's three NFET bodies connect to local VSS, one PFET body to VRO (`vdd33`), and two PFET bodies to VPROG. The foundry LVS deck independently extracted these six body assignments. [Mixed-domain records](mixed-domain-evidence.json)

Run the same substrate probe and well-removal fault on any of the three GDS files. For mixed-oxide LVS, use KLayout Tools at `bf6a337c59b674a192977a218853bed5d01715f2`. The project's older 0.9.2 extractor assigns isolated thick-oxide NFET bodies to the global substrate. The upstream implementation includes the correction. [Extraction fix](https://github.com/2AMLogic/klayout-tools/pull/8343)

Integration requires updating the macro pin coordinates, routing each guard to package ground, checking the eight selected and disabled returns on the assembled mask, and repeating the signal and measurement checks for that bank. These masks are standalone trials.
