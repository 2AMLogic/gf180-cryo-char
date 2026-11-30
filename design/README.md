# Design sources

The [ring-oscillator level shifter](ro-crossing/README.md) includes the transistor schematic, routed GF180D cell and extracted simulation netlist for the ring-to-divider crossing.

The [three oscillator layouts](rings/README.md) provide the 143-stage cores for the eight physical ring specimens, with full native DRC, transistor LVS and extracted receiver measurements.

The [oscillator bank](bank/README.md) places the eight ring specimens with their level shifters in the two placement groups of the structure map, names its terminals by selection code, and records transistor LVS, both DRC decks, the per-code table and its placement as a placeable macro.

The [oscillator readout switch](ro-isolation/README.md) compares physical read and current-measurement modes with the bare cores and records the VRO points that exceed the current allowance.

The [sixteen isolated transistors and their bank](isolated-fets/README.md) build the DNWELL-isolated NMOS and N-well PMOS structures 401–416 from the structure map, with both DRC decks, runset LVS and the extracted DNWELL, LVPWELL-body and guard nets.

The [precision-resistor bank](resistors/README.md) places the eight Kelvin poly resistors of codes 456–463, two replicas each, in one placeable macro with native DRC, map-row LVS and a deck-independent probe of the four-wire wiring.
