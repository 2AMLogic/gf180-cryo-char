# Design sources

The [ring-oscillator level shifter](ro-crossing/README.md) includes the transistor schematic, routed GF180D cell and extracted simulation netlist for the ring-to-divider crossing.

The [three oscillator layouts](rings/README.md) provide the 143-stage cores for the eight physical ring specimens, with full native DRC, transistor LVS and extracted receiver measurements.

The [oscillator readout switch](ro-isolation/README.md) compares physical read and current-measurement modes with the bare cores and records the VRO points that exceed the current allowance.

The [five array-transistor banks](array-banks/README.md) place the 304 buildable array transistors of the structure map as foundry FET PCells, each terminal on a labelled pad, with cell and bank DRC, per-device LVS and the per-code status table.
