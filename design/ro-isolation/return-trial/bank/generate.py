"""Generate the isolated-return oscillator bank from the committed masters.

Runs the recovered build flow of `ro_bank.gds.gz` in order: the four guarded
islands, placement and router inputs, the detailed route, the route drawn on
the mask, one density fill, three antenna repairs and the cut around the 22
router pin windows. Every step is a script in `build/`; this file only orders
them, names their files and records what they wrote.

    python generate.py --pdk "$PDK_ROOT/gf180mcuD" --out /tmp/ro-bank --check

`--check` compares every output with `build-record.json` and the final mask with
`evidence.json`. On the recording platform and zlib the compressed stream must equal
the committed `ro_bank.gds.gz`; elsewhere the filled outputs are held to the committed
layout instead of to digests (`--strict` refuses that), and the stream to its mask.
`--route fresh` runs OpenROAD in the recorded image (Docker) instead of reading
the recorded `build/routed.def`, and is held to the same record. `--route` also
takes the path of another routed DEF.
`--record` rewrites `build-record.json` from a build on the recorded route.
"""

import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys
from urllib.request import urlopen
import zlib

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
BUILD = HERE / "build"
RECORD = HERE / "build-record.json"
MASK = HERE / "ro_bank.gds.gz"
FILL_SOURCE = "https://raw.githubusercontent.com/2AMLogic/gf180-efuse-otp/5ff12fe481ca9c52c653896f298aea3241184c51/layout/fill_partitions.py"
FILL_SHA256 = "945cf0d3ebac6e2342eb029c3e293320e28dea642fa928d18b65f8c1916c8c17"
ROUTER_IMAGE = "openroad/orfs@sha256:80baaa1948a240f8d394f03d80ff1762e86dd3810205dac2b9ce41896df94774"
OPENROAD = "/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad"
KLAYOUT = "0.30.14"
# Committed masters and records the flow reads, relative to the repository.
SOURCES = (
    "design/ro-isolation/ro_7t_read.gds",
    "design/ro-isolation/ro_9t_read.gds",
    "design/ro-isolation/ro_12t_read.gds",
    "design/ro-crossing/efuse_ls.gds",
    "design/bank/ro_bank.gds",
    "design/bank/ro_bank.socket.json",
)
# PDK files the flow reads, relative to the gf180mcuD directory.
PDK_FILES = {
    "tech_lef": "libs.ref/gf180mcu_fd_sc_mcu7t5v0/techlef/gf180mcu_fd_sc_mcu7t5v0__nom.tlef",
    "klayout_tech": "libs.tech/klayout/tech/gf180mcu.lyt",
}
# Repository modules the step scripts import. Their digests at the recorded
# build are provenance only: the replay, not the record, holds later revisions
# of these modules to the mask.
LIBRARY = (
    "flow/shuttle-stream/assemble.py",
    "flow/shuttle-stream/specimen_banks.py",
    "flow/shuttle-stream/selection_power.py",
    "layout/carrier.py",
    "layout/lef.py",
    "layout/selection/landing.py",
    "layout/selection/route.py",
)
# The routed DEF is the recorded router output by default, so the flow runs
# without Docker. `--route fresh` reruns the router and must reproduce it.
ROUTED = "route/routed.def"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def compress(mask):
    """The gzip member `gzip.compress(mask, 9, mtime=0)` wrote with Python 3.9.

    Later Python releases write a different header for the same call, so the
    ten header bytes are spelled out here. The deflate stream is zlib's."""
    deflate = zlib.compressobj(9, zlib.DEFLATED, -zlib.MAX_WBITS, zlib.DEF_MEM_LEVEL, 0)
    body = deflate.compress(mask) + deflate.flush()
    tail = struct.pack("<LL", zlib.crc32(mask) & 0xFFFFFFFF, len(mask) & 0xFFFFFFFF)
    return b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x02\xff" + body + tail


def scripts():
    return {p.name: sha(p) for p in sorted(BUILD.iterdir()) if p.suffix in (".py", ".tcl")}


def inputs(pdk=None):
    found = {name: sha(ROOT / name) for name in SOURCES}
    if pdk is not None:
        found.update({key: sha(pdk / rel) for key, rel in PDK_FILES.items()})
    return found


def library():
    return {name: sha(ROOT / name) for name in LIBRARY}


class Flow:
    def __init__(self, out, pdk, fill, route, image):
        self.out, self.pdk, self.fill, self.route, self.image = out, pdk, fill, route, image
        self.outputs = {}
        self.env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
                        PYTHONPATH=os.pathsep.join([str(ROOT), str(ROOT / "flow/shuttle-stream")]))

    def step(self, script, *args, log=None):
        command = [sys.executable, str(BUILD / script), *map(str, args)]
        done = subprocess.run(command, env=self.env, cwd=self.out, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if log:
            (self.out / log).write_text(done.stdout)
        if done.returncode:
            raise RuntimeError(f"{script} failed:\n{done.stdout}")

    def fill_bank(self, source, dest, top, report):
        command = [sys.executable, str(self.fill), "--input", str(source), "--output", str(dest),
                   "--top", top, "--report", str(report)]
        subprocess.run(command, env=self.env, cwd=self.out, check=True, stdout=subprocess.DEVNULL)

    def note(self, *names):
        for name in names:
            self.outputs[name] = sha(self.out / name)

    def islands(self):
        folder = self.out / "islands"
        folder.mkdir(parents=True, exist_ok=True)
        sources = {"7t": "design/ro-isolation/ro_7t_read.gds", "9t": "design/ro-isolation/ro_9t_read.gds"}
        for kind, source in sources.items():
            unfilled, filled = folder / f"{kind}-unfilled.gds", folder / f"{kind}-filled.gds"
            self.step("island_ring.py", kind, ROOT / source, unfilled, log=f"islands/{kind}-geometry.txt")
            self.fill_bank(unfilled, filled, f"ro_{kind}_read", folder / f"{kind}-fill.json")
            self.step("strip_marker.py", filled, folder / f"ro_{kind}_island.gds")
            self.note(f"islands/{kind}-unfilled.gds", f"islands/{kind}-filled.gds",
                      f"islands/ro_{kind}_island.gds")
        self.step("island_12t.py", self.fill, folder / "ro_12t_island.gds")
        self.note("islands/ro_12t_island.gds")
        unfilled, filled = folder / "shifter-unfilled.gds", folder / "shifter-filled.gds"
        self.step("island_shifter.py", ROOT / "design/ro-crossing/efuse_ls.gds", unfilled,
                  log="islands/shifter-geometry.txt")
        self.fill_bank(unfilled, filled, "efuse_ls", folder / "shifter-fill.json")
        self.step("strip_marker.py", filled, folder / "efuse_ls_islands.gds")
        self.note("islands/shifter-unfilled.gds", "islands/shifter-filled.gds",
                  "islands/efuse_ls_islands.gds")

    def place(self):
        folder = self.out / "route"
        folder.mkdir(parents=True, exist_ok=True)
        self.step("socket_windows.py", ROOT / "design/bank/ro_bank.gds", folder / "socket.json")
        self.step("place.py", self.out / "islands", self.pdk / PDK_FILES["tech_lef"],
                  folder / "socket.json", folder, log="route/place.log")
        self.note("route/socket.json", "route/placed.gds", "route/bank.def", "route/pins.json",
                  "route/windows.json",
                  *(f"route/lef/isolated_{k}.lef" for k in ("7t", "9t", "12t", "shifter")))

    def routed(self):
        folder = self.out / "route"
        if self.route != "fresh":
            source = BUILD / "routed.def" if self.route == "recorded" else Path(self.route)
            shutil.copyfile(source, folder / "routed.def")
        else:
            shutil.copyfile(BUILD / "route.tcl", folder / "route.tcl")
            (folder / "routed.def").unlink(missing_ok=True)
            command = ["docker", "run", "--rm", "-v", f"{folder}:/work", self.image,
                       OPENROAD, "-no_init", "-exit", "/work/route.tcl"]
            with (folder / "route.log").open("w") as log:
                subprocess.run(command, check=True, stdout=log, stderr=subprocess.STDOUT)
        self.note(ROUTED)

    def finish(self):
        out, route = self.out, self.out / "route"
        self.step("stream_bank.py", route, route / "routed.def", self.pdk / PDK_FILES["klayout_tech"])
        self.fill_bank(route / "wired.gds", out / "filled.gds", "ro_bank", out / "fill.json")
        self.step("antenna_jumper.py", out / "filled.gds", out / "first.gds", log="first.log")
        self.step("antenna_bridges.py", out / "first.gds", out / "third.gds", log="third.log")
        self.step("antenna_lower.py", out / "third.gds", out / "fourth.gds", log="fourth.log")
        self.step("trim_landings.py", out / "fourth.gds", route / "windows.json",
                  out / "ro_bank.gds", out / "landing.json", log="landing.log")
        (out / "ro_bank.gds.gz").write_bytes(compress((out / "ro_bank.gds").read_bytes()))
        self.note("route/wired.gds", "filled.gds", "fill.json", "first.gds", "third.gds", "fourth.gds",
                  "ro_bank.gds", "landing.json", "ro_bank.gds.gz")

    def run(self):
        self.islands()
        self.place()
        self.routed()
        self.finish()
        return self.outputs


def fill_script(out, given):
    """Stage the pinned density-fill script, from a local copy or its source."""
    if given:
        code = given.read_bytes()
    else:
        with urlopen(FILL_SOURCE, timeout=30) as response:
            code = response.read()
    if hashlib.sha256(code).hexdigest() != FILL_SHA256:
        raise ValueError("The GF180 density-fill script differs from the pinned revision")
    path = out / "fill_partitions.py"
    path.write_bytes(code)
    return path


def differences(expected, actual, what):
    """One line per entry of `actual` that the record does not have with that digest."""
    lines = []
    for name in sorted(set(expected) | set(actual)):
        if expected.get(name) != actual.get(name):
            lines.append(f"{what} {name}: recorded {str(expected.get(name))[:16]}, "
                         f"found {str(actual.get(name))[:16]}")
    return lines


def check_committed(record=None):
    """The record, the committed mask and the committed flow must agree. Needs no tools."""
    record = json.loads(RECORD.read_text()) if record is None else record
    evidence = json.loads((HERE / "evidence.json").read_text())
    blob = MASK.read_bytes()
    mask = hashlib.sha256(zlib.decompress(blob, 31)).hexdigest()
    problems = differences(record["scripts"], scripts(), "build script")
    problems += differences({k: v for k, v in record["inputs"].items() if k not in PDK_FILES},
                            inputs(), "input")
    problems += differences({"routed.def": record["route"]["routed_def_sha256"]},
                            {"routed.def": sha(BUILD / "routed.def")}, "recorded route")
    for label, found, recorded in (
        ("evidence.json gds_sha256", evidence["gds_sha256"], record["outputs"]["ro_bank.gds"]),
        ("committed ro_bank.gds.gz, decompressed", mask, record["outputs"]["ro_bank.gds"]),
        ("committed ro_bank.gds.gz", hashlib.sha256(blob).hexdigest(), record["outputs"]["ro_bank.gds.gz"]),
        ("recorded build/routed.def", record["outputs"][ROUTED], record["route"]["routed_def_sha256"]),
    ):
        if found != recorded:
            problems.append(f"{label}: recorded {recorded[:16]}, found {found[:16]}")
    windows = evidence["router_pin_clearance"]["windows_nm"]
    if hashlib.sha256((json.dumps(windows, indent=2) + "\n").encode()).hexdigest() != record[
            "outputs"]["route/windows.json"]:
        problems.append("evidence.json router windows differ from the generated route/windows.json")
    return problems


def host():
    """The platform name `build-record.json` records under `tools.platform`."""
    return f"{sys.platform}-{platform.machine().lower()}"


# The pinned fill script walks KLayout's `Region.inside()` output unsorted, so
# the order of the dummy shapes in a filled stream follows the host's C++
# library. Every output below holds filled shapes and so has digests that are
# exact only on the recording platform; the layout is the same everywhere.
FILL_ORDER = frozenset({
    "islands/7t-filled.gds", "islands/ro_7t_island.gds", "islands/9t-filled.gds",
    "islands/ro_9t_island.gds", "filled.gds", "first.gds", "third.gds", "fourth.gds",
    "ro_bank.gds", "ro_bank.gds.gz",
})


def exact_order(record, strict=None):
    """True when the filled outputs must match the record byte for byte."""
    return record["tools"].get("platform") == host() if strict is None else strict


def exact_stream(record):
    """True when this zlib deflates the mask to the recorded bytes."""
    return zlib.ZLIB_RUNTIME_VERSION == record["tools"]["zlib"]


def unchecked(record, strict=None):
    """Outputs whose digests this host cannot be held to."""
    names = set() if exact_order(record, strict) else set(FILL_ORDER)
    if not exact_stream(record):
        names.add("ro_bank.gds.gz")
    return names


def same_layout(built, committed):
    """True when two streams hold identical cells, instances and shapes."""
    import klayout.db as db

    first, second = db.Layout(), db.Layout()
    first.read(str(built))
    second.read(str(committed))
    return db.LayoutDiff().compare(first, second, 0)


def check_built(record, flow, strict=None):
    """Compare a finished build with the record and the committed mask.

    On the recording platform every digest is exact. Elsewhere the outputs
    that hold filled shapes are not compared by digest; the generated mask must
    instead hold the layout of the committed one. A zlib other than the
    recorded one leaves the compressed stream unchecked, but it must still
    decompress to the generated mask."""
    skip = unchecked(record, strict)
    problems = differences({k: v for k, v in record["outputs"].items() if k not in skip},
                           {k: v for k, v in flow.outputs.items() if k not in skip}, "output")
    problems += differences(record["inputs"], inputs(flow.pdk), "input")
    built = (flow.out / "ro_bank.gds").read_bytes()
    if gzip.decompress((flow.out / "ro_bank.gds.gz").read_bytes()) != built:
        problems.append("ro_bank.gds.gz: does not decompress to the generated ro_bank.gds")
    if not exact_order(record, strict) and not same_layout(flow.out / "ro_bank.gds", MASK):
        problems.append("ro_bank.gds layout: differs from the committed ro_bank.gds.gz")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pdk", type=Path, required=True, help="the gf180mcuD directory")
    parser.add_argument("--out", type=Path, required=True, help="directory for every output")
    parser.add_argument("--fill-script", type=Path, help="local copy of the pinned fill_partitions.py")
    parser.add_argument("--route", default="recorded",
                        help="`recorded` (build/routed.def), `fresh` (run OpenROAD) or a routed DEF")
    parser.add_argument("--image", default=ROUTER_IMAGE, help="OpenROAD image for --route fresh")
    parser.add_argument("--check", action="store_true", help="fail unless the build matches the record")
    parser.add_argument("--strict", action="store_true",
                        help="with --check, require byte-identical filled outputs on any host")
    parser.add_argument("--record", action="store_true", help="rewrite build-record.json")
    args = parser.parse_args()
    import klayout.db as db

    if db.__version__ != KLAYOUT:
        raise SystemExit(f"Use the KLayout {KLAYOUT} Python module, not {db.__version__}")
    if args.record and args.route != "recorded":
        raise SystemExit("Record only a build from the recorded route")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    flow = Flow(out, args.pdk.resolve(), fill_script(out, args.fill_script), args.route, args.image)
    flow.run()
    (out / "digests.json").write_text(json.dumps(flow.outputs, indent=2) + "\n")
    if args.record:
        previous = json.loads(RECORD.read_text()) if RECORD.exists() else {}
        record = {
            "mask": "design/ro-isolation/return-trial/bank/ro_bank.gds.gz",
            "tools": {"python": ".".join(map(str, sys.version_info[:3])), "klayout": db.__version__,
                      "zlib": zlib.ZLIB_RUNTIME_VERSION, "platform": host(), "fill_script": FILL_SOURCE,
                      "fill_script_sha256": FILL_SHA256, "pdk": "gf180mcuD"},
            "inputs": inputs(flow.pdk),
            "library_at_record": library(),
            "scripts": scripts(),
            "route": dict(previous.get("route", {}), routed_def="build/routed.def",
                          routed_def_sha256=sha(BUILD / "routed.def"), image=ROUTER_IMAGE),
            "outputs": flow.outputs,
        }
        RECORD.write_text(json.dumps(record, indent=2) + "\n")
    print(f"ro_bank.gds {flow.outputs['ro_bank.gds']}")
    if args.check:
        record = json.loads(RECORD.read_text())
        problems = check_committed(record) + check_built(record, flow, True if args.strict else None)
        if problems:
            raise SystemExit("\n".join(["The bank build differs from its record:", *problems]))
        if unchecked(record, True if args.strict else None):
            print(f"{host()} is not the recording platform {record['tools'].get('platform')} "
                  f"or zlib {zlib.ZLIB_RUNTIME_VERSION} is not {record['tools']['zlib']}: "
                  "filled-output and compressed-stream digests were not compared; the layout was")
        print(f"matches build-record.json and the committed ro_bank.gds.gz ({args.route} route)")


if __name__ == "__main__":
    main()
