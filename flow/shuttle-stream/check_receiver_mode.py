"""Check the register-driven oscillator receiver from chip_top.spice and simulate it."""

import argparse
from pathlib import Path
import subprocess
import tempfile

SC = "gf180mcu_fd_sc_mcu7t5v0__"
IO = "gf180mcu_fd_io__bi_24t"
PAD = "pad802"
INVERTER = "ro_mode_inv"
TOP = "chip_top"
CONTROLS = ("A", "CS", "IE", "OE", "PD", "PU", "SL")
CODES = (482, 483, 484, 487, 994, 995, 996, 999)


def read_reference(reference):
    """Return (devices, top_ports): the chip_top instances and its own port list."""
    ports = {}
    devices = {}
    for line in reference.read_text().splitlines():
        fields = line.split()
        if fields[:1] == [".subckt"]:
            ports[fields[1]] = fields[2:]
        elif line.startswith("X"):
            name, *nodes, master = fields
            devices[name[1:]] = master, dict(zip(ports[master], nodes, strict=True))

    return devices, ports.get(TOP, [])


def check_bank_reference(pins):
    expected = {f"en_{code}": f"ring_enable[{i}]" for i, code in enumerate(CODES)}
    expected.update({f"ro_clk_{code}": f"ro_clk[{i}]" for i, code in enumerate(CODES)})
    expected.update(
        read="read",
        read_b="read_b",
        vprog="VDD",
        vro="ring_vro",
        vss="ring_vss",
        vsub="VSS",
    )
    if pins != expected:
        raise ValueError(
            "The placed-bank reference differs from the oscillator bench connections"
        )


def receiver_binding(reference):
    """Return (read, read_b) after checking that only the register drives the receiver."""
    devices, top_ports = reference
    check_bank_reference(devices["dut_ro_bank"][1])
    read, read_b = "read", "read_b"
    if read not in top_ports:
        raise ValueError(f"read must be a block input: it is not a {TOP} port")
    master, inverter = devices[INVERTER]
    if master != SC + "inv_1" or (inverter["I"], inverter["ZN"]) != (read, read_b):
        raise ValueError("Expected the 7-track inverter to make read_b from read")
    if (inverter["VDD"], inverter["VSS"]) != ("VDD", "VSS"):
        raise ValueError("The read_b inverter must connect to the controller supply")
    terminals = {}
    for name, (cell, pins) in devices.items():
        for pin, net in pins.items():
            if net in (read, read_b):
                terminals.setdefault(net, []).append((name, pin))
    for net, expected in ((read, {("dut_ro_bank", "read"), (INVERTER, "I")}),
                          (read_b, {("dut_ro_bank", "read_b"), (INVERTER, "ZN")})):
        if set(terminals.get(net, ())) != expected or len(terminals.get(net, ())) != 2:
            raise ValueError(f"{net} must be a block input from the select register")
    if any(cell.startswith("gf180mcu_fd_io__") for cell, _ in devices.values()):
        master, pad = devices[PAD]
        if master != IO or pad["PAD"] != "bidir_PAD[2]":
            raise ValueError("Expected the south bidirectional pad 2 at pad802")
        for pin in CONTROLS:
            cell, tie = devices[f"tie_{PAD}_{pin}"]
            net = pad[pin]
            on_net = [
                (name, port)
                for name, (_, pins) in devices.items()
                for port, signal in pins.items()
                if signal == net
            ]
            if (tie["VDD"], tie["VSS"]) != ("VDD", "VSS"):
                raise ValueError(f"pad802.{pin} tie must connect to the VDD and VSS rails")
            if cell != SC + "tiel" or tie["ZN"] != net or sorted(on_net) != sorted([(PAD, pin), (f"tie_{PAD}_{pin}", "ZN")]):
                raise ValueError(f"bidir[2] must stay unconnected: pad802.{pin} is not tied low")
    return read, read_b


def simulate(reference, pdk):
    receiver_binding(read_reference(reference))

    source = f"""`timescale 1ns/1ps
module test;
reg read = 0;
wire read_b;
// The foundry's functional logic models carry no supply pins.
{SC}inv_1 {INVERTER}(read, read_b);
task check(input expected);
  begin
    #10;
    if ({{read, read_b}} !== {{expected, ~expected}})
      $fatal(1, "Receiver mismatch with read=%b", read);
    $display("read=%b read_b=%b", read, read_b);
  end
endtask
initial begin
  check(0);
  read=1; check(1);
  read=0; check(0);
  $finish;
end
endmodule
"""
    libs = pdk / "libs.ref"
    sc = libs / "gf180mcu_fd_sc_mcu7t5v0/verilog"
    with tempfile.TemporaryDirectory() as temp:
        bench = Path(temp) / "test.v"
        bench.write_text(source)
        program = bench.with_suffix(".vvp")
        subprocess.run(
            [
                "iverilog",
                "-g2012",
                "-DFUNCTIONAL",
                "-s",
                "test",
                "-o",
                program,
                sc / "primitives.v",
                sc / "gf180mcu_fd_sc_mcu7t5v0.v",
                bench,
            ],
            check=True,
        )
        subprocess.run(["vvp", program], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("--pdk", type=Path, required=True)
    args = parser.parse_args()
    simulate(args.reference, args.pdk)
