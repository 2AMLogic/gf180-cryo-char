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
