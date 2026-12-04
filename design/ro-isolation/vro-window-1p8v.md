# Oscillator VRO supply current at 1.8 V: corners, read-mode capture, step convergence and Monte Carlo

The controller reroute changed the extracted oscillator clock loads. This campaign repeats the 1.8 V qualification against the routed DEF and SPEF in the measurement manifest. The allowance is 0.100 µA. The earlier results and fleet provenance remain available at the [prior revision](https://github.com/2AMLogic/gf180-cryo-char/blob/13d942fc0f37e44a5fb9cd2ead4b1455cbcbbc2b/design/ro-isolation/vro-window-1p8v.md).

## What ran

The fleet ran the 841 transients with ngspice 47. The reduction matched every deck hash against the deck rendered from the current inputs, verified the staged circuit includes, and counted overlapping completed submissions once. All 841 waveforms reduced successfully. The archived report lists the 11 contributing jobs and their request and result hashes. [Measurement manifest](measurements-1p8v.manifest.json) · [Fleet report](measurements-1p8v.report.json.gz)

All contributing workers reported the same GF180D open_pdks revision, f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7. The three FF cases at 1.8 V also appeared in the independent 72-point sweep and agree to the precision of the recorded results.

## Corners at 1.8 V

Added VRO current in µA and the isolated frequency of the same run. Pass means at most 0.100 µA.

| Corner | Port | Added VRO current (µA) | Headroom to 0.100 µA (µA) | Isolated frequency (MHz) | vs 0.100 µA |
|---|---|---|---|---|---|
| FF, −40 °C, 3.6 V | 0, 7T | 0.05084 | 0.04916 | 23.181 | pass |
| FF, −40 °C, 3.6 V | 2, 9T | 0.05477 | 0.04523 | 24.547 | pass |
| FF, −40 °C, 3.6 V | 3, 12T | 0.09244 | 0.00756 | 40.553 | pass |
| TT, 25 °C, 3.3 V | 0, 7T | 0.02995 | 0.07005 | 13.186 | pass |
| TT, 25 °C, 3.3 V | 2, 9T | 0.03201 | 0.06799 | 14.006 | pass |
| TT, 25 °C, 3.3 V | 3, 12T | 0.06311 | 0.03689 | 26.908 | pass |
| SS, 125 °C, 3.0 V | 0, 7T | 0.01693 | 0.08307 | 7.206 | pass |
| SS, 125 °C, 3.0 V | 2, 9T | 0.01829 | 0.08171 | 7.668 | pass |
| SS, 125 °C, 3.0 V | 3, 12T | 0.04240 | 0.05760 | 17.787 | pass |

Fast, −40 °C with a 3.6 V controller is the worst corner on every family; typical 25 °C with a 3.3 V controller adds 0.02995–0.06311 µA and slow 125 °C with a 3.0 V controller 0.01693–0.04240 µA. Every family passes at every corner. Headroom at the worst corner is 0.04916 µA (7T), 0.04523 µA (9T) and 0.00756 µA (12T); 12T's is smaller than any unquantified mismatch or measurement error, which is what the rest of this record quantifies.

## Transient step convergence at 1.8 V

Halving the transient step at FF, −40 °C (15 ps to 7.5 ps, same 600 ns window):

| Port | Full step (µA) | Half step (µA) | \|Δ\| (µA) |
|---|---|---|---|
| 0, 7T | 0.05084 | 0.05107 | 0.00023 |
| 2, 9T | 0.05477 | 0.05468 | 0.00009 |
| 3, 12T | 0.09244 | 0.09256 | 0.00012 |

At 1.8 V the maximum change in added current is 0.00023 µA. The corresponding maximum over the 1.4 V and 3.6 V checks is 0.000392 µA. Each family’s 1.8 V step error contributes to its uncertainty below. [VRO operating-window record](vro-window.md)

## Read-mode capture at 1.8 V

Receiver (`read`) tied to the controller rail so the switched receiver drives the level shifter. Same pass criterion as the 1.4 V read rows: every capture window holds exactly one divider toggle.

| Corner | Port | Capture windows | Windows with one toggle | Receiver min (mV) | Receiver max (V) | Capture |
|---|---|---|---|---|---|---|
| FF, −40 °C, 3.6 V | 0, 7T | 11 | 11 | -23.17 | 1.821 | pass |
| FF, −40 °C, 3.6 V | 2, 9T | 12 | 12 | -29.94 | 1.828 | pass |
| FF, −40 °C, 3.6 V | 3, 12T | 21 | 21 | -22.87 | 1.821 | pass |
| TT, 25 °C, 3.3 V | 0, 7T | 18 | 18 | -24.93 | 1.822 | pass |
| TT, 25 °C, 3.3 V | 2, 9T | 20 | 20 | -32.95 | 1.829 | pass |
| TT, 25 °C, 3.3 V | 3, 12T | 40 | 40 | -20.69 | 1.815 | pass |
| SS, 125 °C, 3.0 V | 0, 7T | 13 | 13 | -25.98 | 1.819 | pass |
| SS, 125 °C, 3.0 V | 2, 9T | 14 | 14 | -35.28 | 1.824 | pass |
| SS, 125 °C, 3.0 V | 3, 12T | 36 | 36 | -22.55 | 1.808 | pass |

All nine corner × port points capture: 11–40 windows each, one toggle in every window, the receiver swinging to VRO (1.81–1.83 V) with 20–35 mV of undershoot. In `isolated` mode the pass device is off and the receiver stays clamped: every isolated run in this record, Monte Carlo included, has zero toggles, a translated high below half the controller supply, and a receiver maximum under 1.5 mV.

## Monte Carlo at 1.8 V

Two sets, 100 samples each, every sample a paired `isolated`/`unloaded` run at the same seed. `ff-mismatch`: section `ff`, −40 °C, `sw_stat_global=0`, `sw_stat_mismatch=1` (per-instance `delvto` and `mulu0` only), 12T only, seed 20261130 + sample. `statistical-m40c`: section `statistical`, −40 °C, `sw_stat_global=1`, `sw_stat_mismatch=1`, `mc_skew=3`, all three families, seed 20261230 + sample. `mc_skew` multiplies every global term of the PDK's statistical section and no mismatch term, so this set samples the wafer-level spread at three times its nominal σ on top of full mismatch: a deliberately pessimistic set. The bare-ring netlist of a paired `unloaded` run carries two grounded devices of the switch geometry inserted where the read netlist places its pass and bleed devices, so ngspice draws the same per-instance `agauss` for every core device in both halves of a pair (`test_paired_netlists_add_two_grounded_devices_at_the_switch_position`). The pairing holds: across 100 seeds the isolated and unloaded frequencies of a pair agree to at most 50.9 ppm, while the seed-to-seed frequency spread is 6–7.6 % in the global sets and 0.10 % with mismatch alone.

| MC set | Port | Samples | Mean (µA) | σ (µA) | Min (µA) | Max (µA) | Mean + 3σ (µA) | Samples > 0.100 µA | Max \|Δf/f\| pairing (ppm) | σ(f)/f (%) |
|---|---|---|---|---|---|---|---|---|---|---|
| ff-mismatch | 3, 12T | 100 | 0.09252 | 0.00027 | 0.09203 | 0.09362 | 0.09331 | 0 | 46.3 | 0.10 |
| statistical-m40c | 0, 7T | 100 | 0.03326 | 0.00246 | 0.02817 | 0.04067 | 0.04064 | 0 | 4.8 | 7.51 |
| statistical-m40c | 2, 9T | 100 | 0.03574 | 0.00266 | 0.03020 | 0.04389 | 0.04373 | 0 | 11.9 | 7.59 |
| statistical-m40c | 3, 12T | 100 | 0.07041 | 0.00423 | 0.06018 | 0.07987 | 0.08310 | 0 | 50.9 | 6.07 |

No sample of any set exceeds 0.100 µA. On 12T the FF-corner mismatch set is the binding one: mean 0.09252 µA, σ 0.00027 µA, largest sample 0.09362 µA. The 3×-skewed global set is wider (σ 0.00423 µA) but centred lower (0.07041 µA), its largest sample 0.07987 µA: the foundry FF corner with mismatch is more extreme than typical plus three nominal global sigmas. The observed maximum exceeds mean + 3σ in three of the four sets, so the worst case below takes the larger of the two.

**Controls.** Resubmitting sample 0 of each set at its own seed (`control-repeat`) reproduces its measured values exactly, so a seed determines the draw across fleet jobs. Setting a seed with the statistics switches off (`control-seed1`, `control-seed2`) reproduces the deterministic FF corner exactly, so the seed does not perturb a non-statistical run.

## Verdict at 1.8 V

Rule: the worst case of a family is the larger of its worst corner and its Monte Carlo upper bound, the upper bound being the larger of mean + 3σ and the largest sample over its sets; the uncertainty is the step error plus the largest σ over its sets; the family is **claimed at 1.8 V only if worst case + uncertainty is at most 0.100 µA**. The upper bound was first taken as mean + 3σ alone and widened to the larger of the two after the first complete reduction showed the observed maximum above mean + 3σ in three of the four sets; the change only makes the rule stricter and moves no verdict.

| Port | Worst corner (µA) | MC upper bound (µA) | Step Δ (µA) | MC σ (µA) | Uncertainty (µA) | Worst case + uncertainty (µA) | Verdict at 1.8 V |
|---|---|---|---|---|---|---|---|
| 0, 7T | 0.05084 | 0.04067 | 0.00023 | 0.00246 | 0.00269 | 0.05353 | claimed |
| 2, 9T | 0.05477 | 0.04389 | 0.00009 | 0.00266 | 0.00276 | 0.05752 | claimed |
| 3, 12T | 0.09244 | 0.09362 | 0.00012 | 0.00423 | 0.00435 | 0.09797 | claimed |

All three families qualify under the rule: 7T 0.05353 µA, 9T 0.05752 µA and 12T 0.09797 µA against 0.100 µA. The 12T margin is 0.00203 µA. The ratified V2A specification claims 1.4 V. The 1.8 V results above address its measurement follow-up. The 2.6 V and 3.6 V measurements still exceed the allocation. [Decision 0002](../../spec/0002-oscillator-vro-window.md)

**Limits of this evidence.** 100 samples per set bound the tail at roughly the 99th percentile, and the 3σ term assumes the added current is Gaussian across seeds. The statistical set runs at −40 °C only, the temperature the corners show to be worst. The uncertainty adds the wider σ of the global set to the upper bound of the mismatch set: conservative, but a composition rather than one modelled distribution. 12T's claim rests on a 2 % margin and would fail under an uncertainty of 0.00638 µA or more.

## Replay of the committed FF rows

| Port | This record, FF 1.8 V (µA) | measurements.csv, FF 1.8 V (µA) | Δ (µA) |
|---|---|---|---|
| 0, 7T | 0.05084 | 0.05084 | +0.0e+00 |
| 2, 9T | 0.05477 | 0.05477 | +0.0e+00 |
| 3, 12T | 0.09244 | 0.09244 | +0.0e+00 |

## Reproduce

```sh
python3 design/ro-isolation/measure-1p8v.py derive
```

This regenerates every table above from the committed CSV; no simulator or PDK is needed, and `test_record_tables_reproduce_byte_for_byte` byte-compares it with this file. Regenerating the CSV from waveforms is `render`, `run` and `reduce` as in the module docstring; the run goes to the batch fleet and needs `--wait-for-capacity 600`.
