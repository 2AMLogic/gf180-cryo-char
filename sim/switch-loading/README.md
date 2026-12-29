# Selection switch loading

## Single-switch leakage and gate bias

The T4 control measures current delivered to a 0 V ideal instrument by one GF180D complementary transmission gate. The original finite source/drain geometry, model revision and solver tolerances come from the spec deck. The NMOS gate and body stay at 0 V and the PMOS well stays at 3.3 V. The experiment independently varies the PMOS gate. The 120 operating points cover TT, FF, SS, FS and SF at −40, 25 and 125 °C with both far-terminal voltages and four gate voltages. [Reference circuit](../../spec/switch-reference.spice) · [Signed measurements in amperes](measurements.csv)

| PMOS gate | Measured current at 0 V far terminal, typical 25 °C | At 3.3 V far terminal, typical 25 °C | Corners ≤5 fA at 0 V / 3.3 V far |
|---|---:|---:|---:|
| 3.30 V | 63.53 fA | 68.20 fA | 0/15 · 0/15 |
| 2.75 V | 9.56 fA | 354.77 pA | 0/15 · 0/15 |
| 2.20 V | 3.90 fA | 1.68 µA | 10/15 · 0/15 |
| 1.65 V | 3.73 fA | 10.60 µA | 10/15 · 0/15 |

At equal 0 V terminals and a 3.3 V PMOS gate, 59.81 fA of the 63.53 fA measured current is the modeled PMOS source-end gate-induced leakage. Reducing its gate bias to 1.65 V places that model component below the 0.01 fA solver absolute current tolerance. The measured-side junction current magnitude is 3.73 fA in both cases. At this reduced gate bias, a 3.3 V far terminal turns the PMOS on. The 125 °C results also show why an equal-terminal room-temperature observation cannot establish an operating range. With the nominal off controls and the far terminal at 3.3 V, the worst corner is FF at 125 °C: **42.28 pA**, including 39.30 pA NMOS drain current and 2.71 pA PMOS drain current in the device-model outputs. The complete bank, pad, physical guard and measurement fixture need independent qualification. [T4 criteria](../../spec/selection-readout.md#fet-and-diode-dc-qualification)

Run the producer from the repository root using ngspice 47 and the Ciel GF180MCU-D variant from open_pdks revision `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`. It checks both source model files and compares all nine recorded currents per point. The CSV retains each transistor component with the sign reported by ngspice. Use the aggregate terminal current for the target comparison.

```sh
python3 sim/switch-loading/measure.py --pdk "$PDK_ROOT/gf180mcuD"
```

## AC loading of inactive branches

The [AC control](measure_ac.py) drives the measured terminal at 10 mV RMS and 10 kHz. The ideal far terminal is held at 0 or 3.3 V DC and is AC-grounded. Zero, one and four identical parallel open switches use the exact transistor cards from the DC control. The [90 results](ac-loading.csv) cover five MOS process sections and three temperatures. Both real and imaginary currents enter the reported magnitude. Equivalent capacitance uses the imaginary current alone. An empty branch network gives zero at all 30 conditions. Four branches give four times the single-branch current at every condition.

At typical process, 25 °C and far terminal at 0 V, one branch draws 1.625 pA (2.586 fF), and four draw 6.500 pA (10.345 fF). The worst four-branch magnitude is 47.983 pA across this grid. These are raw added-current measurements on a deliberately unguarded control. The whole-tree campaign below measures the extracted switch network. Die calibration requires a separate measurement. Both supported PDK revisions and the simulator commands are in the [simulation record](../README.md).

## Local mismatch of four open branches

The [seeded test](measure_mismatch.py) reuses the reference NMOS and PMOS geometry in four parallel branches. The GF180D transistor subcircuits apply their own local threshold and mobility mismatch to each instance. The harness selects the process corner, sets `sw_stat_global=0` and `sw_stat_mismatch=1`, and seeds ngspice **before** sourcing the devices. Each case uses 128 independent seed settings (1001–1128). The cases reuse those settings for paired comparisons. Within each draw the DC and AC analyses use the same instantiated devices. The output retains signed DC and both AC components for every draw. [384 samples](mismatch.csv)

| MOS corner / temperature | Instrument / far bias | Fixed signed DC | Upper bound on p95 absolute DC | Upper bound on p95 AC magnitude |
|---|---|---:|---:|---:|
| Typical, 25 °C | 0 / 0 V | +0.2541 pA | 0.2541 pA | 6.4999 pA |
| FF, 125 °C | 0 / 3.3 V | +169.1153 pA | 191.8637 pA | 54.7632 pA |
| FF, 125 °C | 3.3 / 0 V | −172.0483 pA | 195.2981 pA | 7.7554 pA |

For each quantity and condition, the 126th smallest of 128 samples is a distribution-free one-sided upper confidence bound for its 95th percentile (binomial coverage 95.74% for independent draws). Coverage applies separately to each column and condition. The signed current reverses at the hot bias swap. Typical equal-terminal DC is constant to the stored digits across seeds while AC changes. The inactive reference branches exceed the 5 fA design target even at the typical equal-terminal bias. The hot positive and negative cases also exceed the 10 fA reference-scale loading requirement. The four bare branches serve as a control for the extracted tree. Spatially correlated systematic offsets, pad mismatch and the physical floor require independent evidence.

Each case repeats its first seed exactly, toggles mismatch off at two seeds to recover one deterministic result, and disconnects all branches to check zero DC and AC. The ngspice 47 producer checks those controls before writing or comparing the CSV. Set `PDK` to a supported GF180D variant directory.

```sh
python3 sim/switch-loading/measure_mismatch.py --pdk "$PDK" --ngspice ngspice --jobs 4
```

## Whole-tree loading

The routed comparison solves the 29-bank tree with 5,284 transistors, 21,137 metal resistors, 2,332 substrate capacitors and 15,719 vertical coupling capacitors. The PDK extractor distributes each net's resistance over its device terminals. The bench ties the powered substrate to VSS and holds GUARD at 0 V. For C–V the instrument drives pair 1 (gate, top plate or anode) at 10 mV RMS and 10 kHz. F1 and S1 move together. The return, separate body and unused pads are at AC ground. All pad sources retain the declared 0 or 3.3 V DC bias. A separate step drives all eight pads in phase as a common-mode control on the same sample. Positive DC current enters the instrument. AC real and imaginary current use the opposite reference, from the instrument into the mux. Paired F/S currents add as complex numbers before taking their magnitude. The RC model covers vertical metal overlap. Same-layer fringe coupling, the pad/protection network and the physical fixture remain outside this model. [Routed results](routed/screen.json) · [Readout allocations](../../spec/selection-readout.md)

The routed screen covers both rail polarities of the 11 worst-population measurement codes, both calibration codes and all-off reset at FF and 125 °C. At 0/3.3 V instrument/far bias, MIM code 452 draws 1,366.67 pA on F1/S1 against 4.1 pA, with 1.56 pA on F2/S2. The common-mode control gives 1,364.10 pA on F1/S1. Area diode 450 draws 1,287.87 pA AC on F1/S1 against 2.2 pA at this bias. Its largest absolute DC terminal current is 3,468.06 pA against 0.005 pA. At 3.3/0 V the diode draws 840.97 pA AC and its DC current at the worst terminal is −3,528.13 pA. With pair 1 driven, the highest single-pad AC magnitude is 502.90 pA on reset, 518.46 pA on calibration 510 and 518.48 pA on calibration 511. The full routed PVT and mismatch campaign is pending. The results use ngspice 47 with 10 aA absolute and 10 ppm relative tolerances and a final junction conductance of 10⁻¹⁸ S.

The **transistor-only** comparison retains the 420-case deterministic grid and 2,816 mismatch draws. The deterministic grid covers five process corners, three temperatures and both rail polarities. The 128 draws per class and polarity at FF and 125 °C give a rank-126 upper bound on the 95th percentile. Each I–V result uses the largest absolute signed terminal current in each draw. These archived reports drove every pad in phase. The area-diode common-mode AC bounds are 1,022.10 pA and 181.78 pA at 0/3.3 V and 3.3/0 V, respectively. The C–V allocation verdicts require pair 1 excitation. The routed record publishes separate diode I–V and C–V entries, each with its own deterministic terminal and mismatch bound, when the full campaign is available. [Transistor-only campaign](tree-loading.json)

For the Kelvin allocations the modeled contribution is the absolute sum of the signed DC force and sense branch currents at each terminal. Taking the worse polarity yields transistor-only bounds of 3,647.57 pA for precision poly (code 456), 3,287.93 pA for the metal meander (465) and 3,284.77 pA for the via chain (478). Their allocations are 4.9, 13 and 74 pA respectively. Direct and muxed measurements on resistance standards must establish the force-current difference at equal sensed DUT voltage under current reversal, including settling, reversal offsets and uncertainty.

All-off reset uses `sel_bank=-1` and `sel_member=-1`. A separate ngspice run on the original transistor deck supplies the 30 corrected reset rows. Its largest absolute DC reading is 1,247.35 pA and its largest AC magnitude is 347.87 pA. The replay replaces the 30 original member-0 rows by matching process, temperature and bias. [All-off reset request](tree-reset.request.json)

The routed campaign requests differ from the screening request in three solver settings (issue #307): `option klu`, `abstol` 1e-14 A instead of 1e-17 A, and a 45 s unit timeout. With the SPARSE solver and 1e-17 A, 19 of the first 95 units timed out at 180 s; [those partial reports](routed/partial-20261229/README.md) stay as evidence of the old inputs and are not part of the campaign. A 10 fA convergence tolerance is above the 5 fA DC design target, so a DC reading near that target is not resolved by this campaign.

Replay the checked-in records from the repository root. On a Spot-enabled worker, adding `--record` to the routed command runs the full grid and mismatch campaign. Refresh the routing record with `layout/selection/route.py --record` after collecting both reports.

```sh
python3 -m unittest verification.test_tree_loading
uv run --script sim/switch-loading/measure_tree.py --pdk "$PDK_ROOT/gf180mcuD"
uv run --script sim/switch-loading/measure_tree.py --routed --pdk "$PDK_ROOT/gf180mcuD"
```
