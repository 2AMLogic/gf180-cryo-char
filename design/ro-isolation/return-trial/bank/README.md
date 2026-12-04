# Eight-ring isolated-return bank

The filled GF180D stream assembles eight oscillators and their eight level shifters. All 21 existing bank connections retain their original pin windows. The additional pin `vsub` at (152.00, 403.36) µm collects the common-substrate guards. The drawing extends from (0.35, 0.00) to (310.41, 421.56) µm in bank coordinates.

Named-pin LVS against the device-level bank schematic matches 2,400 transistors, 1,214 nets and 22 pins. The mask probe finds 1,188 contacted pickups on the isolated local return and 4,208 on the common substrate. Removing the isolation wells puts all 5,396 pickups on the common substrate. OpenROAD routed 30 signals with zero final detailed-router violations. The full native GF180D deck reports 35 antenna markers across three rules. The trial still requires carrier integration, package-level selector and current-path checks, and antenna closure.

To replay the electrical and fault checks, use Python with KLayout and the `klt` executable from revision `bf6a337c59b674a192977a218853bed5d01715f2`. Run from this directory.

```sh
python check.py --klt /path/to/klt
```

To reproduce the native DRC counts, use KLayout 0.30.12 and the project's GF180D PDK.

```sh
gzip -dc ro_bank.gds.gz > /tmp/isolated-ro-bank.gds
klayout -b -r "$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc" \
    -rd input=/tmp/isolated-ro-bank.gds -rd report=/tmp/isolated-ro-bank.lyrdb \
    -rd variant=D -rd run_mode=deep -rd threads=2
```
