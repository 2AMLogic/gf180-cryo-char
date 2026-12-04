# Isolated oscillator bank

The GDS contains eight GF180D oscillators and their eight level shifters. The 21 existing bank contacts retain their socket positions. A new Metal2 pin, `vsub`, collects the common-substrate guards. The filled bank spans (0.35, 0.00) to (310.41, 421.56) µm.

Named-pin LVS against the transistor schematic matches 2,400 devices, 1,214 nets and 22 terminals. The mask probe traces 1,188 pickup contacts to the isolated local return and 4,208 to common substrate. Removing the deep wells and local P-wells in a fault copy reconnects all 5,396 pickups to the common substrate.

On the saved bank, the 616 thin-oxide gates occupy 16 VRO-biased deep Nwells. The thick-oxide gates occupy six VRO-biased wells (1,752 gates) and eight VPROG-biased wells (32 gates). The geometry probe traces every local P-well to VSS and each enclosed Nwell to the bias of its deep well. It also probes both positive supply pins. [Well and body counts](evidence.json)

Transistor extraction assigns the cores’ 1,184 NFET bodies to local VSS and their 1,168 PFET bodies to VRO. Across the eight shifters, 24 NFET bodies reach local VSS, eight PFET bodies reach VRO and 16 reach VPROG. The carrier-window check repeats the well-bias and oxide checks after placement. Package-current qualification still requires the routed receiver and selector controls.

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
