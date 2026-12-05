"""Simulate the receiver pad, its seven ties and inverter from chip_top.spice."""

import argparse
from pathlib import Path
import subprocess
import tempfile


def read_reference(reference):
    ports = {}
    devices = {}
    for line in reference.read_text().splitlines():
        fields = line.split()
        if fields[:1] == [".subckt"]:
            ports[fields[1]] = fields[2:]
        elif line.startswith("X"):
            name, *nodes, master = fields
            devices[name[1:]] = master, dict(zip(ports[master], nodes, strict=True))

    return devices


def simulate(reference, pdk):
    devices = read_reference(reference)
    pad_master, pad = devices["pad802"]
    bank = devices["dut_ro_bank"][1]
    enables = [bank[f"en_{code}"] for code in (482, 483, 484, 487, 994, 995, 996, 999)]
    if (
        enables != [f"ring_enable[{i}]" for i in range(8)]
        or pad["PAD"] != "bidir_PAD[2]"
        or len(set(enables) | {bank["read"], bank["read_b"]}) != 10
    ):
        raise ValueError("Unexpected oscillator enable, receiver or package assignment")

    def node(signal):
        return "pad" if signal == "bidir_PAD[2]" else signal

    statements = []
    for inst in [
        "pad802",
        "ro_mode_inv",
        *(f"tie_pad802_{p}" for p in ["IE", "PD", "OE", "PU", "A", "CS", "SL"]),
    ]:
        master, nets = devices[inst]
        # Foundry standard-cell logic models omit power pins in functional mode.
        pins = [
            f".{pin}({node(net)})"
            for pin, net in nets.items()
            if master == pad_master or pin not in ("VDD", "VSS")
        ]
        statements.append(f"{master} {inst}({', '.join(pins)});")
    source = (
        """`timescale 1ns/1ps
module test;
supply1 VDD;
supply0 VSS;
tri pad;
reg drive = 0;
reg value = 0;
assign pad = drive ? value : 1'bz;
"""
        + "\n".join(statements)
        + f"""
task check(input expected);
  begin
    #10;
    if ({{{bank["read"]}, {bank["read_b"]}}} !== {{expected, ~expected}})
      $fatal(1, "Receiver mismatch with drive=%b, value=%b", drive, value);
    $display("drive=%b value=%b read=%b read_b=%b", drive, value, {bank["read"]}, {bank["read_b"]});
  end
endtask
initial begin
  check(0);
  drive=1; value=1; check(1);
  drive=0; check(0);
  drive=1; value=0; check(0);
  $finish;
end
endmodule
"""
    )
    libs = pdk / "libs.ref"
    sc = libs / "gf180mcu_fd_sc_mcu7t5v0/verilog"
    io = libs / "gf180mcu_fd_io/verilog/gf180mcu_fd_io.v"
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
                io,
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
