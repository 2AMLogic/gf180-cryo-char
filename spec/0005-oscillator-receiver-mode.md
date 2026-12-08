# 0005 — Oscillator receiver mode from the select register

Status: proposed

This decision takes effect when the independently reviewed revision merges after operator ratification. It changes the die plan's receiver-mode interface and the ring-oscillator readout procedure, adds a package-current acceptance test, and narrows Decision 0002's V2A qualification. Both the EE and the market review apply to that revision, and a push starts them over. It is numbered 0005 because open PR #416 already proposes `spec/0004-run3-block-cuts.md`; renumber it to 0004 if that PR closes without merging.

## Decision

The operator ruled on 2026-12-07 (attended round `20261207-r28`, question `r28-cc259`, recorded on #257): the oscillator receiver mode is selected through the controller, not through a bond — "I think pads will be limited; we should use the register bit." This record replaces the closed PR #259, which had proposed south `bidir[2]` as a `RO_READ` input. [Operator resolution](https://github.com/2AMLogic/gf180-cryo-char/issues/257#issuecomment-7473440596) · [Ruling context](https://github.com/2AMLogic/gf180-cryo-char/issues/257#issuecomment-7473446364) · [Closed PR #259](https://github.com/2AMLogic/gf180-cryo-char/pull/259)

| Item | Decision |
|---|---|
| Interface | Select-register bit `SEL1[4]`, the committed `RO_READ` output of the shared die's `sel_reg`. It enters `cryo_char_block` as one south input beside `ADDR`, `MEAS_EN` and `RO_EN` (the block contract of PR #416 is pending) and drives the bank terminal `read` and the input of the complement inverter. |
| Reset default | 0 = isolated supply-current measurement (current mode). |
| Complement | One GF180 7-track inverter (`inv_1`) on the controller supply makes `read_b` on die. |
| `RO_EN` | Independent of the mode bit. It starts the selected oscillator in either mode. |
| `bidir[2]` | Unconnected on the standalone package, with all seven pad controls tied low as Decision 0001 assigns. On the shared die that bond is `SPI_SCLK`. No pad drives the receiver. |
| Fixture sequence | Stop the oscillator first, change the mode while it is stopped, confirm by readback, then raise `RO_EN`. From a running oscillator that is three `SEL1` writes; from an already stopped ring the first is omitted. |

As of gf180-ws-run3 `bf0397ba014f` (2026-12-07, PR gf180-ws-run3#44, issue gf180-ws-run3#39): `SEL1` is register `0x01`; bit 4 is `RO_READ`; bits 3:0 are `{RO_EN, MEAS_EN, ADDR[9:8]}`; bits 7:5 read 0. `SEL0` (`0x00`, `ADDR[7:0]`) loads a shadow only. A `SEL1` write copies the shadow and the new upper bits to all 13 outputs on the CLK edge that recognizes the 16th `SPI_SCLK` rising edge of the frame. Readback returns the committed value. The die wiring of `ro_read_o` to the block is gf180-ws-run3#8 and is open. [Register source](https://github.com/2AMLogic/gf180-ws-run3/blob/bf0397ba014f/src/sel_reg.sv)

## Receiver modes and supply domains

| `SEL1[4]` | Gates (`read`, `read_b`) | Receiver | Measurement |
|---|---|---|---|
| 0 (reset) | 0, 1 | The pass NFET opens and the clamp holds the shifter input at local ground. The selected oscillator still runs. | Isolated supply-current measurement of the selected ring through pair 1 and pair 2. |
| 1 | 1, 0 | The pass NFET couples the oscillator to the shifter and the clamp opens. Passing a full VRO high requires `VDD ≥ VRO + Vth(Vsb)` at the pass NFET. | After the oscillator settles and the shifter gives a valid digital crossing, divided frequency readout at `RO_OUT` (ring frequency ÷ 1,024). |

The receiver controls are controller-domain (VDD, nominal 3.3 V) logic. The pass NFET and clamp are 3.3 V devices switching the selected ring's VRO-domain output. Each of the eight level shifters draws from two rails: its low-side inverters from the bank's `vro` and its cross-coupled stage from `vprog`, which the carrier straps to VDD. The complement inverter is a VDD load. The metered VRO force current therefore includes, in both modes, the selected shifter's low-side current (residual when clamped) and the loading of the pass switch, and all eight shifters share the bank VRO feed. This answers the EE findings on PR #259 (supply attribution). [Bank terminals and supplies](../design/bank/README.md#terminals) · [Oscillator bank netlist](../design/bank/ro_bank.spice)

Evaluate the pass NFET threshold with body effect at the high receiver-node voltage, using the local gate drive and return potentials at the claimed condition. The receiver high is limited by the gate voltage minus that threshold. For example, the FF, −40 °C, 3.6 V VRO and 3.6 V logic read-mode row for port 0 shows 2.825 V at `rx` against a 3.669 V ring peak. The bench still captured transitions at that point. Verify the translated logic levels and divider activity at each claimed frequency point. [Corner measurements](../design/ro-isolation/measurements.csv)

For an isolated-current point, confirm periodic activity in a separate frequency-mode reading of the same selected ring at the same sensed VRO. Use the fixture sequence below to change modes. During the current-mode measurement require the receiver output below the divider input threshold and `RO_OUT` quiet. The clamp prevents the ring's activity from reaching the divider in current mode. This answers the second EE finding on PR #259.

## Fixture sequence

1. If the oscillator may be running, write `SEL1` with `RO_EN` = 0 and the **old** `RO_READ`, with `MEAS_EN` and `ADDR[9:8]` unchanged. Do not change the mode in this write: the shared register commits `RO_EN` and `RO_READ` on the same CLK edge (an Icarus replay of the cited `sel_reg` RTL shows both moving at the same simulated instant), and the settling deck grounds every enable throughout, so no simulation bounds the skew between disable and a mode change on a running ring. A ring that is already stopped can skip this step.
2. With the oscillator stopped, write `SEL1` with `RO_EN` = 0 and the new `RO_READ`. All 13 outputs commit on one CLK edge and the sixteen receiver gates take the new mode.
3. Read `SEL1` back and require the committed value.
4. Write `SEL1` with `RO_EN` = 1 and the same `RO_READ`. The oscillator starts in the selected mode.

Consecutive commits are one serial frame apart at least. `SPI_SCLK` is at most CLK/8, so the next `SEL1` commit follows no sooner than 128 CLK cycles after the previous one, 5.12 µs at the 25 MHz CLK, before the `CS_N_SEL` gaps. In the extracted bank the last of the sixteen gates holds the new mode 1.09 ns (to frequency) and 1.53 ns (to current) after a 0.2 ns edge at `read` at the typical corner and 25 °C, and 1.71 ns and 2.49 ns at SS and 125 °C, sampled at 5 ps. The frame spacing exceeds the slowest of these by more than three orders of magnitude, so the bus timing bounds the wait and no further dwell is specified. The route from the register to the block pin is not in that simulation; gf180-ws-run3#8 bounds it. `READY` reports address selection and says nothing about the mode bit. [Mode-change settling](../flow/shuttle-stream/device-carrier/bank-mode-settle.json)

## What the simulated receiver shows

The bench drives `read` with an ideal logic source at the bank terminal and makes `read_b` with one controller-supply `inv_1`. It includes the bank extracted from the recorded isolated-return mask with distributed RC on both controls, and the placed divider clock tree with its twelve flip-flop loads. Those loads are one bench toggle flip-flop: in the generated `routed_ring.tree(0, "clk482")` one flip-flop D input is on `d` and eleven are on zero, `XINV` feeds the inverted output back to D, and all twelve resets use the bench reset. The actual divider in `rtl/cryo_char_ctrl.v` is a ten-bit counter released by `armed[1]`; its reset and count paths are not simulated in either mode. It has no pad model, no pad-route parasitics and no package pin; the earlier pad-based records are kept with a `-superseded` suffix and are not evidence for this interface. At 25 °C, 3.3 V logic, 1.8 V VRO and code 482 (7T), nominal corner only:

| State | Ring frequency | VRO current | Bench toggle flip-flop |
|---|---:|---:|---|
| Current mode (`read` = 0) | 13.19673 MHz | 23.399225 µA | 0 flip-flop transitions in 4 windows; receiver output at most 0.218 mV |
| Frequency mode (`read` = 3.3 V) | 13.19682 MHz | 24.5190 µA | 4 flip-flop transitions in 4 windows; translated output peaks at 3.313 V |
| Grounded pass-drain control, current mode | 13.19673 MHz | 23.383630 µA | 0 flip-flop transitions |
| All enables low | stopped | 0.002235 µA | — |

Isolated current minus the grounded pass-drain control is 15.59 nA at one nominal point. The control ties the selected pass NFET's oscillator-side drain to local VSS and keeps the shifter on metered VRO. The recorded `bare` bench state and `low_minus_bare_ua` field refer to this control. Both runs include residual shifter current. The bench has no separate shifter-current probe to resolve its contribution to the difference. The current-mode VRO current carries a second-harmonic peak of 0.44945–0.45034 µA at 26.39 MHz over three cycles at the ideal VRO source. The stalled-ring control draws 0.7786 µA with a largest second harmonic of 0.012 nA. These endpoints describe the nominal simulation. Package, fixture and cryogenic qualification still require measurements. [Nominal receiver measurements](../flow/shuttle-stream/device-carrier/receiver-measurements.json) · [Bank currents and spectrum](../flow/shuttle-stream/device-carrier/bank-current-spectrum.json) · [Bench](../flow/shuttle-stream/measure_receiver_mode.py)

Bank mask `87600d0f…`, source bank `e79ebbda…`, extracted bank `971bec1a…` (mode bench) and `bc8de92a…` (settling bench), MOS models `f6f4a96e…` and 7-track library `0e126c5e…` from open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`; KLayout Tools 0.9.2 and ngspice 47 on Linux. Each record carries the full digests.

## Package-current qualification references

The three whole-bank currents of PR #259 stand unchanged: **M**, the mux-isolated package bank in current mode; **I**, the intact isolated reference bank with direct Kelvin feeds; and **B**, the bare reference bank whose selected pass device is omitted and whose shifter is powered separately. Each reference bank has its own force and sense contacts to VRO and to local VSS, bypassing the mux. At each claimed address match the ring family, replica position, layout and routing, enable only the corresponding ring, and keep the seven idle rings, their pass devices, shifters and output loads. Match the logic supply, local return potential and temperature across the three readings. Decision 0001 requires `abs(M − I) + U_mux ≤ 100 nA`; this decision applies `abs(M − B) + U_total ≤ 100 nA` to the package-to-bare comparison, and both tests must pass independently. [Decision 0001 qualification](selection-readout.md#ac-resistance-and-oscillator-current-qualification)

Before either comparison, extract the multi-tap resistive networks of `ring_vro` and `ring_vss` and the S1/S2 sense paths per address. Solve the network for the mean bank-terminal potentials `VRO_bank` and `VSS_bank`, or bound the errors from omitted intermediate tap currents and finite sense-path drops on both rails. Match the I and B Kelvin DC voltages to those potentials and carry the residual DC error into `U_mux` and `U_total`.

**Terminal ripple (first open finding on PR #259).** Matching mean terminal potentials does not match their waveforms, and matching the dynamic feed impedances does not establish equal waveforms: the bare coupon omits the selected pass device and powers its shifter separately, so its harmonic load current can differ from the package bank's. Two loads drawing the same 23.4 µA through identical 100 Ω supply and 50 Ω return paths, with harmonic currents of 0.450 and 0.225 µA, see identical DC voltages but 45 against 22.5 µV of supply ripple and 22.5 against 11.25 µV of return ripple. For each coupon bank, therefore, require measured or extracted agreement of both terminal voltage waveforms with the package under their respective loads across the oscillator harmonics, or bound the resulting shift in mean running current and carry that bound into `U_mux` for I and `U_total` for B. Obtain the bound by varying the coupon source impedance across the package value or by injecting the bounded ripple difference at the coupon terminals, and record it separately from the DC terminal-voltage bound. The bank spectrum above gives the harmonic current to expect at the nominal point. [Finding](https://github.com/2AMLogic/gf180-cryo-char/pull/259#issuecomment-7457962991)

**Bank spread (second open finding on PR #259).** Let `U_match` bound the difference in intrinsic running current between the package bank and a reference bank for an individual pair. At each claimed condition, measure n ≥ 20 independently fabricated pairs of nominally identical, directly fed reference banks and record each signed difference Δ. Declare n, the sampling frame (dies, positions, wafer and lot), the method and the coverage. Derive the bound separately for each coupon comparison from its own pairs.

- Check the signed differences with a Shapiro–Wilk test at α = 0.05 and a normal Q–Q plot. Use the normal model only if the test passes, the plot supports the fit including the tails, and the sampling frame supports treating the differences as draws from one normal population. Then set `U_match = |mean Δ| + k·s`, with s the sample standard deviation and k the **two-sided** normal tolerance factor for 99 % content at 95 % confidence at that n. This is the larger absolute endpoint of `mean Δ ± k·s`. At n = 20, Howe's approximation gives k ≈ 3.62 (large-sample limit 2.576). For a centered normal population with a 42 nA standard deviation, the large-sample one-sided factor would give 97.71 nA and cover only 98.00 % of absolute differences. The 99th percentile of the magnitude is 108.18 nA.
- If the signed differences do not support the normal model, use a distribution-free upper tolerance bound `U_match = max(abs(Δ))` from a new, fixed-size sample of at least 299 independent pairs drawn from the claimed population. The confidence that the sample maximum covers at least 99 % of the magnitude distribution is at least `1 − 0.99^n`, which exceeds 95 % at n = 299. With insufficient pairs for the applicable method, leave accuracy unverified.

For example, 50 differences of +150 nA and 50 of −150 nA give a mean of zero while every individual pair exceeds 100 nA. The distribution-free bound detects that spread once the sample-size requirement is met.

Apply the respective `U_match` to the intact reference in M − I and to the bare reference in M − B. With `U_other` bounding the remaining errors (DC terminal voltage, ripple, substrate bypass, background, drift, metering), `U_total = U_match + U_other` must satisfy `U_match ≤ 100 nA − abs(M − B) − U_other`. For 23.4 µA that leaves at most 0.43 % for matching even with zero observed difference and no other error. A bound above the remaining budget fails the end-to-end test. The paired single-ring Monte Carlo study does not establish a bank-pair bound. [Finding](https://github.com/2AMLogic/gf180-cryo-char/pull/259#issuecomment-7457962991)

Until both comparisons are measured, report M alone and mark 100 nA package accuracy **unverified**. No physical I or B coupon is scheduled for the December 16, 2026 GDS delivery.

## Qualification status

On ratification this decision narrows Decision 0002's V2A row. The 1.4 V result at the three recorded corners remains simulation evidence, and 1.4 V supply-current qualification is pending fixture or silicon measurements. The declared 2.6 V and 3.6 V allocation exceedances remain open. For market comparison, the Keysight B2201A figures describe DC leakage on an external switch path and can inform only the fixture contribution to the uncertainty. The on-chip difference requires the matched running-ring comparisons above. [Market review](https://github.com/2AMLogic/gf180-cryo-char/pull/422#issuecomment-7489920491)

| Item | Recorded result | Status |
|---|---|---|
| V2A narrowed: paired single-ring receiver current at VRO 1.4 V | 0.0070–0.0469 µA added at the recorded corners against the 100 nA allowance | **Unqualified pending fixture or silicon.** |
| 1.8 V study | Worst case 0.05353 / 0.05752 / 0.09797 µA (7T / 9T / 12T) including uncertainty | Simulation only; not claimed. Unqualified. |
| VRO 2.6 V and 3.6 V at FF, −40 °C | 0.115–0.194 µA and 0.195–0.317 µA added | **Unresolved exceeded allocations.** Unqualified; no comp bounds them. |
| Register-driven bank, nominal (this record) | 13.1968 MHz, 23.3992 µA current mode, 24.5190 µA frequency mode, 15.59 nA isolated minus grounded pass-drain control | Simulation-only endpoints. Unqualified. |
| Mode-change settling | 1.09 / 1.53 ns (TT, 25 °C), 1.71 / 2.49 ns (SS, 125 °C) at the bank terminal | Simulation only; excludes the register-to-block route. Unqualified pending fixture or silicon. |
| Package accuracy, M − I and M − B | — | Unverified; no coupon. |
| Full-die LVS and precheck on a stream carrying the oscillator bank | — | Open; see below. |

[Decision 0002](0002-oscillator-vro-window.md) · [1.8 V study](../design/ro-isolation/vro-window-1p8v.md#verdict-at-18-v) · [Market escalation on PR #259](https://github.com/2AMLogic/gf180-cryo-char/pull/259#issuecomment-7405027360)

## Full-die LVS and precheck coverage

Cited by GDS SHA-256; neither record covers a stream that contains the oscillator bank or its receiver, so neither verifies this interface.

| Check | Record | Result | GDS SHA-256 | Stream it covers |
|---|---|---|---|---|
| Full-die LVS, #91 (closed) | `layout/diecheck/records/20261205-073811-f5aba51-five-macro-repaired` | match | `b7d9956a6028427a4d05a774179bfd4df812e250bf9fabf51ecbcfc21eeae125` (DEF `06d5ea023e2332a811821b3289b63107fbebbe0284090d91609cf6bc45aa4928`) | Five-macro repaired stream. `pad802` has all seven controls tied low, as this decision keeps them; no `dut_ro_bank` and no receiver. |
| wafer.space precheck, #4 (open) | `layout/precheck/records/20261204-101055-8eace96-five-macro-integration` | pass | `b7d9956a6028427a4d05a774179bfd4df812e250bf9fabf51ecbcfc21eeae125` | The same five-macro stream. |

The 45-macro receiver carrier (receiver stage GDS `f8426f36…` and every stage built on it) carries the superseded pad-based route and has no full-die LVS or precheck record. The intended delivery stream for register-controlled mode selection is the shared Run 3 die integrating `cryo_char_block` with its `RO_READ` pin. The block contract and internal receiver routing remain pending after #416, and the shared-die wiring remains open in [gf180-ws-run3#8](https://github.com/2AMLogic/gf180-ws-run3/issues/8). Delivery of frequency-mode selection is unverified until there is a routed stream with that connection and matching LVS and precheck records. #4 requires both passing records for each new populated GDS.

## Scope

On ratification the die plan gains the register bit as the receiver-mode interface with `bidir[2]` unconnected, and the ring-oscillator readout row names the two modes and their acceptance. The standalone carrier's built receiver stage still records the pad-based route; its benches now drive `read` as a logic input. The block contract names the `RO_READ` input once PR #416 lands. The register itself (gf180-ws-run3#39, closed), its die wiring (gf180-ws-run3#8) and the switched Kelvin return (#269) are out of scope. [Die plan](die-plan.md) · [Readout procedure](selection-readout.md#address-and-switching)
