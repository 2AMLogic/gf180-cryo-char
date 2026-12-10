# 0002 — Oscillator VRO supply-current operating window

Status: RATIFIED on merge

Proposed amendment: [Decision 0005](0005-oscillator-receiver-mode.md#qualification-status) narrows V2A on ratification. It retains the 1.4 V simulation result at the recorded corners and makes supply-current qualification pending fixture or silicon measurements.

The rows below take effect on merge after independent EE and market review and operator approval of the same revision. A push starts those reviews over. This record changes no row or bound of decision 0001: the `RO VRO current` allowance stays at 100 nA and relaxing it is not proposed.

## Decision

With the switched receiver from PR #28, the ring oscillators' added VRO supply current meets the proposed 100 nA allowance at VRO = 1.4 V and 1.8 V and exceeds it at VRO = 2.6 V and 3.6 V on all three families at FF, −40 °C with a 3.6 V controller: 0.115–0.194 µA at 2.6 V and 0.195–0.317 µA at 3.6 V, against 0.024–0.092 µA at 1.4 V and 1.8 V. The added current is a 1.0–1.3 fF capacitive load times VRO × f, so no fixed current allowance can be met at every rail voltage. [Evidence record](../design/ro-isolation/vro-window.md)

Decision 0001 and the readout record name no VRO operating window. This record offered two rows and asked the operator to ratify exactly one of V2A or V2B and strike the other before ratification. The operator ruled on 2026-11-30 (#64): V2A is the ratified row and V2B is struck and not commissioned. The oscillator supply-current budget is therefore qualified at VRO = 1.4 V only. VRO = 1.8 V is measured passing at one corner (FF, −40 °C) but is not claimed: its qualification is the verification V2A names, tracked in #81 for the 2026-12-09 freeze. No claim is made at 2.6 V or 3.6 V; they stay unresolved exceeded allocations.

**Basis of the 100 nA bound.** `selection-readout.md` defines 100 nA as one tenth of an *assumed* 1 µA oscillator supply signal. The measured bare-oscillator supply current in the same grid (`unloaded` mode, FF, −40 °C) is 18–423 µA, 18–423× the assumed signal. Against it the added current is 0.066–0.11 % at the two exceeded rails (0.1147–0.3171 µA against 104–423 µA), about 90–150× inside the one-tenth intent. The absolute 100 nA allowance is unchanged and the exceedances stay recorded in #2; this is context for the reader, not a relaxation.

| Row | Bound on ratification | Verification before delivery |
|---|---|---|
| V1. Recorded result | The per-VRO table in the evidence record, derived from `design/ro-isolation/measurements.csv` at `2256b98`, is the recorded result for the switched receiver. Later records append to it and none edit it. The exceeded allocations are recorded in #2 by structure code, VRO and sign and stay visible after the freeze. | `python3 design/ro-isolation/vro-window.py` reproduces the table and `python3 -m unittest verification.test_ro_isolation` passes. The #2 entry names codes 482, 483, 484, 487 and their replicas at VRO 2.6 V and 3.6 V. |
| V2A. Qualify at 1.4 V; 1.8 V pending | The oscillator supply-current budget is qualified only at the measured point VRO = 1.4 V at the recorded corners (fast −40 °C, typical 25 °C, slow 125 °C). VRO = 1.8 V is not claimed: it is measured passing at FF, −40 °C only, with 0.00756 µA headroom on the OSU 12-track port. At VRO = 2.6 V and 3.6 V the ring supply-current reading is reported as an exceeded allocation and is unresolved. Nothing is claimed above 1.4 V. Frequency readout is unaffected. | Before any point at 1.8 V is claimed (#81, before the 2026-12-09 freeze): qualify 1.8 V at the slow and typical corners, add Monte Carlo and mismatch evidence, a `read`-mode capture at 1.8 V, and carry the 0.00756 µA headroom together with the measurement uncertainty. |
| ~~V2B. High-supply isolation~~ Struck, not commissioned (operator ruling in #64, 2026-11-30) | ~~The window stays open to 3.6 V. A high-supply receiver isolation redesign brings the added VRO current under 100 nA at 2.6 V and 3.6 V on all three families at FF, −40 °C with a 3.6 V controller, without changing the readout capture.~~ | ~~A new isolation record repeats the #28 grid with every point at most 0.100 µA, keeps the 1.4 V and 1.8 V results and the read-mode captures, and re-runs DRC and LVS on the changed views. It lands before the December 9 freeze; otherwise V2A applies.~~ |

[Selection, readout and leakage budgets](selection-readout.md) · [Switched receiver and its measurements](../design/ro-isolation/README.md)
