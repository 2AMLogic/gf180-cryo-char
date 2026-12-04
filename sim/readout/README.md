# Measurement-path reference benches

Run `python3 sim/readout/cold_start.py` from a clean checkout with Python 3.12 and ngspice 46. Install ngspice with your package manager or set `NGSPICE` to the path of its executable. The script downloads three SHA-256-checked model files (about 1.5 MB) from the [shuttle PDK](https://github.com/wafer-space/gf180mcu/tree/ac7d8696de96a4d708e768b607ae37f02207a354/gf180mcuD). For offline use, set `CRYO_SHUTTLE_PDK` to that checkout’s `gf180mcuD` directory. The script checks the same hashes before simulation. Hosted CI also reproduced the full bench with Ubuntu’s ngspice 45.2. ngspice 47 rejects the full pad’s rail capacitor with `unknown parameter (e9)`. Use a compatible binary for the full-cell replay.

All circuits use the typical GF180MCU-D models at 25 °C and 3.3 V. The output currents include the switch junctions. The bounds in the runner detect changes to these recorded controls. They do not establish an operating range for the die.

| Circuit | Stimulus | Reference result |
|---|---|---|
| Single open transmission gate | Measured port at 0 V, far terminal at 3.3 V and 0 V | 68.197 fA and 63.532 fA. Either exceeds the proposed 5 fA aggregate switch budget. |
| Two open transmission gates with driven midpoint and isolated instrument-side bodies | Sweep the sense node from 1 mV to 3.299 V, far terminal at either rail, guard tracking error −1, 0 or +1 mV | One branch reaches 2.1351, 0.1371 and 0.1351 fA at gmin of 1e-12, 1e-15 and 1e-19 S. Each maximum covers six sweeps of 201 bias points. The bench checks the measured sense voltage, far-terminal voltage and guard tracking error for every point. |
| Foundry analog pad with both supply domains held by ideal sources | Sweep the unloaded pad 0–3.3 V. Measure AC admittance at 1.65 V and 10 kHz with an ideal disconnected terminal as control. | 874.24 fF for one pad, or 549.30 pA RMS at 10 mV RMS. With ngspice 46 the largest absolute DC reading changes from 3,303 fA at the default shunt to 0.89 fA at gmin=1e-19 S. The disconnected terminal reads zero. |

The guard is an ideal tracking source with a 1 kΩ link to the midpoint. The per-branch number excludes other branches, the driver and well implementation. The pad model includes both ESD diodes and its supply-to-supply circuit. Its AC result puts a matched-open calibration requirement on the fixture. Its tiny DC residual depends on simulator precision. The complete path still needs extracted all-branch loading, pad/fixture calibration and instrument-resolution evidence. [Experiment and controls](https://github.com/2AMLogic/gf180-cryo-char/issues/2#issuecomment-7185325327)

## Routed capture grids

From the repository root, stage and collect the 68 extracted oscillator cases, 44 open_pdks receiver cases and 12 unloaded controls in one request. The wafer.space request stages two further receiver cases with their pinned model files. The controller request measures the five direct-capture operating points on each of eight ports.

```sh
python3 sim/readout/capture_grid.py render open_pdks "$work/open"
python3 sim/readout/capture_grid.py render wafer-space "$work/wafer" --wafer-pdk "$shuttle_pdk"
python3 sim/readout/capture_grid.py render open_pdks "$work/controller" --controller
for grid in open wafer controller; do
    klt sim "$work/$grid/request.json" --backend batch --wait-for-capacity 600 \
        --max-units-per-job 21 --max-concurrent-jobs 2 -o "$work/$grid-out" \
        --report-out "$work/$grid-out/report.json"
done
python3 sim/readout/capture_grid.py reduce open_pdks "$work/open-out"
python3 sim/readout/capture_grid.py reduce wafer-space "$work/wafer-out"
python3 sim/readout/capture_grid.py reduce open_pdks "$work/controller-out" --controller
```

Set `work` to a scratch directory and `shuttle_pdk` to the wafer.space `gf180mcuD` directory at `ac7d8696de96a4d708e768b607ae37f02207a354`. The recorded run used KLT client `d74c3b0bd80076ad752dada8aed0f8046fa2ae11`, ngspice 47 and the open_pdks worker revision in the measurement manifests. The reducer compares the returned deck against the current controller tree, checks the staged include digests and verifies each waveform against its unit receipt. It writes CSVs in the result directories. The crossing table contains both PDK groups in their original order. [Ring evidence](../../design/rings/measurements.manifest.json) · [Receiver and controller evidence](../../design/ro-crossing/measurements.manifest.json)
