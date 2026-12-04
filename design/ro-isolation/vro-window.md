# Oscillator VRO supply current per VRO against the 100 nA budget

The tables use the 72 isolation measurements from the rerouted controller at `92f91f1` (CSV SHA-256 `3fc40093edf715df0987092adda871b328be327c6a3de3690e098a735a5621a6`). The independent residual check uses the rerouted ring measurements at `6345c04`. The pre-reroute isolation and ring records are preserved at `2256b98` and `120bcc1`, respectively. [Isolation measurements](measurements.csv) · [Ring measurements](../rings/measurements.csv) · [Derivation](vro-window.py) · [Derived table](vro-window.csv)

The residual is the added VRO current of the direct-connected level shifter (`original` mode in #28). The isolated error is the added VRO current of the switched receiver in current-measurement mode (`isolated` mode: pass NFET off, receiver clamped to VSS). Both compare against the bare oscillator, which is the `unloaded` control with its grounded shifter's separately metered quiescent current removed; this is `current_errors` in [measure.py](measure.py). The #27 record used the same subtraction, and its ammeter source `VSHIFTLO` means the residual is the current into the ring core's supply pin by construction, not a shared-rail inference. Pass means the added current is at most **0.100 µA**, the proposed `RO VRO current` allowance in [selection-readout.md](../../spec/selection-readout.md).

## Added VRO current per port and VRO

Fast corner, −40 °C, controller 3.6 V, full transient step. Added current in µA; **bold** isolated error exceeds 0.100 µA (every residual value shown also exceeds it). — : no run connects the shifter directly at that VRO.

| VRO | Port 0, 7T residual | Port 0, 7T isolated | Port 2, 9T residual | Port 2, 9T isolated | Port 3, 12T residual | Port 3, 12T isolated |
|---|---:|---:|---:|---:|---:|---:|
| 1.4 V | 0.28077 | 0.02355 | 0.29790 | 0.02518 | 0.54269 | 0.04688 |
| 1.8 V | — | 0.05084 | — | 0.05477 | — | 0.09244 |
| 2.6 V | — | **0.11473** | — | **0.12279** | — | **0.19351** |
| 3.6 V | 2.82846 | **0.19491** | 2.98453 | **0.20712** | 4.27689 | **0.31717** |

**Pass and fail.** With the switched receiver every port meets 0.100 µA at **1.4 V and 1.8 V** and every port exceeds it at **2.6 V and 3.6 V**. The boundary lies between 1.8 V and 2.6 V; the grid does not resolve it. At 1.8 V the remaining headroom is 0.04916 µA (7T), 0.04523 µA (9T) and 0.00756 µA (12T). At 1.4 V the typical 25 °C point with a 3.3 V controller adds 0.01272–0.03025 µA and the slow 125 °C point with a 3.0 V controller adds 0.00699–0.02031 µA; both pass. Halving the transient step at 1.4 V and 3.6 V gives a maximum change of 0.000392 µA in the isolated error. Without the switch the residual exceeds the budget on every family at every fast-corner VRO it was measured at (2.8–5.4× the budget at 1.4 V and 28–43× at 3.6 V) and on every family at typical, 25 °C, 1.4 V (0.14801, 0.15741 and 0.34329 µA). At slow, 125 °C, 1.4 V only 12T exceeds it (0.22756 µA); 7T (0.08061 µA) and 9T (0.08609 µA) pass.

## Equivalent output capacitance

A load C charged once per cycle from the VRO rail draws C · VRO · f. Dividing each added current by VRO × f of the run it was measured in gives an equivalent capacitance (µA ÷ V ÷ MHz = pF). Fast corner, full step.

| Port | Residual 1.4 V | Residual 3.6 V | Isolated 1.4 V | Isolated 1.8 V | Isolated 2.6 V | Isolated 3.6 V |
|---|---:|---:|---:|---:|---:|---:|
| 0, foundry 7-track | 14.95 fF | 14.51 fF | 1.254 fF | 1.218 fF | 1.117 fF | 1.000 fF |
| 2, foundry 9-track | 15.06 fF | 14.45 fF | 1.273 fF | 1.240 fF | 1.128 fF | 1.003 fF |
| 3, OSU 12-track | 15.04 fF | 14.73 fF | 1.299 fF | 1.266 fF | 1.183 fF | 1.093 fF |

The residual's equivalent capacitance is 14.45–15.46 fF across the measured families, voltages and corners, a 7% spread across a 2.6× voltage range and a 21× overall frequency range (3.76–80.6 MHz). The independent ring measurements at FF, −40 °C and 1.4 V give 14.93, 15.04 and 15.02 fF for ports 0, 2 and 3. **The loading mechanism is confirmed**: the residual is one capacitive load of about 15 fF, the same on each family, presented by the level shifter's input stage to the oscillator output buffer. It is not a shared-rail subtraction artefact.

The isolated error is also capacitive: 1.00–1.38 fF, about one twelfth of the residual. That is the switched receiver's remaining load on the output buffer, the pass device's junction and overlap capacitance and the 6.7 µm Metal3 run to it. Its equivalent capacitance falls as VRO rises, from 1.25–1.30 fF at 1.4 V to 1.00–1.09 fF at 3.6 V, consistent with reverse-biased junction capacitance. A constant-capacitance model at the 1.4 V value therefore upper-bounds every measured point, and the grid shows no term that grows faster than C · VRO · f. Because the error is capacitive it rises with VRO × f by construction: the exceedance at 2.6 V and 3.6 V is the same ≈1.2 fF load at a higher rail and frequency, and needs no new voltage-driven path to explain it.

**Basis of the 100 nA bound.** The bound is one tenth of an assumed 1 µA supply signal, but the bare oscillator in this grid draws 18–423 µA (`unloaded`, FF, −40 °C). The added current is 0.066–0.11 % of that at the 2.6 V and 3.6 V points, about 90–150× inside the one-tenth intent. The absolute allowance is unchanged and the exceedances stay in #2.

## Qualified window and routing

[selection-readout.md](../../spec/selection-readout.md) sets the 0.100 µA allowance as one tenth of an assumed 1 µA supply signal and names no VRO operating window; decision 0001 does not either. With no basis to exclude 2.6 V or 3.6 V from the intended window, this record treats them as in-window (Champion's note on #62). The switched receiver therefore exceeds the budget inside the intended window.

[Decision 0002](../../spec/0002-oscillator-vro-window.md) offered two rows: V2A, qualify the oscillator supply-current budget at the low rail only, and V2B, commission a high-supply isolation redesign. The operator ruled on 2026-11-30 (#64): V2A is ratified and V2B is struck and not commissioned. The qualified VRO operating window for the oscillator supply-current budget is therefore VRO = 1.4 V at the recorded corners; the subsequent 1.8 V fleet qualification and its uncertainty are recorded in the linked measurement report at the end of this document. Decision 0002 remains the authority for the operating window. The 2.6 V and 3.6 V readings above stay exceeded allocations and are routed to #2 below. No spec row or bound is changed by this record, and relaxing 0.100 µA is not proposed.

The failing structure codes route to **#2**, as `selection-readout.md` requires ("Record every exceeded allocation by code, condition and sign"; "record the failing terminal, bias and structure code in #2"): 482 and its replica (foundry 7-track), 483, 484 and their replicas (foundry 9-track), and 487 and its replica (OSU 12-track), each at VRO = 2.6 V and 3.6 V, FF, −40 °C, controller 3.6 V, terminal VRO, positive added current.

## Controls

`verification/test_ring_layout.py` still asserts that the #27 residual exceeds 0.100 µA at 1.4 V. #28 did not change that control and neither does this record: it describes the direct-connected shifter, which still fails. `verification/test_ro_isolation.py` re-derives this table from the two CSVs and checks it against `vro-window.csv`, the pass/fail pattern, the capacitance bounds, the step sensitivity, the unchanged budget row and the ratified status of decision 0002 with its struck V2B row.

## Replay

```sh
python3 design/ro-isolation/vro-window.py
python3 design/ro-isolation/vro-window.py --output /tmp/vro-window.csv
```

The first form compares the derived rows with the committed record. No simulator or PDK is needed.

Appended 2026-11-30 (issue #81, decision 0002 V2A follow-up): the 1.8 V qualification — TT/SS corners, read-mode capture, the halved-step check and Monte Carlo with the per-family verdict — is recorded in [vro-window-1p8v.md](vro-window-1p8v.md), derived from [measurements-1p8v.csv](measurements-1p8v.csv).
