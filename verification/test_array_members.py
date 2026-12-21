"""The array stages routed with the decoder's member enables (issue #330): its driver and record."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
FLOW = ROOT / "flow/shuttle-stream"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(FLOW))
import array_members as members  # noqa: E402
from prepare_carrier import section, write_section  # noqa: E402
from trial_route import digest, router_input  # noqa: E402

DEVICE = FLOW / "device-carrier"
IMAGE = "openroad/orfs@sha256:bb7f31697fb8466ab61852fc796376cc16d9df38f762ccb733218b8a5e55824b"
BUILD = "26Q3-1510-g6cb3f2b704"
# The original measurement used the driver at adc5d06c86ec3917dbc290f304f291c6230ccbfc.
MEASUREMENT_DRIVER_SHA256 = "9ac8731eeb9ecd8c4028db2fde68b77e84cd7316bebab0109fa1182fe114b5f2"
EMPTY = "DESIGN chip_top ;\nUNITS DISTANCE MICRONS 2000 ;\nNETS 0 ;\nEND NETS\n\nEND DESIGN\n"


def declaration(name, *terminals):
    return f"{name} ( " + " ) ( ".join(f"{inst} {pin}" for inst, pin in terminals) + " ) + USE SIGNAL"


def routed(name, terminals, wires):
    """A fixed net: its declaration and the wires of its route, the first fixed and the rest new."""
    lines = [f"      + FIXED {wires[0]}"] + [f"      NEW {wire}" for wire in wires[1:]]
    return declaration(name, *terminals) + "\n" + "\n".join(lines)


# A stand-in carrier: two member enables of the decoder, one routed and one not, a
# fixed net of another family, a fixed and an open net of the native array, and a
# net of another array.
NETS = {
    "member_enable[11]": routed(
        "member_enable[11]", (("ctrl", "member_enable[11]"), ("sw_bank_23", "men11")),
        ("Metal2 ( 2000 2000 ) ( 6000 * )", "Metal3 ( 6000 2000 ) ( * 8000 )"),
    ),
    "member_enable_b[13]": declaration(
        "member_enable_b[13]", ("ctrl", "member_enable_b[13]"), ("sw_bank_24", "men_b13")
    ),
    "bank_enable[3]": routed(
        "bank_enable[3]", (("ctrl", "bank_enable[3]"), ("sw_bank_23", "ben3")),
        ("Metal3 ( 0 20000 ) ( 40000 * )",),
    ),
    "F3_368": declaration("F3_368", ("sw_bank_23", "F3_368"), ("dut_array_nnative", "F3_368")),
    "F1_368": routed(
        "F1_368", (("sw_bank_23", "F1_368"), ("dut_array_nnative", "F1_368")),
        ("Metal2 ( 10000 20000 ) ( * 26000 )",),
    ),
    "F1_256": declaration("F1_256", ("sw_bank_16", "F1_256"), ("dut_array_nthick", "F1_256")),
}
FAMILY = ("member_enable[11]", "member_enable_b[13]")
# The committed record: three runs, the native array from the opened carrier and the
# other two from the state it ended on.
CHAIN = ["array-nnative", "array-nthick", "array-pthick"]
AFTER = {"array-nnative": None, "array-nthick": "array-nnative", "array-pthick": "array-nnative"}
MEMBERS_32 = sorted(
    [f"member_enable[{n}]" for n in range(16)] + [f"member_enable_b[{n}]" for n in range(16)]
)
# stage nets, stage routed, stage open, member routed, member open, findings, iterations, fixed before
RESULT = {
    "array-nnative": (120, 120, 0, 32, 0, 0, 9, 550),
    "array-nthick": (168, 166, 2, 32, 0, 4, 62, 670),
    "array-pthick": (224, 224, 0, 32, 0, 0, 39, 670),
}


class ArrayMembers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = write_section(EMPTY, "NETS", NETS)
        cls.opened = json.loads((DEVICE / "mim-exits-carrier.json").read_text())

    def test_the_member_enables_are_the_decoder_nets_of_the_family(self):
        self.assertEqual(members.members(NETS), FAMILY)
        with self.assertRaisesRegex(ValueError, "the decoder stage does not route"):
            members.members({**NETS, "member_enable[9]": declaration(
                "member_enable[9]", ("sw_bank_23", "men9"))})
        with self.assertRaisesRegex(ValueError, "declares no member enable"):
            members.members({})

    def test_ripping_takes_the_members_routes_and_nothing_else(self):
        ripped = members.ripped(self.text, FAMILY)
        nets = section(ripped, "NETS")
        self.assertEqual(list(nets), list(NETS))
        self.assertEqual(nets["member_enable[11]"], declaration(
            "member_enable[11]", ("ctrl", "member_enable[11]"), ("sw_bank_23", "men11")))
        for name in NETS:
            if name != "member_enable[11]":
                self.assertEqual(nets[name], NETS[name], name)
        self.assertEqual(section(self.text, "NETS")["member_enable[11]"], NETS["member_enable[11]"])
        self.assertEqual(members.ripped(ripped, FAMILY), ripped)
        with self.assertRaisesRegex(ValueError, "declares no net member_enable\\[7\\]"):
            members.ripped(self.text, ("member_enable[7]",))
        with self.assertRaisesRegex(ValueError, "named twice"):
            members.ripped(self.text, ("member_enable[11]", "member_enable[11]"))

    def test_the_run_carries_every_fixed_net_the_stage_and_the_members(self):
        nets = section(self.text, "NETS")
        carried = members.carried(nets, "array-nnative", FAMILY)
        self.assertEqual(list(carried),
                         ["member_enable[11]", "member_enable_b[13]", "bank_enable[3]", "F3_368", "F1_368"])
        committed = {name: entry for name, entry in nets.items() if "+ FIXED " in entry or name in ("F3_368", "F1_368")}
        self.assertEqual(list(members.carried(nets, "array-nnative", ())), list(committed))
        self.assertEqual(list(members.carried(nets, "array-pthick", FAMILY)),
                         ["member_enable[11]", "member_enable_b[13]", "bank_enable[3]", "F1_368"])

    def test_the_members_wire_is_read_by_region(self):
        entry = routed("member_enable[11]", (("ctrl", "member_enable[11]"), ("sw_bank_23", "men11")),
                       ("Metal2 ( 1000 1000 ) ( 3000 * )", "Metal3 ( 3000 1000 ) ( * 5000 )"))
        table = [("here", [0.5, 0.5, 2.5, 1.5]), ("there", [1.0, 2.0, 3.0, 3.0]), ("beyond", [5.0, 5.0, 6.0, 6.0])]
        self.assertEqual(members.member_wire(entry, table), {
            "here": {"Metal2": 1.0, "Metal3": 1.0}, "there": {"Metal3": 0.5},
        })
        self.assertEqual(members.member_wire(declaration("x", ("a", "b")), table), {})

    def test_the_runs_name_one_build(self):
        rows = {"array-nnative": {"openroad": BUILD}, "array-nthick": {"openroad": BUILD}}
        self.assertEqual(members.one_build(rows, {"array-nnative": {"openroad": BUILD}}), BUILD)
        with self.assertRaisesRegex(ValueError, "more than one OpenROAD build"):
            members.one_build(rows, {"array-nnative": {"openroad": "26Q4-0000"}})

    def test_a_run_folder_names_its_stage(self):
        self.assertEqual(members.stage_of("array-nnative"), "array-nnative")
        self.assertEqual(members.stage_of("/tmp/work/array-pthick-again"), "array-pthick")

    def test_the_brief_keeps_the_counts_and_not_the_nets(self):
        row = {"stage": "array-nnative", "nets": 152, "routed": ["a"], "left_open": [], "first_findings": [],
               "ends": {}, "stage_routed": ["a"], "member_routed": [], "member_wire_by_region_um": {}}
        self.assertEqual(json.loads(members.brief(row)), {"stage": "array-nnative", "nets": 152})

    def test_the_record_is_bound_to_the_opened_carrier_and_its_producing_drivers(self):
        record = json.loads((DEVICE / "array-members.json").read_text())
        opened = self.opened
        self.assertEqual(record["schema"], members.SCHEMA)
        self.assertEqual((record["parent_def_sha256"], record["parent_gds_sha256"]),
                         (opened["def_sha256"], opened["gds_sha256"]))
        self.assertEqual((record["blockages"], record["fixed_nets"]), (opened["blockages"]["after"], members.FIXED))
        self.assertEqual((record["router_image"], record["openroad"]), (IMAGE, BUILD))
        self.assertEqual(
            (
                record["driver_sha256"],
                record["route_script_sha256"],
                record["trial_driver_sha256"],
                record["exit_driver_sha256"],
            ),
            tuple(digest(path) for path in (
                FLOW / "trial_route.py", DEVICE / "trial-route.tcl", FLOW / "array_trial.py",
                FLOW / "mim_exits.py")),
        )
        self.assertEqual(record["member_driver_sha256"], MEASUREMENT_DRIVER_SHA256)
        self.assertEqual(record["lef_sha256"], opened["array_trial"]["lef_sha256"])
        self.assertEqual(
            (record["driver_sha256"], record["route_script_sha256"], record["trial_driver_sha256"]),
            (opened["array_trial"]["driver_sha256"], opened["array_trial"]["route_script_sha256"],
             opened["array_trial"]["trial_driver_sha256"]),
        )
        self.assertEqual(record["second_passes"], {})
        self.assertEqual(sorted(record["member_wire_on_parent_um"]), MEMBERS_32)
        self.assertEqual((record["floorplan_um"], record["regions_um"]),
                         (opened["array_trial"]["floorplan_um"], opened["array_trial"]["regions_um"]))

    def test_the_record_holds_the_committed_runs(self):
        record = json.loads((DEVICE / "array-members.json").read_text())
        self.assertEqual(record["chain"], CHAIN)
        self.assertEqual(record["members"], MEMBERS_32)
        runs = {**record["stages"], **{f"{stage}-again": row for stage, row in record["second_passes"].items()}}
        for name in CHAIN:
            row = runs[name]
            stage = members.stage_of(name)
            with self.subTest(run=name):
                self.assertEqual(row["after"], AFTER[name])
                self.assertEqual((row["stage"], row["mode"], row["threads"], row["iteration_limit"]),
                                 (stage, "detailed", 2, members.ITERATIONS))
                self.assertEqual(row["nets"], row["stage_nets"] + row["member_nets"])
                self.assertEqual(len(row["members"]), row["member_nets"])
                self.assertEqual(set(row["members"]), set(MEMBERS_32))
                self.assertEqual(sorted(row["stage_routed"] + row["stage_left_open"] + row["member_routed"]
                                        + row["member_left_open"]), sorted(row["routed"] + row["left_open"]))
                self.assertEqual(RESULT[name], (
                    row["stage_nets"], len(row["stage_routed"]), len(row["stage_left_open"]),
                    len(row["member_routed"]), len(row["member_left_open"]), row["router_drc_findings"],
                    row["detailed_route_iterations"], row["fixed_nets_before"],
                ))
                self.assertLessEqual(row["detailed_route_iterations"], row["iteration_limit"])
                self.assertEqual(row["router_drc_findings"], sum(row["findings_by_type_and_layer"].values()))
                self.assertEqual(len(row["ends"]["nets"]) and sum(row["ends"]["nets"].values()), row["stage_nets"])
                if row["router_drc_findings"]:
                    self.assertEqual(row["router_drc_findings"], sum(
                        region["findings"] for region in row["detail_findings_by_region"].values()))
                    for finding in row["first_findings"]:
                        self.assertTrue(set(finding["nets"]) & set(row["stage_left_open"]))
                else:
                    self.assertEqual((row["left_open"], row["first_findings"]), ([], []))
                    self.assertEqual(row["detail_findings_by_region"], {})
                for name_, regions in row["member_wire_by_region_um"].items():
                    self.assertIn(name_, row["member_routed"])
                    self.assertTrue(all(length > 0 for wire in regions.values() for length in wire.values()))


    def test_the_two_open_nets_are_the_array_bank_s_own_pins(self):
        record = json.loads((DEVICE / "array-members.json").read_text())
        row = record["stages"]["array-nthick"]
        alone = json.loads((DEVICE / "mim-exits-carrier.json").read_text())
        alone = alone["array_trial"]["stages"]["array-nthick"]["detailed"]
        self.assertEqual((row["stage_left_open"], row["stage_left_open_by_bank"]),
                         (["F1_256", "F3_256"], {"sw_bank_16": 2}))
        self.assertEqual(row["findings_by_type_and_layer"], {"Metal Spacing Metal2": 1, "Short Metal2": 3})
        # Both nets short the bank itself at the pin's west edge, as they do on the stage alone.
        places = sorted({(finding["nets"][0], finding["box_um"][0]) for finding in row["first_findings"]})
        self.assertEqual(places, [("F1_256", 1674.89), ("F3_256", 1679.89)])
        self.assertEqual(places, sorted({(finding["nets"][0], finding["box_um"][0])
                                         for finding in alone["first_findings"] if "256" in finding["nets"][0]}))
        self.assertTrue(all(finding["nets"] == ["F1_256"] or finding["nets"] == ["F3_256"]
                            for finding in row["first_findings"]))
        for finding in row["first_findings"]:
            self.assertEqual((finding["obstructions"], finding["layer"]), (0, "Metal2"))
            self.assertTrue(3226.0195 <= finding["box_um"][1] <= 3226.86)



class ArrayMemberRunReadback(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.work = root / "runs"
        self.lefs = root / "lefs"
        self.lefs.mkdir()
        self.parent = root / "parent.def"
        self.tech = root / "tech.lyt"
        self.stage = "array-nthick"
        self.folder = self.work / self.stage
        self.parent.write_text(write_section(EMPTY, "NETS", NETS).replace(
            "NETS ", "BLOCKAGES 0 ;\nEND BLOCKAGES\n\nNETS ", 1))
        abstract = self.lefs / members.ABSTRACT
        abstract.write_text("END LIBRARY\n")
        (self.lefs / members.BANK).write_text("MACRO dut_isofet_bank\n  SIZE 3 BY 3 ;\nEND dut_isofet_bank\n")
        self.array = self.lefs / "dut_array_nthick.lef"
        self.obstruction = "    RECT 0.9 1.0 1.0 2.0 ;\n"
        self.array.write_text(
            "MACRO dut_array_nthick\n  SIZE 3 BY 3 ;\n  PIN F1_256\n    PORT\n"
            "      LAYER Metal2 ;\n      RECT 1.0 1.0 2.0 2.0 ;\n    END\n  END F1_256\n"
            f"  OBS\n    LAYER Metal2 ;\n{self.obstruction}  END\nEND dut_array_nthick\n"
        )
        selector = self.lefs / "sw_bank_16.lef"
        selector.write_text(
            "MACRO sw_bank_16\n  SIZE 3 BY 3 ;\n  PIN F1_256\n    PORT\n"
            "      LAYER Metal2 ;\n      RECT 1.0 1.0 2.0 2.0 ;\n    END\n  END F1_256\nEND sw_bank_16\n"
        )
        parent_record = root / "parent.json"
        parent_record.write_text(json.dumps({
            "def_sha256": digest(self.parent), "gds_sha256": "0" * 64, "mim_lef_sha256": digest(abstract),
        }))
        self.enterContext(mock.patch.object(members, "PARENT", parent_record))
        self.enterContext(mock.patch.object(members, "FIXED", sum("+ FIXED " in entry for entry in NETS.values())))
        self.enterContext(mock.patch.object(members, "fixed_metal", return_value={}))
        record = json.loads((DEVICE / "array-members.json").read_text())
        self.enterContext(mock.patch.object(members.array_trial, "floorplan", return_value=record["floorplan_um"]))
        self.router = self.enterContext(mock.patch.object(members.subprocess, "run", side_effect=self.fake_route))

    @staticmethod
    def fake_route(command, *, stdout, stderr, check):
        output = next(Path(arg.split("=", 1)[1]) for arg in command if arg.startswith("CARRIER_OUTPUT="))
        (output / "routed.def").write_text((output / "input.def").read_text())
        (output / "detail.drc").touch()
        stdout.write(f"OpenROAD {BUILD}\nFinal congestion report:\n")
        for metal in range(1, 6):
            stdout.write(f"Metal{metal} 10 0 0.0% 0 / 0 / 0\n")
        stdout.write("TRIAL_DETAILED_ROUTED 0\n")
        return subprocess.CompletedProcess(command, 0)

    def test_readback_refuses_a_changed_array_obstruction(self):
        members.trial_stage(self.parent, self.stage, self.folder, self.lefs, self.tech)
        args = (self.parent, self.work, self.lefs, self.tech)
        record = members.record(*args, stages=[self.stage])
        original = self.array.read_text()
        self.array.write_text(original.replace(self.obstruction, ""))
        with self.assertRaisesRegex(ValueError, "array-nthick has different routing LEF digests"):
            members.record(*args, stages=[self.stage])
        with self.assertRaisesRegex(ValueError, "array-nthick has different routing LEF digests"):
            members.trial_stage(self.parent, self.stage, self.work / "array-nthick-again",
                                self.lefs, self.tech, after=self.folder)
        self.router.assert_called_once()
        self.array.write_text(original)
        metadata = json.loads((self.folder / "run.json").read_text())
        expected = {path.name: digest(path) for path in self.lefs.iterdir()}
        self.assertEqual(metadata["lef_sha256"], expected)
        self.assertEqual(record["lef_sha256"], expected)
        self.assertEqual(record["member_driver_sha256"], digest(FLOW / "array_members.py"))
        self.assertEqual(members.record(*args, stages=[self.stage]), record)
        retry = self.work / "array-nthick-again"
        members.trial_stage(self.parent, self.stage, retry, self.lefs, self.tech, after=self.folder)
        self.assertEqual(members.record(*args, stages=[self.stage])["chain"], [self.stage, retry.name])

    def test_record_requires_the_first_pass_of_every_requested_stage(self):
        members.trial_stage(self.parent, self.stage, self.folder, self.lefs, self.tech)
        args = (self.parent, self.work, self.lefs, self.tech)
        self.assertEqual(members.record(*args, stages=[self.stage])["chain"], [self.stage])
        with self.assertRaisesRegex(ValueError, "Missing first-pass run for array-pthick"):
            members.record(*args, stages=[self.stage, "array-pthick"])
        (self.work / "array-nnative-again").mkdir()
        with self.assertRaisesRegex(ValueError, "Missing first-pass run for array-nnative"):
            members.record(*args)

    def test_record_requires_lef_digests_from_the_run(self):
        members.trial_stage(self.parent, self.stage, self.folder, self.lefs, self.tech)
        metadata = self.folder / "run.json"
        settings = json.loads(metadata.read_text())
        lef_hashes = settings.pop("lef_sha256")
        settings.update(mim_lef_sha256=lef_hashes[members.ABSTRACT], bank_lef_sha256=lef_hashes[members.BANK])
        metadata.write_text(json.dumps(settings))
        with self.assertRaisesRegex(ValueError, "lacks routing LEF digests or exit status; rerun it"):
            members.record(self.parent, self.work, self.lefs, self.tech, stages=[self.stage])


@unittest.skipUnless(
    os.environ.get("ARRAY_MEMBERS_PARENT") and os.environ.get("CARRIER_LEFS") and os.environ.get("PDK_ROOT"),
    "needs the opened carrier, the opened LEFs and the PDK",
)
class ArrayMembersOnTheCarrier(unittest.TestCase):
    def test_the_committed_driver_prepares_the_inputs_the_runs_read(self):
        parent = Path(os.environ["ARRAY_MEMBERS_PARENT"])
        lefs = Path(os.environ["CARRIER_LEFS"])
        tech = Path(os.environ["PDK_ROOT"]) / "gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
        record = json.loads((DEVICE / "array-members.json").read_text())
        self.assertEqual(digest(parent / "candidate.def"), record["parent_def_sha256"])
        text = (parent / "candidate.def").read_text()
        family = members.members(section(text, "NETS"))
        self.assertEqual(family, tuple(record["members"]))
        start = members.ripped(text, family)
        self.assertEqual(sum("+ FIXED " in entry for entry in section(start, "NETS").values()),
                         record["fixed_nets"] - len(family))
        # With no member enable to open, this is the committed trial driver's own input.
        for stage in members.RULED:
            with self.subTest(stage=stage):
                self.assertEqual(members.router_input(text, stage, (), lefs, tech),
                                 router_input(text, stage, lefs, tech))
        first = record["chain"][0]
        subset, new = members.router_input(start, members.stage_of(first), family, lefs, tech)
        self.assertEqual(hashlib.sha256(subset.encode()).hexdigest(),
                         record["stages"]["array-nnative"]["router_input_sha256"])


if __name__ == "__main__":
    unittest.main()
