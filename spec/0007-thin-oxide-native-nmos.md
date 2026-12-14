# 0007 — Thin-oxide native-Vt NMOS subset in `array_nnative` (codes 368–373 and 387–393)

Status: proposed

This record converts 13 of the 40 native-Vt NMOS array cells in `array_nnative` (selection codes 368–373 at `W = 0.9 µm` and 387–393 at `W = 5.3 µm`) from thick (`Dualgate`) gate oxide to thin (`3.3 V`) gate oxide by removing `Dualgate` (`55/0`) from their generated cells while keeping all other layers, dimensions, terminals, routing, selection codes and macro boundaries unchanged. Because it modifies 13 rows of `spec/structure-map.md`, it carries `Status: proposed` pending independent review and operator ratification.

## Decision (proposed)

1. **Converted codes (`13` total) and retained thick-oxide matrix (`27` total):**
   - Convert codes **368–373** (`W = 0.9 µm`, `L ∈ {1.8, 2.08, 2.38, 3.38, 5.38, 9.38} µm`) and **387–393** (`W = 5.3 µm`, `L ∈ {1.8, 2.08, 2.38, 2.88, 3.38, 5.38, 9.38} µm`) by instantiating the same `nfet_06v0_nvt` foundry PCell geometry and stripping `Dualgate` (`55/0`) from those 13 cell masters in `design/array-banks/generate.py`.
   - Retain `Dualgate` (`55/0`) on the remaining **27** codes (`361–367` at `W = 0.8 µm`, `374–380` at `W = 1.1 µm`, `381–386` at `W = 1.3 µm`, and `394–400` at `W = 7.3 µm`), preserving all four corners (`0.8 × 1.8`, `0.8 × 21.38`, `7.3 × 1.8`, `7.3 × 21.38 µm`) and intermediate widths of the thick-oxide `nfet_06v0_nvt` `W × L` matrix.
   - Keep `W`, `L`, finger count (`nf = 1`), bulk tie, Metal1 terminal rectangles, Metal2 pad coordinates, `klt.socket/1` pin centres and the `109.23 × 153.00 µm` `array_nnative` outline unchanged.

2. **Not a PDK device (`nfet_03v3_nvt_unofficial`):**
   - GF180MCU-D's foundry KLayout DRC deck (`nat.rb`, rule `NAT.4`) explicitly permits a `3.3 V` thin-oxide native-Vt NMOS (`NAT` `5/0` gate without `Dualgate` `55/0`) at channel length `L >= 1.80 µm`; all 13 converted devices satisfy `L ∈ [1.80, 9.38] µm`.
   - However, GF180MCU-D ships **no PDK primitive or SPICE model** for a thin-oxide native-Vt NMOS. In `spec/structure-map.md`, `design/array-banks/` and patched LVS verification, these 13 structures are labelled **`nfet_03v3_nvt_unofficial`** to make clear that the identifier is **not a PDK device** and has **no foundry SPICE model**. The two-width channel-length series (`W = 0.9 µm` and `W = 5.3 µm`, `L = 1.80–9.38 µm`) provides empirical I–V data alongside the neighbouring thick-oxide `nfet_06v0_nvt` and thin-oxide `nfet_03v3` arrays within the block's `0–3.3 V` in-rail measurement window.

3. **LVS verification:**
   - Unmodified foundry `gf180mcu.lvs` (`mos_derivations.lvs`) derives `ngate_nat` from `ngate_6v_n_dw.and(nat)` and excludes `nat` from `ngate_3p3v`, so a thin-oxide native gate extracts as no transistor device. Against unmodified `gf180mcu.lvs`, the reference netlist omits the 13 `nfet_03v3_nvt_unofficial` instances and verifies the 27 `nfet_06v0_nvt` instances and terminal net continuity (`array_nnative.lvs-runset.json`, plus the plain-6V negative control `array_nnative.lvs-runset-plain6v.json`).
   - To close the device-extraction gap without altering or weakening any unmodified check, `design/array-banks/verify.py` also runs a locally patched copy of `gf180mcu.lvs` that derives `ngate_nat_lv_unofficial = ngate_lv_n_dw.and(nat).not(nmos_exclude_)` as `nfet_03v3_nvt_unofficial` (documented as not a PDK device), matching **13** `nfet_03v3_nvt_unofficial` at their target `W` and `L` and **27** `nfet_06v0_nvt` across all **121** bank nets and pins (`array_nnative.lvs-runset-patched.json`), and failing against an all-`nfet_06v0_nvt` 40-device negative control (`array_nnative.lvs-runset-patched-all6v.json`).
