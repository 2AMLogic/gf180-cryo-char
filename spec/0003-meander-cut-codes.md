# 0003 — MetalTop meander and via-chain codes cut from the build

Status: proposed

The rows below take effect on merge after independent EE and market review and operator approval of the same revision. A push starts those reviews over. This record publishes the cut of codes 468, 474 and 481 by ID, as decision 0001 T2 requires; it changes no bound of 0001, and all 493 primary entries stay accounted for. The three codes are cut, not dropped: their GF180 cells exist, and their streams, DRC and LVS evidence stay in `design/meanders`.

## Decision

PR #107 built `resmet_m5` and `vdaisy_v4` and withheld them from the meander bank on LVS evidence. On the pinned runset (`gf180mcu.lvs` through `klt lvs`, `metal_level=5LM`, `metal_top=11K`) every top-metal resistor (`tm11k`) terminal stays on an isolated net: the deck derives `top_metal_con` from `metal5_con` and connects it only to `via4`, while the via4-to-Metal4 connection is registered on `metal5_con` ([klayout-tools #8371](https://github.com/2AMLogic/klayout-tools/issues/8371)). The curated deck connects `tm11k` but cannot read the `rm4` cards that `vdaisy_v4` and the placed codes 467, 473 and 480 need ([klayout-tools #8354](https://github.com/2AMLogic/klayout-tools/issues/8354)). No single pinned deck therefore compares a bank that mixes `rm4` with `tm11k`. That cuts `vdaisy_v4` (481) outright and `resmet_m5` (468, 474) through the bank-level requirement, although `resmet_m5` alone matches on the curated deck. [Evidence record](../design/meanders/README.md)

Until this record the [structure map](structure-map.md) and the bus-interface contract still described the three codes as buildable and promised 48 pins for rows 464–481, where the bank exposes 36. On ratification the map rows say cut and `layout/selection/bus-interface.json` lists the three codes as `cut`: each address stays reserved with no pin, and rows 464–481 promise the 36 pins the bank exposes. No other code's status or pins change. [`CUT` in the contract generator](../layout/selection/bus_interface.py)

| Row | Bound on ratification | Verification before delivery |
|---|---|---|
| M1. Code 468, Restmet5 | Cut. The `MetalTop` meander `resmet_m5` is not placed; address 468 stays reserved with no bus pin. Reinstatement condition: a single pinned LVS deck that compares `rm4` with `tm11k` in one bank. Until then the cell, its DRC evidence and its LVS results on both decks are kept. | `python3 -m layout.selection.bus_interface --check` passes with 468 `cut` and no pins; `verification/test_meanders.py` finds the bank's 36 pins equal to the contract's built pins of rows 464–481; the top-level netlist names no pin of 468. |
| M2. Code 474, Restmet11 | Cut. The same cell and reinstatement condition as M1; address 474 stays reserved with no bus pin. | The same checks as M1, for 474. |
| M3. Code 481, VDAISY5 | Cut. The Metal4–MetalTop via chain `vdaisy_v4` is not placed; address 481 stays reserved with no bus pin. Reinstatement condition: a single pinned LVS deck that compares `rm4` with `tm11k` in one bank. Until then the cell, its DRC evidence and its LVS results on both decks are kept. | The same checks as M1, for 481. |

[Structure map](structure-map.md) · [Metal meanders and via chains](../design/meanders/README.md) · [Bus interface contract](../layout/selection/README.md)
