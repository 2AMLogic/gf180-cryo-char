# Design sources

The [ring-oscillator level shifter](ro-crossing/README.md) includes the transistor schematic, routed GF180D cell and extracted simulation netlist for the ring-to-divider crossing.

The [three oscillator layouts](rings/README.md) provide the 143-stage cores for the eight physical ring specimens, with full native DRC, transistor LVS and extracted receiver measurements.

The [oscillator bank](bank/README.md) places the eight ring specimens with their level shifters in the two placement groups of the structure map, names its terminals by selection code, and records transistor LVS, both DRC decks, the per-code table, its placement and a dummy-free landing window at every pin as a placeable macro.

The [oscillator readout switch](ro-isolation/README.md) compares physical read and current-measurement modes with the bare cores and records the VRO points that exceed the current allowance.

The [five array-transistor banks](array-banks/README.md) place the 304 buildable array transistors of the structure map as foundry FET PCells, each terminal on a labelled pad, with cell and bank DRC, per-device LVS and the per-code status table.

The [sixteen isolated transistors and their bank](isolated-fets/README.md) build the DNWELL-isolated NMOS and N-well PMOS structures 401–416 from the structure map, with both DRC decks, runset LVS and the extracted DNWELL, LVPWELL-body and guard nets.

The [precision-resistor bank](resistors/README.md) places the eight Kelvin poly resistors of codes 456–463, two replicas each, in one placeable macro with native DRC, map-row LVS, a deck-independent probe of the four-wire wiring and a dummy-free landing window at every pin.

The [MOS and overlap capacitor bank](moscap/README.md) generates the sixteen built codes of structure-map rows 417–444 from the GF180D FET PCells, matches every cell and the assembled bank against netlists written from the same rows on the PDK's own LVS runset, passes the native deck on the filled bank, and ships a socket descriptor named against the selection bus interface with its twelve p-substrate landings held at VSS.

The [area diodes](diodes/README.md) provide the four built specimens of map codes 445–451 and their placeable bank with socket and LEF abstract, drawn against the selection bus interface, with byte-replayable generation, native DRC, LVS against the map rows and the tie wiring of each diode class.

The [metal meanders and via chains](meanders/README.md) provide the Kelvin BEOL resistance cells of codes 465–481 and their north-edge bank with socket and LEF abstract, with native DRC on both decks, runset LVS, fault controls, the per-code built/cut/dropped table and a dummy-free landing window at every pin.

The [evidence index by NIST structure ID](evidence-index.md) maps every transistor code and every ring specimen to its recorded characterization evidence, names the transistor sweep archive in the artifact manifest, and states what each record does and does not hold.
