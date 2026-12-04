# Package selection of oscillator measurement mode

The fixture leaves south `bidir[2]` released for current measurement and drives it high for frequency readout. The on-chip input receiver, weak pull-down, complementary inverter and seven ties come from the populated carrier's reference. The bench includes their nine-net routed SPEF, all 2,400 extracted devices in the oscillator bank, both extracted selector masters, the selected controller clock tree and its twelve divider clock loads. The first register uses inverter feedback to expose missed or extra captures. Each inactive translated clock has its own extracted root-wire capacitance.

The earlier 1.8 V bench now also reads the seven inactive root loads in the controller SPEF's declared femtofarads. Replaying all four states with the original reference gives 23.34837 µA released minus stopped, and 30.0224 nA released minus paired bare. [Earlier bench replay](../device-carrier/bank-receiver-measurements.json)

The nominal fixture uses 3.3 V logic, 1.4 V between the force pins, 1 TΩ sense inputs and 50 fF of assumed capacitance on each local supply terminal. Logic reaches full voltage at 0.2 µs. The ideal selector controls establish the address at 1.0–1.05 µs and the force bias ramps at 2.0–2.2 µs. In frequency mode, a 10 Ω fixture driver raises the package pin at 5 µs. The fixture releases divider reset by 6 µs and enables the selected ring at 6.5 µs. Results use rising crossings of the internal NAND output referred to the instantaneous DUT bias, and trapezoidal averages over complete cycles after 7.5 µs.

| Address | Package mode | DUT bias (V) | Ring (MHz) | High force (µA) | Return (µA) | Divider captures per complete clock period |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 482 | Released | 1.25251 | 5.2844 | 5.3712 | 5.3714 | 0 clock edges |
| 482 | High | 1.23884 | 5.1580 | 5.3144 | 7.1721 | 1 in each of 7 |
| 994 | Released | 1.25251 | 5.2843 | 5.3712 | 5.3714 | 0 clock edges |
| 994 | High | 1.23700 | 5.1762 | 5.2973 | 7.4415 | 1 in each of 7 |

Releasing the pad keeps the translated clock below 45 mV at both addresses while the oscillator continues to run. Driving the pad high produces full-swing clocks and divider captures. In readout mode the logic-domain supply contributes to the return, so the two fixture currents differ. [Complete-cycle results](active.json)

Positive high-force and VPROG currents enter the bank. Positive return current leaves it through the fixture.

These measurements exercise address 482 and its replica 994 at the typical room-temperature model corner. The model includes selector loading and the pad-control route. It assumes ideal address controls, omits package parasitics, and uses extracted connectivity with compact transistor models for the oscillator bank. Wire resistance and capacitance throughout that bank, a board-level bias servo and operation at cryogenic temperatures require further verification. The frequency output, address and enable routes to the package are still under construction on the full die.

Run from the repository root with the mixed-oxide extractor and GF180D environment used for the [isolated bank](../isolated-ring/README.md).

```sh
export PYTHONPATH="$PWD:$PWD/flow/shuttle-stream"
python -m layout.netlist pins "$input/isolated.gds" --out "$out/pins.json"
python -m layout.netlist emit "$input/isolated.def" --pins "$out/pins.json" --out "$out/reference.spice"
python flow/shuttle-stream/measure_package_oscillator.py "$input/isolated.gds" "$out/reference.spice" \
    "$PDK_ROOT/gf180mcuD" --ngspice ngspice --workers 2 > "$out/active.json"
```
