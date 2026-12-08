"""The ``chip_top`` reference netlist generator (issue #91)."""

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from layout import carrier, netlist, records, toolchain_pin

REPO = Path(__file__).resolve().parents[1]
FIXTURE = REPO / "verification" / "fixtures" / "diecheck"
KLT_PIN = (REPO / "signoff" / "klt-pin.txt").read_text().strip().split("==")[1]

DEF = """VERSION 5.8 ;
UNITS DISTANCE MICRONS 2000 ;
COMPONENTS 5 ;
    - ctrl cryo_char_ctrl + FIXED ( 6400000 7600000 ) N ;
    - pad7 gf180mcu_fd_io__bi_24t + FIXED ( 4937000 52000 ) N ;
    - spec_1 mim_1_kelvin + FIXED ( 1000 2000 ) N ;
    - tie_pad7_A gf180mcu_fd_sc_mcu7t5v0__tiel + FIXED ( 5038880 1105440 ) N ;
    - dvdd0 gf180mcu_fd_io__dvdd + FIXED ( 5407320 -68000 ) N ;
END COMPONENTS
SPECIALNETS 2 ;
    - VDD ( * VDD ) + USE POWER
      + ROUTED Metal4 0 + SHAPE STRIPE ( 1 2 ) via ;
    - VSS ( * VSS ) + USE GROUND
      + ROUTED Metal4 0 + SHAPE STRIPE ( 3 4 ) via ;
END SPECIALNETS
NETS 3 ;
    - addr[0] ( pad7 Y ) ( ctrl addr[0] ) + USE SIGNAL
      + ROUTED Metal2 ( 5 6 ) ( * 7 ) ;
    - ready ( ctrl ready ) ( pad7 A ) + USE SIGNAL ;
    - static_pad7_A ( tie_pad7_A ZN ) ( pad7 CS ) + USE SIGNAL ;
END NETS
END DESIGN
"""

PINS = {
    "cryo_char_ctrl": ["addr[0]", "ready", "vdd", "vss"],
    "gf180mcu_fd_io__bi_24t": ["A", "CS", "DVDD", "DVSS", "PAD", "VDD", "VSS", "Y"],
    "mim_1": ["bot", "top"],
    "gf180mcu_fd_sc_mcu7t5v0__tiel": ["VDD", "VSS", "ZN"],
    "gf180mcu_fd_io__dvdd": ["DVDD", "DVSS", "VSS"],
}
TERM = [
    {"name": "bidir_PAD[8]", "master": "gf180mcu_fd_io__bi_24t", "rot": "r0", "origin": [2468500, 26000], "pin": "PAD"},
    {"name": "VDD", "master": "gf180mcu_fd_io__dvdd", "rot": "r0", "origin": [2703660, -34000], "pin": "DVDD"},
]
# Every labelled instance on top, as ``pins`` records them: master, transform
# code and GDS origin in nanometres.
IO = [
    {"master": "cryo_char_ctrl", "rot": "r0", "origin": [3200000, 3800000]},
    {"master": "gf180mcu_fd_io__bi_24t", "rot": "r0", "origin": [2468500, 26000]},
    {"master": "mim_1", "rot": "r0", "origin": [500, 1000]},
    {"master": "gf180mcu_fd_sc_mcu7t5v0__tiel", "rot": "r0", "origin": [2519440, 552720]},
    {"master": "gf180mcu_fd_io__dvdd", "rot": "r0", "origin": [2703660, -34000]},
]
# Two dvdd pads of the five-macro die's right edge, as the stream placed them
# (``r90``) and as its routed DEF names them: the DEF position is the lower
# left of the LEF box (75 x 350 um) rotated, not the cell's GDS origin.
ROTATED = """
VERSION 5.8 ;
UNITS DISTANCE MICRONS 2000 ;
COMPONENTS 2 ;
    - pad1131 gf180mcu_fd_io__dvdd + FIXED ( 7112000 1038000 ) W ;
    - pad898 gf180mcu_fd_io__dvdd + FIXED ( 7112000 4414000 ) W ;
END COMPONENTS
SPECIALNETS 1 ;
    - VDD ( * VDD ) + USE POWER ;
END SPECIALNETS
NETS 1 ;
    - vdd_core ( pad1131 DVDD ) ( pad898 DVDD ) + USE SIGNAL ;
END NETS
END DESIGN
"""
ROTATED_IO = [
    {"master": "gf180mcu_fd_io__dvdd", "rot": "r90", "origin": [3906000, 519000]},
    {"master": "gf180mcu_fd_io__dvdd", "rot": "r90", "origin": [3906000, 2207000]},
]


def pins_doc(cells=PINS, terminals=TERM):
    return {
        "schema": netlist.SCHEMA_PINS,
        "gds_sha256": "0" * 64,
        "top": "chip_top",
        "label_layers": [list(ld) for ld in netlist.LABEL_LAYERS],
        "abstract_cells": sorted(cells),
        "unlabelled": ["sealring"],
        "cells": cells,
        "terminals": terminals,
        "instances": IO,
    }


class ReadDefTests(unittest.TestCase):
    def test_nets_wildcards_and_positions(self):
        defn = netlist.read_def(DEF)
        self.assertEqual(defn["components"]["spec_1"], "mim_1_kelvin")
        self.assertEqual(defn["positions"]["pad7"], (4937000, 52000))
        self.assertEqual(defn["nets"]["addr[0]"], [("pad7", "Y"), ("ctrl", "addr[0]")])
        self.assertEqual(defn["wildcards"], {"VDD": ["VDD"], "VSS": ["VSS"]})
        self.assertEqual(len(defn["nets"]), 3)

    def test_a_missing_section_or_an_unplaced_instance_is_refused(self):
        with self.assertRaises(netlist.NetlistError):
            netlist.read_def(DEF.replace("NETS 3", "NETS 3").split("NETS")[0])
        with self.assertRaisesRegex(netlist.NetlistError, "ghost"):
            netlist.read_def(DEF.replace("( pad7 CS )", "( ghost CS )"))
        with self.assertRaises(netlist.NetlistError):
            netlist.read_def(DEF.replace("COMPONENTS 5 ;", "COMPONENTS 0 ;").split("SPECIALNETS")[0] + "END DESIGN")
        with self.assertRaisesRegex(netlist.NetlistError, "declares 5 components, read 4"):
            netlist.read_def(DEF.replace("( 5407320 -68000 ) N ;", "( 5407320 -68000 ) ;"))


class DiecheckSummaryTests(unittest.TestCase):
    def test_pinned_name_takes_no_argument_and_check_status_survives_missing_json(self):
        from layout.jobs import summary
        self.assertIsInstance(summary.pinned_name(), str)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(summary._check_status(Path(tmp) / "lvs.check.json"))
            bad = Path(tmp) / "bad.json"
            bad.write_text("not json")
            self.assertIsNone(summary._check_status(bad))
            good = Path(tmp) / "good.json"
            good.write_text('{"status": "ok"}')
            self.assertEqual(summary._check_status(good), "ok")


class EmitTests(unittest.TestCase):
    def test_kelvin_accesses_name_the_two_physical_capacitor_plates(self):
        defn = netlist.read_def(DEF)
        defn["nets"]["plate1"] = [("spec_1", "F1"), ("spec_1", "S1")]
        defn["nets"]["plate2"] = [("spec_1", "F2"), ("spec_1", "S2")]
        spice = netlist.emit(defn, PINS, netlist.place_terminals(defn, TERM, IO))
        self.assertIn("Xspec_1 plate2 plate1 mim_1", spice.splitlines())
        defn["nets"]["plate1"].pop()
        defn["nets"]["other"] = [("spec_1", "S1")]
        with self.assertRaisesRegex(netlist.NetlistError, r"spec_1\.top.*plate1.*other"):
            netlist.connections(defn, PINS)

    def emit(self, **kw):
        defn = netlist.read_def(DEF)
        return netlist.emit(defn, PINS, netlist.place_terminals(defn, TERM, IO), **kw)

    def test_a_synthetic_floating_net_never_takes_a_real_net_name(self):
        defn = netlist.read_def(DEF)
        defn["nets"]["n1"] = []
        text = netlist.emit(defn, PINS, netlist.place_terminals(defn, TERM, IO))
        floating = [t for l in text.splitlines() if l.startswith("X") for t in l.split() if t.startswith("n") and t[1:].isdigit()]
        self.assertTrue(floating, "the fixture has no floating pin to name")
        self.assertNotIn("n1", floating)

    def test_the_netlist_is_deterministic_and_sorted(self):
        text = self.emit()
        self.assertEqual(text, self.emit())
        lines = text.splitlines()
        self.assertEqual(lines[0], "* chip_top reference netlist: generated by layout/netlist.py; do not edit.")
        self.assertIn(".subckt chip_top VDD bidir_PAD[8]", lines)
        self.assertEqual(
            [l.split()[0] for l in lines if l.startswith("X")],
            ["Xctrl", "Xdvdd0", "Xpad7", "Xspec_1", "Xtie_pad7_A"],
        )
        self.assertEqual(lines[-1], ".ends")
        self.assertEqual(
            lines[lines.index(".subckt gf180mcu_fd_io__dvdd DVDD DVSS VSS") + 1], ".ends"
        )

    def test_a_joined_group_across_two_boundary_nets_is_still_refused(self):
        defn = netlist.read_def(DEF)
        joined = {"cryo_char_ctrl": [["addr[0]", "ready"]]}
        with self.assertRaisesRegex(netlist.NetlistError, r"boundary/terminal nets addr\[0\] and ready"):
            netlist.emit(defn, PINS, [], ports=["addr[0]", "ready"], joined=joined)

    def test_a_joined_group_merges_an_internal_net_into_the_boundary_net(self):
        defn = netlist.read_def(DEF)
        joined = {"cryo_char_ctrl": [["addr[0]", "ready"]]}
        text = netlist.emit(defn, PINS, [], ports=["addr[0]"], joined=joined)
        self.assertEqual(text, netlist.emit(defn, PINS, [], ports=["addr[0]"], joined=joined))
        ctrl = next(l for l in text.splitlines() if l.startswith("Xctrl"))
        # `ready` is not a boundary net, so it takes the protected net's name
        # everywhere it appears, including the pad that shares it.
        self.assertEqual(ctrl.split()[1:3], ["addr[0]", "addr[0]"])
        pad = next(l for l in text.splitlines() if l.startswith("Xpad7"))
        self.assertEqual(pad.split()[1], "addr[0]")

    def test_def_nets_win_then_wildcards_then_the_supply_pairing(self):
        where = netlist.connections(netlist.read_def(DEF), PINS)
        self.assertEqual(where[("pad7", "Y")], "addr[0]")
        self.assertNotIn(("ctrl", "vdd"), where, "the controller spells its rail in lower case")
        self.assertEqual(where[("tie_pad7_A", "VDD")], "VDD")
        self.assertEqual(where[("pad7", "DVDD")], "VDD")
        self.assertEqual(where[("dvdd0", "DVSS")], "VSS")
        self.assertIsNone(where.get(("spec_1", "top")))

    def test_a_pin_nothing_connects_gets_a_net_of_its_own(self):
        text = self.emit()
        spec = next(l for l in text.splitlines() if l.startswith("Xspec_1"))
        self.assertEqual(spec.split()[1:3], ["n3", "n4"])
        self.assertIn("unconnected pins 4", text)
        pad = next(l for l in text.splitlines() if l.startswith("Xpad7"))
        self.assertEqual(pad.split()[1:9], ["ready", "static_pad7_A", "VDD", "VSS", "bidir_PAD[8]", "VDD", "VSS", "addr[0]"])

    def test_terminals_name_the_def_instance_under_the_label(self):
        defn = netlist.read_def(DEF)
        placed = netlist.place_terminals(defn, TERM, IO)
        self.assertEqual([(t["name"], t["instance"], t["pin"]) for t in placed], [("bidir_PAD[8]", "pad7", "PAD"), ("VDD", "dvdd0", "DVDD")])
        twice = DEF.replace("spec_1 mim_1_kelvin + FIXED ( 1000 2000 )", "spec_1 gf180mcu_fd_io__dvdd + FIXED ( 5407320 -68000 )")
        with self.assertRaisesRegex(netlist.NetlistError, "1 in the GDS and 2 in the DEF"):
            netlist.place_terminals(netlist.read_def(twice), TERM[1:], IO)
        with self.assertRaisesRegex(netlist.NetlistError, "predates placed instances"):
            netlist.place_terminals(defn, TERM, None)

    def test_a_rotated_pad_is_named_by_its_lef_box_not_its_origin(self):
        """The five-macro die's right-edge pads (``r90``): ``assemble.py`` checks
        the frame against the DEF at the lower left of each pad's LEF box, which
        a rotation moves off the cell's GDS origin, so the origin rule of the
        fixture's ``r0`` pads names none of them (issue #91, first full-die run)."""
        defn = netlist.read_def(ROTATED)
        self.assertEqual(defn["orientations"], {"pad1131": "W", "pad898": "W"})
        terminals = [
            {**TERM[1], "rot": "r90", "origin": [3906000, 2207000], "name": "VDD_B"},
            {**TERM[1], "rot": "r90", "origin": [3906000, 519000]},
        ]
        placed = netlist.place_terminals(defn, terminals, ROTATED_IO)
        self.assertEqual([(t["name"], t["instance"]) for t in placed], [("VDD_B", "pad898"), ("VDD", "pad1131")])
        with self.assertRaisesRegex(netlist.NetlistError, "matches 0 placed"):
            netlist.place_terminals(defn, [{**terminals[1], "origin": [3906000, 2629000]}], ROTATED_IO)
        # The same two pads, but the DEF places one of them one slot off: no
        # single translation puts both GDS instances on DEF instances.
        shifted = ROTATED.replace("( 7112000 4414000 ) W", "( 7112000 4836000 ) W")
        with self.assertRaisesRegex(netlist.NetlistError, "0 ways"):
            netlist.place_terminals(netlist.read_def(shifted), terminals, ROTATED_IO)
        # A DEF that names one orientation and a GDS that places another.
        with self.assertRaisesRegex(netlist.NetlistError, "2 in the GDS and 0 in the DEF"):
            netlist.place_terminals(netlist.read_def(ROTATED.replace(") W ;", ") N ;")), terminals, ROTATED_IO)
        # A GDS class with a member the DEF does not place.
        with self.assertRaisesRegex(netlist.NetlistError, "3 in the GDS and 2 in the DEF"):
            netlist.place_terminals(defn, terminals, ROTATED_IO + [{**ROTATED_IO[0], "origin": [3906000, 4106000]}])

    def test_the_orientation_codes_are_the_stream_assembler_s(self):
        """``ORIENT`` here must be the shared table ``assemble.py`` uses when
        accepting the frame's pads against the routed floorplan."""
        self.assertIs(netlist.ORIENT, carrier.ORIENT)
        self.assertEqual(len(netlist.ORIENT), 8)
        tree = ast.parse((REPO / "flow" / "shuttle-stream" / "assemble.py").read_text())
        imported = {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module == "layout.carrier"
            for alias in node.names
        }
        self.assertIn("ORIENT", imported)

    def test_the_kelvin_abstract_names_the_gds_cell(self):
        self.assertEqual(netlist.gds_master("mim_1_kelvin", PINS), "mim_1")
        self.assertEqual(netlist.gds_master("mim_1", PINS), "mim_1")
        with self.assertRaisesRegex(netlist.NetlistError, "the GDS does not hold"):
            netlist.gds_master("mim_9_kelvin", PINS)
        with self.assertRaisesRegex(netlist.NetlistError, "does not hold"):
            netlist.emit(netlist.read_def(DEF), {k: v for k, v in PINS.items() if k != "mim_1"}, [])

    def test_break_leaves_one_pin_off_its_net(self):
        opened = self.emit(break_pin=("tie_pad7_A", "ZN"))
        self.assertIn("Xtie_pad7_A VDD VSS open_tie_pad7_A_ZN ", opened)
        self.assertIn("unconnected pins 5", opened)
        self.assertIn("Xpad7 ready static_pad7_A ", opened)
        with self.assertRaisesRegex(netlist.NetlistError, "--break wants a connected pin"):
            self.emit(break_pin=("spec_1", "top"))

    def test_short_joins_two_nets(self):
        shorted = self.emit(short=("addr[0]", "ready"))
        self.assertIn("Xpad7 addr[0] static_pad7_A", shorted)
        self.assertIn("Xctrl addr[0] addr[0]", shorted)
        with self.assertRaisesRegex(netlist.NetlistError, "--short"):
            self.emit(short=("addr[0]", "nowhere"))

    def test_unpair_gives_a_paired_pin_its_own_net(self):
        text = self.emit(unpair="DVDD")
        self.assertIn("Xdvdd0 DVDD_unpaired VSS VSS", text)
        self.assertIn("Xpad7 ready static_pad7_A DVDD_unpaired VSS bidir_PAD[8] VDD VSS addr[0]", text)
        with self.assertRaisesRegex(netlist.NetlistError, "--unpair"):
            self.emit(unpair="VDD")

    def test_the_request_abstracts_the_labelled_masters_and_turns_the_well_label_off(self):
        request = netlist.request(pins_doc(), "chip_top.spice", "in/die.gds")
        self.assertEqual(request["layout"]["abstract_cells"], sorted(PINS))
        self.assertEqual(request["layout"]["label_layers"], {"well": None})
        self.assertEqual(request["layout"]["file"], "in/die.gds")
        self.assertEqual(request["reference"], {"netlist": "chip_top.spice", "top": "chip_top"})
        self.assertTrue(request["options"]["anchor_top_level_pins"])
        self.assertNotIn("sealring", json.dumps(request))

    def test_supply_pairing_matches_the_straps(self):
        self.assertIs(netlist.SUPPLY_PAIRS, carrier.SUPPLY_PAIRS)
        self.assertEqual(netlist.SUPPLY_PAIRS, {"DVDD": "VDD", "DVSS": "VSS"})
        self.assertIs(netlist._digest, records.sha256_file)
        tree = ast.parse((REPO / "flow" / "padframe-power" / "connect.py").read_text())
        imported = {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module == "layout.carrier"
            for alias in node.names
        }
        self.assertIn("SUPPLY_PAIRS", imported)

    def test_the_well_label_is_not_a_pin_label(self):
        self.assertEqual(netlist.LABEL_LAYERS, ((34, 10), (36, 10), (42, 10), (46, 10), (81, 10)))
        self.assertNotIn((21, 10), netlist.LABEL_LAYERS)

    def test_usage(self):
        import contextlib, io
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(netlist.main(["bogus"]), 2)
            self.assertEqual(netlist.main([]), 2)
        self.assertIn("usage: python3 -m layout.netlist", err.getvalue())

    def test_emit_help_by_file_and_module(self):
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        with tempfile.TemporaryDirectory() as outside:
            for args, cwd in (
                ([REPO / "layout" / "netlist.py"], outside),
                (["-m", "layout.netlist"], REPO),
            ):
                with self.subTest(args=args):
                    result = subprocess.run(
                        [sys.executable, "-S", *args, "emit", "--help"],
                        cwd=cwd,
                        env=env,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("--break INST.PIN", result.stdout)


def _klayout():
    try:
        import klayout.db  # noqa: F401
        return True
    except ImportError:
        return False


def _quiet(*argv):
    """Run a ``layout.netlist`` subcommand with its progress line swallowed."""
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        return netlist.main(list(argv))


def _klt():
    if os.environ.get("KLT"):
        return os.environ["KLT"].split()
    return ["klt"] if shutil.which("klt") else None


@unittest.skipUnless(_klayout(), "no klayout module: run under the klt environment")
class FixturePinsTests(unittest.TestCase):
    """``pins`` on the committed cut of the five-macro stream: one bi_24t pad
    with its seven static-control ties and the real routes between them, a
    lone dvdd pad with its package label, a lone MIM."""

    def test_pins_reads_the_same_pins_klt_will(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "pins.json"
            self.assertEqual(_quiet("pins", str(FIXTURE / "chip_top.gds"), "--out", str(out)), 0)
            doc = json.loads(out.read_text())
        self.assertEqual(
            doc["cells"],
            {
                "gf180mcu_fd_io__bi_24t": ["A", "CS", "DVDD", "DVSS", "IE", "OE", "PAD", "PD", "PU", "SL", "VDD", "VSS", "Y"],
                "gf180mcu_fd_io__dvdd": ["DVDD", "DVSS", "VSS"],
                "gf180mcu_fd_sc_mcu7t5v0__tiel": ["VDD", "VSS", "ZN"],
                "mim_452": ["bot", "top"],
            },
        )
        self.assertEqual(doc["unlabelled"], [])
        self.assertEqual(
            doc["terminals"],
            [
                {"name": "VDD", "master": "gf180mcu_fd_io__dvdd", "origin": [2703660, -34000], "pin": "DVDD", "rot": "r0"},
                {"name": "bidir_PAD[8]", "master": "gf180mcu_fd_io__bi_24t", "origin": [2468500, 26000], "pin": "PAD", "rot": "r0"},
            ],
        )
        self.assertEqual(len(doc["instances"]), 10)
        self.assertIn({"master": "gf180mcu_fd_io__dvdd", "origin": [2703660, -34000], "rot": "r0"}, doc["instances"])
        self.assertEqual({i["rot"] for i in doc["instances"]}, {"r0"})
        self.assertEqual(doc["gds_sha256"], netlist._digest(FIXTURE / "chip_top.gds"))

    def test_the_fixture_def_generates_the_reference(self):
        with tempfile.TemporaryDirectory() as tmp:
            pins = Path(tmp) / "pins.json"
            _quiet("pins", str(FIXTURE / "chip_top.gds"), "--out", str(pins))
            out = Path(tmp) / "chip_top.spice"
            self.assertEqual(_quiet("emit", str(FIXTURE / "routed.def"), "--pins", str(pins), "--out", str(out)), 0)
            text = out.read_text()
        self.assertEqual(text.count("\nX"), 10)
        self.assertIn(".subckt chip_top VDD bidir_PAD[8]\n", text)
        self.assertIn("Xdvdd0 VDD VSS VSS gf180mcu_fd_io__dvdd\n", text)
        self.assertIn("Xspec_452 n2 n3 mim_452\n", text)


@unittest.skipUnless(_klt() and _klayout(), "no klt or klayout: run under the klt environment")
class FixtureCompareTests(unittest.TestCase):
    """The real pinned ``klt lvs`` on the fixture, against the generated
    reference. The fixture is a cut: no filler rail joins the cells' supplies,
    so the supplies are the one thing that cannot pair here, and every signal
    net does. The open control must add exactly the opened pin's entry."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.root = Path(cls.tmp.name)
        subprocess.run(["git", "init", "-q", str(cls.root)], check=True)
        cls.dir = cls.root / "diecheck/out"
        cls.dir.mkdir(parents=True)
        pins = cls.dir / "pins.json"
        _quiet("pins", str(FIXTURE / "chip_top.gds"), "--out", str(pins))
        _quiet("emit", str(FIXTURE / "routed.def"), "--pins", str(pins), "--out", str(cls.dir / "chip_top.spice"))
        _quiet("emit", str(FIXTURE / "routed.def"), "--pins", str(pins), "--break", "tie_pad1016_A.ZN", "--out", str(cls.dir / "chip_top.open.spice"))
        shutil.copy2(FIXTURE / "chip_top.gds", cls.root / "diecheck.gds")
        cls.klt = _klt()
        codes = {}
        for name in ("", "-open"):
            _quiet(
                "request", "--pins", str(pins), "--gds", "../../diecheck.gds",
                "--netlist", f"chip_top{name.replace('-', '.')}.spice",
                "--out", str(cls.dir / f"lvs{name}.req.json"),
            )
            done = subprocess.run([*cls.klt, "lvs", f"lvs{name}.req.json", "--format", "json", "-o", f"lvs{name}.json"], cwd=cls.dir, capture_output=True, text=True)
            if done.returncode not in (0, 3):
                raise AssertionError(done.stderr[-2000:])
            codes[name] = done.returncode
        cls.rc, cls.rc_open = codes[""], codes["-open"]
        cls.lvs = json.loads((cls.dir / "lvs.json").read_text())
        cls.open = json.loads((cls.dir / "lvs-open.json").read_text())

    def test_the_compare_runs_on_the_pinned_klt_and_the_curated_deck(self):
        build = json.loads(subprocess.check_output([*self.klt, "version", "--format", "json"]))
        self.assertIs(build["dirty"], False)
        self.assertTrue(build["reinstall_spec"])
        if build["git_commit"] != toolchain_pin.load()["klt_last_verified_commit"]:
            self.assertTrue(build["is_release"], "expected the layout commit or the signoff release")
            self.assertEqual(build["version"], KLT_PIN)
        for report in (self.lvs, self.open):
            self.assertEqual(report["provenance"]["klt_git_commit"], build["git_commit"])
            self.assertEqual(report["provenance"]["klt_version"], build["version"])
            self.assertEqual(report["provenance"]["klt_reinstall_spec"], build["reinstall_spec"])
        self.assertEqual(self.lvs["provenance"]["deck"]["name"], "gf180mcu")
        self.assertEqual(self.lvs["abstract_cells"], ["gf180mcu_fd_io__bi_24t", "gf180mcu_fd_io__dvdd", "gf180mcu_fd_sc_mcu7t5v0__tiel", "mim_452"])
        self.assertEqual({c["cell"]: c["pin_count"] for c in self.lvs["abstracted_cells"]}, {"gf180mcu_fd_io__bi_24t": 13, "gf180mcu_fd_io__dvdd": 3, "gf180mcu_fd_sc_mcu7t5v0__tiel": 3, "mim_452": 2})
        self.assertEqual(self.lvs["counts"]["devices"], {"layout": 0, "reference": 0, "matched": 0})

    def test_every_signal_net_and_pin_pairs_and_only_the_cut_supplies_differ(self):
        self.assertEqual((self.rc, self.lvs["status"], self.lvs["mismatch_count"], self.lvs["error_count"]), (3, "mismatch", 22, 18))
        self.assertEqual(self.lvs["category_error_counts"], {"hints.rejected": 1, "net.merged": 1, "net.split": 6, "topology": 10})
        self.assertEqual(self.lvs["counts"]["pins"], {"layout": 2, "reference": 2, "matched": 23})
        paired = [(e["layout"], e["reference"]) for e in self.lvs["net_correspondence"] if e.get("pin")]
        self.assertIn(("bidir_PAD[8]", "BIDIR_PAD[8]"), paired)
        self.assertEqual(len(paired), 22, "every pin of every abstract cell paired by name")
        self.assertIn(("ZN", "ZN"), paired)
        named = json.dumps(self.lvs["mismatches"])
        self.assertNotIn("STATIC_PAD1016", named, "a routed static-control net mismatched")
        rejected = [m for m in self.lvs["mismatches"] if m["category"] == "hints.rejected"]
        self.assertEqual([m["net"]["layout"] for m in rejected], ["VDD"], "only the cut's supply terminal failed to anchor")
        supply_only = {json.dumps(m.get("net")) for m in self.lvs["mismatches"] if m["category"] in ("net.merged", "net.split")}
        self.assertTrue(all("VSS" in n or "VDD" in n or "$" in n for n in supply_only), supply_only)

    def test_the_open_control_adds_exactly_the_opened_net(self):
        self.assertEqual((self.rc_open, self.open["status"], self.open["mismatch_count"]), (3, "mismatch", 23))
        def key(m):
            return (m["category"], m["description"], json.dumps(m.get("net"), sort_keys=True))
        baseline = {key(m) for m in self.lvs["mismatches"]}
        added = [m for m in self.open["mismatches"] if key(m) not in baseline]
        self.assertEqual(len(added), 1)
        self.assertEqual(added[0]["category"], "net.merged")
        self.assertEqual(added[0]["net"]["reference"], "OPEN_TIE_PAD1016_A_ZN")

    def test_klt_check_replays_both_reports_where_their_inputs_are_recorded(self):
        """The job's tree: a git root above OUTDIR, the GDS staged beside it.
        ``--check`` re-hashes both inputs and the deck and must not drift."""
        for name, spice, report in (
            ("lvs.json", "chip_top.spice", self.lvs),
            ("lvs-open.json", "chip_top.open.spice", self.open),
        ):
            with self.subTest(report=name):
                self.assertEqual(report["layout"], {"path": "diecheck.gds", "scope": "repo"})
                self.assertEqual(report["reference"], {"path": f"diecheck/out/{spice}", "scope": "repo"})
                checked = subprocess.run(
                    [*self.klt, "lvs", "--check", f"diecheck/out/{name}", "--format", "json"],
                    cwd=self.root, capture_output=True, text=True,
                )
                self.assertEqual(checked.returncode, 0, checked.stderr[-2000:])
                self.assertEqual(json.loads(checked.stdout)["status"], "match")


if __name__ == "__main__":
    unittest.main()
