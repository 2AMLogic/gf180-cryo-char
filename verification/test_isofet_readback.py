"""The per-terminal readback of the isolated FETs and its branch-open control (issue #295)."""

import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

import klayout.db as db

ROOT = Path(__file__).resolve().parents[1]
FLOW = ROOT / "flow/shuttle-stream"
sys.path.insert(0, str(FLOW))
import earlier_selection  # noqa: E402
import isofet_readback as readback  # noqa: E402
from assemble import digest, stream  # noqa: E402
from layout.gds import write_gds  # noqa: E402
from prepare_carrier import section  # noqa: E402

DEVICE = FLOW / "device-carrier"
RECORD = DEVICE / "isofet-readback.json"
PAIRS = {"D": "F1", "G": "F2", "S": "F3", "B": "F4"}
sha256 = lambda data: hashlib.sha256(data).hexdigest()  # noqa: E731
# Wire centre lines of a routed NETS entry, in nanometres (the DEF's units are 0.5 nm).
SEGMENT = re.compile(r"(?:ROUTED|NEW|FIXED) (Metal\d) \( (\d+) (\d+)(?: \d+)? \) \( (\S+) (\S+)(?: \d+)? \)")


def interface():
    with patch.dict(os.environ, {earlier_selection.ENV: "1"}):
        return earlier_selection.interface()


def declared(open_nets=()):
    """The bank's 64 nets as the carrier DEF declares them, with `open_nets` in two conductors."""
    signals, groups = {}, {}
    for code in readback.CODES:
        for bus in PAIRS.values():
            net = f"{bus}_{code}"
            signals[net] = [(f"sw_bank_{code >> 4:02d}", net), (readback.BANK, net)]
            groups[net] = {1, 2} if net in open_nets else {1}
    return signals, groups


def result(open_nets=(), gds="gds", connected=582):
    """A readback of the stand-in declaration, as `record` reads one."""
    rows = readback.paths(*declared(open_nets), interface())
    return {
        "gds_sha256": gds,
        "signal_nets": 1638,
        "signal_nets_physically_connected": connected,
        "isolated_fets": {**readback.summary(rows), "terminals": rows},
    }


class Paths(unittest.TestCase):
    def test_every_terminal_is_listed_with_its_addressed_selector_pin(self):
        rows = readback.paths(*declared(), interface())
        self.assertEqual(len(rows), 64)
        for row in rows:
            bank = f"sw_bank_{row['code'] >> 4:02d}"
            self.assertEqual(
                (row["net"], row["specimen_pin"], row["selector_pin"], row["conductors"]),
                (f"{PAIRS[row['terminal']]}_{row['code']}", f"{readback.BANK}.{row['net']}",
                 f"{bank}.{row['net']}", 1),
            )
        self.assertEqual({row["selector_pin"].split(".")[0] for row in rows}, {"sw_bank_25", "sw_bank_26"})
        self.assertEqual(
            readback.summary(rows),
            {"paths": 64, "paths_connected": 64, "complete_duts": 16, "incomplete_duts": [], "open": []},
        )

    def test_an_open_terminal_names_its_code_and_leaves_the_rest(self):
        rows = readback.paths(*declared(("F2_405",)), interface())
        self.assertEqual(
            readback.summary(rows),
            {"paths": 64, "paths_connected": 63, "complete_duts": 15,
             "incomplete_duts": [405], "open": ["405 G F2_405"]},
        )
        intact = readback.paths(*declared(), interface())
        self.assertEqual(readback.lost(intact, rows), ["F2_405"])
        self.assertEqual(readback.lost(rows, rows), [])
        both = readback.paths(*declared(("F4_416", "F1_401")), interface())
        self.assertEqual(readback.lost(intact, both), ["F1_401", "F4_416"])
        with self.assertRaisesRegex(ValueError, "does not declare the isolated FETs"):
            readback.lost(intact, rows[:63])

    def test_a_declaration_the_interface_does_not_address_is_refused(self):
        def extra(s, g):
            s["extra"] = [(readback.BANK, "extra")]
            g["extra"] = {1}

        for name, change, message in (
            ("another bank", lambda s, g: s["F1_401"].__setitem__(0, ("sw_bank_26", "F1_401")), "F1_401 does not run"),
            ("a third terminal", lambda s, g: s["F3_411"].append(("cryo_char_ctrl", "F3_411")), "F3_411 does not run"),
            ("an undeclared net", lambda s, g: s["F2_407"].clear(), "F2_407 does not run"),
            ("an extra net on the bank", extra, "other nets on the isolated-FET bank"),
        ):
            with self.subTest(change=name):
                signals, groups = declared()
                change(signals, groups)
                with self.assertRaisesRegex(ValueError, message):
                    readback.paths(signals, groups, interface())


class OpenBranch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.here = Path(self.tmp.name)
        layout = db.Layout()
        layout.dbu = 0.001
        top = layout.create_cell("chip_top")
        metal2 = top.shapes(layout.layer(36, 0))
        metal2.insert(db.Box(1000, 0, 1280, 6000))
        metal2.insert(db.Box(1000, 6000, 1280, 10000))
        metal2.insert(db.Box(1560, 0, 1840, 10000))
        top.shapes(layout.layer(38, 0)).insert(db.Box(1050, 7900, 1230, 8080))
        child = layout.create_cell("child")
        child.shapes(layout.layer(36, 0)).insert(db.Box(3000, 3000, 3280, 8000))
        top.insert(db.CellInstArray(child.cell_index(), db.Trans(db.Trans.R0, 0, 0)))
        self.source = self.here / "source.gds"
        write_gds(layout, self.source, cell=top)
        self.output = self.here / "cut.gds"

    def boxes(self, path):
        layout = stream(path)
        return sorted(
            ((s.bbox().left, s.bbox().bottom, s.bbox().right, s.bbox().top)
             for s in layout.top_cell().shapes(layout.layer(36, 0)).each()),
        )

    def test_the_cut_takes_one_wire_width_out_of_the_top_cell_alone(self):
        box = (860, 4600, 1420, 5400)
        self.assertEqual(readback.open_branch(self.source, self.output, box=box), 280 * 800)
        self.assertEqual(self.boxes(self.output), [
            (1000, 0, 1280, 4600), (1000, 5400, 1280, 6000),
            (1000, 6000, 1280, 10000), (1560, 0, 1840, 10000),
        ])
        self.assertNotEqual(digest(self.source), digest(self.output))
        again = self.here / "again.gds"
        readback.open_branch(self.source, again, box=box)
        self.assertEqual(digest(again), digest(self.output))

    def test_a_box_that_is_not_on_one_straight_wire_is_refused(self):
        for name, box, message in (
            ("two conductors", (1280, 4600, 1560, 5400), "touches 2 conductors"),
            ("nothing", (5000, 4600, 5560, 5400), "touches 0 conductors"),
            ("a via", (860, 7900, 1420, 8740), "lies over a via"),
            ("a child cell's wire", (2860, 5000, 3420, 5800), "not on a wire of the top cell"),
        ):
            with self.subTest(box=name):
                with self.assertRaisesRegex(ValueError, message):
                    readback.open_branch(self.source, self.output, box=box, name="stand-in")
                self.assertFalse(self.output.exists())

    def test_the_committed_cut_is_one_wire_width_across_and_its_length_along(self):
        left, bottom, right, top = readback.FAULT_BOX
        self.assertEqual((right - left, top - bottom), (560, 800))
        self.assertEqual((readback.FAULT_LAYER, readback.FAULT_NET), ((36, 0), "F1_401"))


class Commands(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.here = Path(tmp.name)
        self.gds = self.here / "source.gds"
        self.routed = self.here / "source.def"
        self.routed.write_text("stand-in DEF")
        self.write_trunk()
        record = self.here / "readback.json"
        record.write_text(json.dumps({"parent_gds_sha256": digest(self.gds)}))
        self.enterContext(patch.object(readback, "READBACK_RECORD", record))

    def write_trunk(self, width=280, child_wire=False):
        layout = db.Layout()
        layout.dbu = 0.001
        top = layout.create_cell("chip_top")
        layer = layout.layer(*readback.FAULT_LAYER)
        left, bottom, right, high = readback.FAULT_BOX
        x = (left + right) // 2
        trunk = db.Box(x - width // 2, bottom - 1000, x + width // 2, high + 1000)
        top.shapes(layer).insert(trunk)
        if child_wire:
            child = layout.create_cell("child")
            child.shapes(layer).insert(trunk)
            top.insert(db.CellInstArray(child.cell_index(), db.Trans()))
        write_gds(layout, self.gds, cell=top)

    def test_open_only_cuts_the_verified_parent(self):
        output = self.here / "copy.gds"
        args = ["open", str(self.gds), str(output)]
        readback.main(args)
        copy = stream(output)
        metal = db.Region(copy.top_cell().begin_shapes_rec(copy.layer(*readback.FAULT_LAYER)))
        self.assertEqual(metal.merged().count(), 2)
        good_copy = digest(output)

        # Both layouts would still conduct if only the top-cell cut box were removed.
        for width, child_wire in ((800, False), (280, True)):
            with self.subTest(width=width, child_wire=child_wire):
                self.write_trunk(width, child_wire)
                with self.assertRaisesRegex(ValueError, "requires the verified carrier GDS"):
                    readback.main(args)
                self.assertEqual(digest(output), good_copy)

    def test_commands_preserve_inputs_when_the_output_aliases_them(self):
        inputs = [str(self.gds), str(self.routed), str(self.here)]
        for source in (self.gds, self.routed):
            before = digest(source)
            symlink = source.with_suffix(".symlink" + source.suffix)
            symlink.symlink_to(source)
            hardlink = source.with_suffix(".hardlink" + source.suffix)
            hardlink.hardlink_to(source)
            commands = [["readback", *inputs], ["record", *inputs]]
            if source == self.gds:
                commands.append(["open", str(source)])
            for command in commands:
                for output in (source, symlink, hardlink):
                    with self.subTest(command=command[0], output=output.name):
                        with self.assertRaisesRegex(ValueError, "identifies input"):
                            readback.main([*command, str(output)])
                        self.assertEqual(digest(source), before)


class Record(unittest.TestCase):
    def record(self, intact, faulted, counted=(1638, 582)):
        """Run `record` on two stand-in readbacks, with the cut and the parent check standing in."""
        source, routed = self.here / "candidate.gds", self.here / "candidate.def"
        source.write_bytes(b"carrier")
        routed.write_bytes(b"def")
        parent = {"physical_interfaces": {
            "signal_nets": counted[0], "signal_nets_physically_connected": counted[1]}}
        def cut(_, output):
            output.write_bytes(b"copy")
            return 280 * 800

        with tempfile.TemporaryDirectory() as scratch, patch.object(readback, "open_branch", cut), patch.object(
            readback, "readback", lambda path, *_: faulted if path.read_bytes() == b"copy" else intact
        ), patch.object(readback, "check_parent", lambda *_, **__: parent):
            return readback.record(source, routed, self.here, Path(scratch), interface())

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.here = Path(self.tmp.name)

    def test_the_record_keeps_a_copy_that_loses_the_cut_s_terminal_alone(self):
        record = self.record(result(), result(("F1_401",), gds="copy", connected=581))
        self.assertEqual(
            (record["schema"], record["parent_gds_sha256"], record["parent_def_sha256"]),
            ("gf180-cryo-char.flow/carrier-isofet-readback/1", "gds", sha256(b"def")),
        )
        fault = record["fault_control"]
        self.assertEqual(
            (fault["name"], fault["net"], fault["code"], fault["terminal"], fault["layer"], fault["box_nm"],
             fault["removed_nm2"], fault["gds_sha256"], fault["signal_nets"],
             fault["signal_nets_physically_connected"], fault["lost"]),
            (readback.FAULT, "F1_401", 401, "D", [36, 0], list(readback.FAULT_BOX), 224000, "copy",
             1638, 581, ["F1_401"]),
        )
        self.assertEqual(
            fault["isolated_fets"],
            {"paths": 64, "paths_connected": 63, "complete_duts": 15, "incomplete_duts": [401],
             "open": ["401 D F1_401"]},
        )
        self.assertEqual(record["intact"]["isolated_fets"]["paths_connected"], 64)

    def test_a_copy_that_loses_another_or_a_further_terminal_is_refused(self):
        for name, faulted, counted in (
            ("another terminal", result(("F2_405",), gds="copy", connected=581), (1638, 582)),
            ("two terminals", result(("F1_401", "F3_402"), gds="copy", connected=579), (1638, 582)),
            ("its terminal but a signal kept", result(("F1_401",), gds="copy", connected=582), (1638, 582)),
            ("nothing", result(gds="copy", connected=582), (1638, 582)),
        ):
            with self.subTest(copy=name):
                with self.assertRaisesRegex(ValueError, "not F1_401 alone"):
                    self.record(result(), faulted, counted)

    def test_a_carrier_the_probe_did_not_count_is_refused(self):
        for counted in ((1638, 581), (1637, 582)):
            with self.subTest(counted=counted):
                with self.assertRaisesRegex(ValueError, "not the carrier probe's"):
                    self.record(result(), result(), counted)
        with self.assertRaisesRegex(ValueError, "does not declare the isolated FETs"):
            fewer = result(("F1_401",), gds="copy", connected=581)
            fewer["isolated_fets"]["terminals"].pop()
            self.record(result(), fewer)


class CommittedRecord(unittest.TestCase):
    def test_the_record_is_bound_to_the_repaired_carrier(self):
        record = json.loads(RECORD.read_text())
        parent = json.loads((DEVICE / "decoder-antenna.json").read_text())
        self.assertEqual(
            (record["schema"], record["parent_gds_sha256"], record["parent_def_sha256"]),
            ("gf180-cryo-char.flow/carrier-isofet-readback/1", parent["gds_sha256"], parent["def_sha256"]),
        )
        intact = record["intact"]
        self.assertEqual(intact["gds_sha256"], parent["gds_sha256"])
        self.assertEqual(
            (intact["signal_nets"], intact["signal_nets_physically_connected"]),
            (parent["physical_interfaces"]["signal_nets"],
             parent["physical_interfaces"]["signal_nets_physically_connected"]),
        )
        # Every path is one conductor from the bank to the pin that addresses its code.
        self.assertEqual(intact["isolated_fets"], {
            **readback.summary(readback.paths(*declared(), interface())),
            "terminals": readback.paths(*declared(), interface()),
        })
        self.assertEqual((intact["isolated_fets"]["paths"], intact["isolated_fets"]["complete_duts"]), (64, 16))

    def test_the_open_branch_cost_its_own_terminal_and_no_other_path(self):
        record = json.loads(RECORD.read_text())
        fault = record["fault_control"]
        self.assertEqual(
            (fault["name"], fault["net"], fault["code"], fault["terminal"], fault["layer"], fault["box_nm"]),
            (readback.FAULT, readback.FAULT_NET, 401, "D", list(readback.FAULT_LAYER), list(readback.FAULT_BOX)),
        )
        self.assertEqual((fault["signal_nets"], fault["signal_nets_physically_connected"], fault["lost"]),
                         (1638, 581, ["F1_401"]))
        self.assertEqual(
            fault["isolated_fets"],
            {"paths": 64, "paths_connected": 63, "complete_duts": 15, "incomplete_duts": [401],
             "open": ["401 D F1_401"]},
        )
        # The cut is the 0.28 µm wire through the box's 0.8 µm, and the copy is no other stream.
        self.assertEqual(fault["removed_nm2"], 280 * (fault["box_nm"][3] - fault["box_nm"][1]))
        self.assertNotEqual(fault["gds_sha256"], record["parent_gds_sha256"])

    def test_the_cut_sits_on_the_committed_route_of_its_net(self):
        with gzip.open(DEVICE / "isofet-routes.def.gz", "rt") as f:
            entry = section(f.read(), "NETS")[readback.FAULT_NET]
        wires = [
            (metal, int(x1) // 2, int(y1) // 2, int(x1 if x2 == "*" else x2) // 2, int(y1 if y2 == "*" else y2) // 2)
            for metal, x1, y1, x2, y2 in SEGMENT.findall(entry)
        ]
        left, bottom, right, top = readback.FAULT_BOX
        on_route = [
            (x1, y1, x2, y2) for metal, x1, y1, x2, y2 in wires
            if metal == "Metal2" and x1 == x2 == (left + right) // 2 and min(y1, y2) <= bottom and top <= max(y1, y2)
        ]
        self.assertEqual(len(on_route), 1)
        self.assertEqual(max(on_route[0][3] - on_route[0][1], on_route[0][1] - on_route[0][3]), 1134560)


@unittest.skipUnless(
    os.environ.get("ISOFET_READBACK_PARENT") and os.environ.get("CARRIER_LEFS"),
    "needs the antenna-repaired carrier and the exit LEFs",
)
class OnTheCarrier(unittest.TestCase):
    def test_the_record_replays_on_the_repaired_carrier(self):
        parent = Path(os.environ["ISOFET_READBACK_PARENT"])
        with tempfile.TemporaryDirectory() as scratch:
            replayed = readback.record(parent / "candidate.gds", parent / "candidate.def",
                                       Path(os.environ["CARRIER_LEFS"]), Path(scratch), interface())
        self.assertEqual(replayed, json.loads(RECORD.read_text()))


if __name__ == "__main__":
    unittest.main()
