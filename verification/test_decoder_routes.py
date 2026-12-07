"""Check how the decoder's 90 routes are installed on the windowed carrier with the north dummy of MIM 452 cut back."""

import gzip
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "flow/shuttle-stream"))
import decoder_first  # noqa: E402
import decoder_routes as routes  # noqa: E402
from assemble import STACK, digest  # noqa: E402
from prepare_carrier import section, write_section  # noqa: E402
from trial_route import selected  # noqa: E402

FLOW = ROOT / "flow/shuttle-stream"
DEVICE = FLOW / "device-carrier"
RECORD = DEVICE / "decoder-routes-carrier.json"
MANIFEST = DEVICE / "decoder-routes.artifacts.json"
ARCHIVE = DEVICE / "decoder-routes.def.gz"
CONTROL = DEVICE / "decoder-uncut-control.json"
OPEN_AS_PLACED = ["member_enable[7]", "member_enable[8]", "member_enable[9]", "member_enable_b[7]"]
WINDOWED = json.loads((DEVICE / "isofet-windows.json").read_text())
TRIAL = json.loads((DEVICE / "decoder-first-trial.json").read_text())
PLACED = gzip.decompress((DEVICE / "input.def.gz").read_bytes()).decode()
# The outlines of the four Kelvin capacitor abstracts the carrier chain stages.
ABSTRACTS = (
    ("mim_452_kelvin", "286.800 BY 130.000"),
    ("mim_453_kelvin", "286.800 BY 130.000"),
    ("mim_454_kelvin", "1277.000 BY 1036.200"),
    ("mim_455_kelvin", "1280.800 BY 1040.000"),
)
# A stand-in for the windowed carrier's router input: two of the stage's nets, one
# net of each kind fixed before it, and one net of a stage after it.
PINS = {
    "member_enable_7": "( ctrl member_enable[7] ) ( sw_bank_02 member_enable[7] )",
    "bank_enable_3": "( ctrl bank_enable[3] ) ( sw_bank_05 bank_enable[3] )",
    "F1_401": "( sw_bank_25 F1_401 ) ( dut_isofet_bank F1_401 )",
    "F2_452": "( spec_452 top ) ( sw_bank_28 F2_452 )",
    "static_pad802_A": "( tie_pad802_A ZN ) ( pad802 A )",
}
FIXED = {
    "F2_452": "Metal3 ( 100 200 ) ( 300 * )",
    "static_pad802_A": "Metal2 ( 10 20 ) ( 30 20 )",
}
DRAWN = {
    "member_enable_7": "Metal2 ( 4000000 7000000 ) ( 4100000 * )\n"
    "      NEW Metal3 ( 4100000 7000000 ) ( * 7010000 )",
    "bank_enable_3": "Metal2 ( 3000000 7100000 ) ( 3100000 * )",
}
DECODER = ["member_enable_7", "bank_enable_3"]
OPEN = ["bank_enable_3"]
FINDING = (
    "violation type: Metal Spacing\n"
    "\tsrcs: net:bank_enable_3 net:F2_452\n"
    "\tbbox = (676.9000, 3411.6600) - (677.1800, 3411.8900) on Layer Metal2\n"
)
LOG = "\n".join(
    [
        "OpenROAD 26Q3-1510-g6cb3f2b704 ",
        "[INFO DRT-0195] Start 0th optimization iteration.",
        "[INFO DRT-0195] Start 1st optimization iteration.",
        "[INFO DRT-0199]   Number of violations = 1.",
        "Total         10562456         25746            0.24%            14 /  3 / 1128",
        "STAGE_DETAILED_ROUTED 1",
    ]
)
METAL_RULES = [f"R{n}" for n in range(52)]
ANTENNA_RULES = [f"ANT.f{n}" for n in range(24)]
DUMMY_RULES = [f"DM.f{n}" for n in range(15)]
REPORT = "<report-database><categories>{categories}</categories><items>{items}</items></report-database>"


def report(path, rules, items=()):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(REPORT.format(
        categories="".join(f"<category><name>{rule}</name></category>" for rule in rules),
        items="".join(f"<item><category>{rule}</category></item>" for rule in items)))


def net(name, geometry=None, kind="FIXED"):
    return f"{name} {PINS[name]} + USE SIGNAL" + (f"\n      + {kind} {geometry}" if geometry else "")


def stage(drawn=None):
    """The stage's input: the two decoder nets, drawn with `drawn` or unrouted, and the nets fixed before it."""
    drawn = drawn or {}
    return {
        "member_enable_7": net("member_enable_7", drawn.get("member_enable_7"), "ROUTED"),
        "bank_enable_3": net("bank_enable_3", drawn.get("bank_enable_3"), "ROUTED"),
        "F2_452": net("F2_452", FIXED["F2_452"]),
        "static_pad802_A": net("static_pad802_A", FIXED["static_pad802_A"]),
    }


def definition(nets, control="( 3200000 3800000 )", blockages=3):
    """A DEF holding `nets`, with a component `ctrl` at `control` and `blockages` keepouts, the last
    two of them the north keepouts of `spec_452` as the placement carries them."""
    keepouts = (
        "   - LAYER Metal2\n      RECT ( 0 0 ) ( 200 200 ) ;\n"
        "   - LAYER Metal2\n      RECT ( 3570000 7331600 ) ( 4151600 7415600 ) ;\n"
        "   - LAYER Metal3\n      RECT ( 3575600 7329600 ) ( 4151600 7415600 ) ;\n"
    )
    text = (
        "VERSION 5.8 ;\nUNITS DISTANCE MICRONS 2000 ;\n"
        "COMPONENTS 2 ;\n"
        f"    - ctrl cryo_char_ctrl + FIXED {control} N ;\n"
        "    - spec_452 mim_452_kelvin + FIXED ( 3574000 7151600 ) N ;\nEND COMPONENTS\n"
        f"BLOCKAGES {blockages} ;\n{keepouts if blockages == 3 else '   - LAYER Metal2\n      RECT ( 0 0 ) ( 200 200 ) ;\n'}"
        "END BLOCKAGES\n"
        "SPECIALNETS 1 ;\n    - VDD\n      + ROUTED Metal4 8000 + SHAPE STRIPE ( 0 0 ) ( 2000 * ) ;\n"
        "END SPECIALNETS\n"
        "NETS 1 ;\n    - placeholder ( a b ) + USE SIGNAL ;\nEND NETS\nEND DESIGN\n"
    )
    return write_section(text, "NETS", nets)


def cut(text):
    """The keepouts of `spec_452` as the cut moves them, on the stand-in DEF."""
    return text.replace("( 4151600 7415600 )", "( 4151600 7411600 )")


def run_folder(root, name, subset, routed, findings=b"", log=LOG):
    """One pass of the route script: its snapshot, routed DEF, report, log and checksums."""
    out = root / name
    out.mkdir()
    findings = findings.encode() if isinstance(findings, str) else findings
    (out / "input.def").write_text(subset)
    (out / "routed.def").write_text(routed)
    (out / "detail.drc").write_bytes(findings)
    (out / "route.log").write_text(log + "\n")
    (out / "run.sha256").write_text("".join(
        f"{hashlib.sha256(data).hexdigest()}  {file}\n"
        for file, data in (("input.def", subset.encode()), ("routed.def", routed.encode()), ("detail.drc", findings))
    ))
    return out


def second_output(drawn=None):
    """The second pass's routed DEF: the net the first pass closed as it fixed it, and the net it
    left open drawn with `drawn`."""
    return definition(stage({} if drawn is None else drawn)
                      | {"member_enable_7": net("member_enable_7", DRAWN["member_enable_7"])})


def cut_input():
    """The cut DEF of the stand-in and the router input prepared from it: the two decoder nets
    unrouted and the nets fixed before them."""
    text = cut(definition(stage()))
    return text, write_section(text, "NETS", selected(section(text, "NETS"), routes.STAGE))


def first_pass(root, given=None, routed=None, findings=FINDING):
    """The first pass on the stand-in: it closes one decoder net and names the other in a finding.

    Returns the cut DEF, the input prepared from it and the pass's run folder."""
    text, subset = cut_input()
    subset = given or subset
    return text, subset, run_folder(root, "pass-1", subset, routed or definition(stage(DRAWN)), findings)


class RouterOutput(unittest.TestCase):
    def test_the_stage_takes_the_open_decoder_nets_and_every_net_fixed_before_it(self):
        carried = selected(section(definition(stage()), "NETS"), routes.STAGE)
        self.assertEqual(sorted(carried), ["F2_452", "bank_enable_3", "member_enable_7", "static_pad802_A"])
        self.assertEqual(sorted(name for name, entry in carried.items() if "+ FIXED " not in entry), sorted(DECODER))
        later = definition(stage() | {"F1_401": net("F1_401")})
        self.assertEqual(selected(section(later, "NETS"), routes.STAGE), carried)

    def test_every_routed_net_is_fixed_and_the_fixed_nets_stand_still(self):
        subset, output = definition(stage()), definition(stage(DRAWN))
        nets = section(subset, "NETS")
        before = dict(nets)
        self.assertEqual(routes.install(nets, section(output, "NETS")), sorted(DECODER))
        fixed = {n: e.replace(" + ROUTED ", " + FIXED ", 1) if n in DRAWN else e
                 for n, e in section(output, "NETS").items()}
        self.assertEqual(nets, fixed)
        self.assertEqual({n for n in nets if nets[n] != before[n]}, set(DRAWN))

    def test_a_missing_open_or_moved_net_is_refused(self):
        subset = definition(stage())
        output = section(definition(stage(DRAWN)), "NETS")
        missing = dict(output)
        del missing["bank_enable_3"]
        with self.assertRaisesRegex(ValueError, "differs from the selected"):
            routes.install(section(subset, "NETS"), missing)
        with self.assertRaisesRegex(ValueError, "No route on member_enable_7"):
            routes.install(section(subset, "NETS"), output | {"member_enable_7": net("member_enable_7")})
        released = dict(output)
        released["F2_452"] = net("F2_452", FIXED["F2_452"], "ROUTED")
        with self.assertRaisesRegex(ValueError, "Router released an existing route on F2_452"):
            routes.install(section(subset, "NETS"), released)
        moved = dict(output)
        moved["static_pad802_A"] = net("static_pad802_A", FIXED["static_pad802_A"].replace("( 30 20 )", "( 32 20 )"))
        with self.assertRaisesRegex(ValueError, "Router changed fixed geometry on static_pad802_A"):
            routes.install(section(subset, "NETS"), moved)
        rewired = dict(output)
        rewired["bank_enable_3"] = net("bank_enable_3", DRAWN["bank_enable_3"], "ROUTED").replace(
            "sw_bank_05", "sw_bank_06")
        with self.assertRaisesRegex(ValueError, "Router changed the terminals or use of bank_enable_3"):
            routes.install(section(subset, "NETS"), rewired)

    def test_a_pass_is_read_as_the_committed_driver_reads_it_and_names_what_it_was_given(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            text, subset, out = first_pass(root)
            row, nets = routes.read_pass(text, out, subset, DECODER, 2)
            self.assertEqual(
                (row["nets"], row["fixed_nets_before"], row["routed"], row["left_open"]),
                (2, 2, ["member_enable_7"], OPEN),
            )
            self.assertEqual((row["router_drc_findings"], row["findings_by_type_and_layer"]),
                             (1, {"Metal Spacing Metal2": 1}))
            self.assertEqual(
                (row["openroad"], row["detailed_route_iterations"],
                 row["global_route_overflow_h_v_total"], row["threads"]),
                ("26Q3-1510-g6cb3f2b704", 1, [14, 3, 1128], 2),
            )
            self.assertEqual((row["router_input_sha256"], row["first_findings"][0]["nets"]),
                             (digest(out / "input.def"), sorted([*OPEN, "F2_452"])))
            # The net the finding names is left as it was; the other carries its route fixed.
            self.assertEqual(nets["bank_enable_3"], section(text, "NETS")["bank_enable_3"])
            self.assertEqual(nets["member_enable_7"], net("member_enable_7", DRAWN["member_enable_7"]))
            # A pass with no finding to report has no overflow line to keep either.
            quiet = run_folder(root, "quiet", subset, definition(stage(DRAWN)), log=LOG.split("\nTotal")[0])
            row, _ = routes.read_pass(text, quiet, subset, DECODER, 2)
            self.assertEqual((row["left_open"], row["router_drc_findings"]), ([], 0))
            self.assertNotIn("global_route_overflow_h_v_total", row)

    def test_the_run_refuses_a_dropped_blockage_a_moved_cell_another_input_and_an_unfinished_run(self):
        text, subset = cut_input()
        for routed, why in (
            (definition(stage(DRAWN), blockages=2), "dropped a blockage"),
            (definition(stage(DRAWN), control="( 3200000 3800002 )"), "changed the placement"),
        ):
            with self.subTest(why=why), tempfile.TemporaryDirectory() as directory:
                out = run_folder(Path(directory), "pass-1", subset, routed)
                with self.assertRaisesRegex(ValueError, why):
                    routes.read_pass(text, out, subset, DECODER, 2)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, _, out = first_pass(root, given=subset.replace("( 300 * )", "( 302 * )"))
            with self.assertRaisesRegex(ValueError, "input prepared"):
                routes.read_pass(text, out, subset, DECODER, 2)
            out = run_folder(root, "pass-2", subset, definition(stage(DRAWN)))
            sums = (out / "run.sha256").read_text()
            (out / "run.sha256").write_text(sums.replace("input.def", "input.gds"))
            with self.assertRaisesRegex(ValueError, "run.sha256"):
                routes.read_pass(text, out, subset, DECODER, 2)
            (out / "run.sha256").unlink()
            with self.assertRaisesRegex(ValueError, "run.sha256"):
                routes.read_pass(text, out, subset, DECODER, 2)

    def test_the_archive_takes_each_net_from_the_pass_that_closed_it(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            text, subset, one = first_pass(root)
            row, nets = routes.read_pass(text, one, subset, DECODER, 2)
            after = write_section(text, "NETS", nets)
            # The second pass draws the net the first left open on another path.
            redrawn = DRAWN | {"bank_enable_3": "Metal2 ( 3000000 7100000 ) ( 3200000 * )"}
            two = run_folder(root, "pass-2", after,
                             second_output({"bank_enable_3": redrawn["bank_enable_3"]}), findings=b"")
            row2, nets2 = routes.read_pass(after, two, after, OPEN, 2)
            self.assertEqual((row2["routed"], row2["left_open"], row2["router_drc_findings"]), (OPEN, [], 0))
            block = routes.archive([one, two], [row, row2])
            drawn = {name: entry for name, entry in section(block, "NETS").items() if name in DECODER}
            # The first pass's route stands for the net it closed, and every decoder net is the router's.
            self.assertEqual(drawn["member_enable_7"], section(definition(stage(DRAWN)), "NETS")["member_enable_7"])
            self.assertEqual(drawn["bank_enable_3"], section(definition(stage(redrawn)), "NETS")["bank_enable_3"])
            fixed = section(cut(text), "NETS")
            routes.install(fixed, section(block, "NETS"))
            self.assertEqual(write_section(cut(text), "NETS", fixed), write_section(after, "NETS", nets2))


class Route(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.root = Path(self.scratch.name)
        (self.root / "parent.def").write_text("DESIGN chip_top ;\n")
        self.text, self.subset, one = first_pass(self.root)
        self.row, self.nets = routes.read_pass(self.text, one, self.subset, DECODER, 2)
        self.after = write_section(self.text, "NETS", self.nets)
        two = run_folder(self.root, "pass-2", self.after, second_output({"bank_enable_3": DRAWN["bank_enable_3"]}),
                         findings=b"")
        self.row2, self.nets2 = routes.read_pass(self.after, two, self.after, OPEN, 2)
        self.runs = [(self.row, self.nets, one), (self.row2, self.nets2, two)]
        self.patches = [
            mock.patch.object(routes, "check_parent"),
            mock.patch.object(routes, "cut_definition", return_value=(self.text, routes.CUT)),
            mock.patch.object(routes, "NETS", len(DECODER)),
        ]

    def tearDown(self):
        self.scratch.cleanup()

    def route(self, out, passes, why=None):
        """`route` on the stand-in with `passes` as what each pass read back, from `(row, nets, run)`.

        Each pass's folder under `out` holds the routed DEF and the report of its run."""
        for number, (row, _, run) in enumerate(passes, 1):
            (out / f"pass-{number}").mkdir(parents=True)
            for name in ("routed.def", "detail.drc"):
                (out / f"pass-{number}" / name).write_bytes((run / name).read_bytes())
            row["routed_def_sha256"], row["detail_drc_sha256"] = (
                digest(out / f"pass-{number}" / name) for name in ("routed.def", "detail.drc"))
        with self.patches[0], self.patches[1], self.patches[2], mock.patch.object(
                routes, "run_pass", side_effect=[(row, nets) for row, nets, _ in passes]) as run:
            if why:
                with self.assertRaisesRegex(ValueError, why):
                    routes.route(self.root / "parent.def", self.root, self.root, out)
            else:
                return routes.route(self.root / "parent.def", self.root, self.root, out), run

    def test_route_saves_what_the_passes_closed_and_what_each_was_given(self):
        out = self.root / "stage"
        result, run = self.route(out, self.runs)
        self.assertEqual([call.args[1] for call in run.call_args_list], [out / "pass-1", out / "pass-2"])
        self.assertEqual((result["routed_nets"], result["fixed_nets_kept"], result["router_drc_findings"]), (2, 2, 0))
        self.assertEqual((result["blockages"], result["openroad"], result["threads"]), (3, "26Q3-1510-g6cb3f2b704", 2))
        self.assertEqual((result["cut_keepouts_um"], result["route_script_sha256"]), (routes.CUT, digest(routes.SCRIPT)))
        self.assertEqual([(p["pass"], p["closed"], p["left_open"]) for p in result["passes"]], [(1, 1, OPEN), (2, 1, [])])
        self.assertNotIn("routed", result["passes"][0])
        self.assertEqual((result["routing_layers"], result["vias"]), (["Metal2", "Metal3"], []))
        self.assertEqual(json.loads((out / routes.ROUTE).read_text()), result)
        self.assertEqual(result["routes_sha256"], digest(out / routes.ARCHIVE))
        with gzip.open(out / routes.ARCHIVE, "rt") as f:
            block = section(f.read(), "NETS")
        # Each decoder net is as the pass that closed it drew it, and the archive's routes fix
        # the same nets the passes fixed.
        self.assertTrue(all(" + ROUTED " in block[name] for name in DECODER))
        fixed = section(cut(self.text), "NETS")
        routes.install(fixed, block)
        self.assertEqual(write_section(cut(self.text), "NETS", fixed), write_section(self.after, "NETS", self.nets2))
        with self.patches[0], self.patches[1], self.patches[2], \
                self.assertRaisesRegex(ValueError, "fresh stage directory"):
            routes.route(self.root / "parent.def", self.root, self.root, out)
        # A first pass that closes every net needs no second.
        whole = run_folder(self.root, "whole", self.subset, definition(stage(DRAWN)), findings=b"")
        row, nets = routes.read_pass(self.text, whole, self.subset, DECODER, 2)
        result, run = self.route(self.root / "one-pass", [(row, nets, whole)])
        self.assertEqual((run.call_count, len(result["passes"])), (1, 1))

    def test_route_refuses_a_last_pass_that_leaves_a_decoder_net(self):
        none = self.row | {"routed": [], "left_open": DECODER, "router_drc_findings": 2}
        for number, (second, why) in enumerate((
            ((none, section(self.text, "NETS"), self.runs[0][2]), "A pass closed no decoder net"),
            ((self.row2 | {"left_open": OPEN, "router_drc_findings": 1}, self.nets2, self.runs[1][2]),
             "left 1 decoder nets open with 1 router findings"),
            ((self.row2 | {"router_drc_findings": 1}, self.nets2, self.runs[1][2]),
             "left 0 decoder nets open with 1 router findings"),
            ((self.row2 | {"openroad": "26Q4-1-g000000000"}, self.nets2, self.runs[1][2]),
             "more than one OpenROAD build"),
        )):
            with self.subTest(why=why):
                out = self.root / f"refused-{number}"
                self.route(out, [(self.row, self.nets, self.runs[0][2]), second], why)
                self.assertFalse((out / routes.ROUTE).exists(), "nothing is saved")
                self.assertFalse((out / routes.ARCHIVE).exists(), "nothing is saved")


class Control(unittest.TestCase):
    def test_the_control_is_the_trial_drivers_stage_on_the_parent_as_placed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            parent = root / "parent.def"
            parent.write_text("DESIGN chip_top ;\n")
            out = root / "control"
            output = root / "control.json"

            def ran(state, stage, folder, following, lefs, tech, threads, iterations):
                folder.mkdir(exist_ok=True)
                (folder / "detail.drc").write_text(FINDING.replace("net:F2_452", "inst:spec_452") + FINDING)
                (folder / "routed.def").write_text("routed")
                self.assertEqual((state, stage, threads, iterations), (parent, "decoder", 2, 64))
            row = {"stage": "decoder", "nets": 90, "left_open": OPEN_AS_PLACED, "router_drc_findings": 16}
            with mock.patch.object(routes, "check_parent") as checked, \
                    mock.patch.object(routes.decoder_first, "run_stage", side_effect=ran) as run, \
                    mock.patch.object(routes.decoder_first, "read_stage", return_value=(row, "")) as read:
                found = routes.control(parent, root, root, out, output)
            checked.assert_called_once_with(parent, record=routes.WINDOWED)
            self.assertEqual(run.call_args.args[2], out)
            self.assertEqual((read.call_args.args[0], read.call_args.args[2]), (parent.read_text(), out))
            self.assertEqual(found, {
                "schema": routes.CONTROL_SCHEMA, **row,
                "parent_def_sha256": digest(parent), "parent_gds_sha256": WINDOWED["gds_sha256"],
                "router_image": routes.IMAGE,
                "driver_sha256": digest(routes.HERE / "trial_route.py"),
                "route_script_sha256": digest(routes.DEVICE / "trial-route.tcl"),
                "order_driver_sha256": digest(routes.HERE / "decoder_first.py"),
                "order_script_sha256": digest(routes.decoder_first.SCRIPT),
                "detail_drc_sha256": digest(out / "detail.drc"), "routed_def_sha256": digest(out / "routed.def"),
                "through_spec_452": ["bank_enable_3"],
            })
            self.assertEqual(json.loads(output.read_text()), found)
            with mock.patch.object(routes, "check_parent"), \
                    self.assertRaisesRegex(ValueError, "fresh directory"):
                routes.control(parent, root, root, out, output)

    def test_the_control_without_the_cut_leaves_four_nets_open(self):
        control = json.loads(CONTROL.read_text())
        self.assertEqual(control["schema"], routes.CONTROL_SCHEMA)
        self.assertEqual((control["parent_def_sha256"], control["parent_gds_sha256"]),
                         (WINDOWED["def_sha256"], WINDOWED["gds_sha256"]))
        self.assertEqual((control["nets"], control["fixed_nets_before"]), (90, 492))
        self.assertEqual(control["left_open"], OPEN_AS_PLACED)
        self.assertEqual((control["router_drc_findings"], control["findings_by_type_and_layer"]), (16, {"Short Metal2": 16}))
        self.assertEqual(control["through_spec_452"], OPEN_AS_PLACED)
        self.assertEqual((control["threads"], control["iteration_limit"], control["router_image"]),
                         (2, 64, routes.IMAGE))
        self.assertEqual(
            (control["driver_sha256"], control["route_script_sha256"], control["order_driver_sha256"],
             control["order_script_sha256"]),
            (digest(routes.HERE / "trial_route.py"), digest(routes.DEVICE / "trial-route.tcl"),
             digest(routes.HERE / "decoder_first.py"), digest(routes.decoder_first.SCRIPT)),
        )
        # Every decoder net either closed or was left open, and none of the routes is the stage's.
        with gzip.open(ARCHIVE, "rt") as f:
            drawn = {name for name, entry in section(f.read(), "NETS").items() if " + ROUTED " in entry}
        self.assertEqual(set(control["routed"]) | set(control["left_open"]), drawn)
        stage = json.loads(RECORD.read_text())["route"]["passes"][0]
        self.assertNotEqual(control["router_input_sha256"], stage["router_input_sha256"])


class Cut(unittest.TestCase):
    def lefs(self, here):
        """A LEF folder holding the Kelvin capacitor abstracts' outlines alone."""
        (here / "lef").mkdir()
        (here / "lef" / "mim.lef").write_text(
            "".join(f"MACRO {name}\n  ORIGIN 0 0 ;\n  SIZE {size} ;\nEND {name}\n" for name, size in ABSTRACTS)
        )
        return here / "lef"

    def test_the_cut_is_the_one_the_decoder_trial_recorded(self):
        with tempfile.TemporaryDirectory() as directory:
            lefs = self.lefs(Path(directory))
            text, found = routes.cut_definition(PLACED, lefs)
            self.assertEqual(found, routes.CUT)
            self.assertEqual(found, TRIAL["mim_452_cut_um"]["decoder-mim-452-cut"])
            self.assertEqual(text, decoder_first.mim_452_cut(PLACED, lefs)[0])
            with mock.patch.object(routes, "CUT", {"Metal2": []}):
                with self.assertRaisesRegex(ValueError, "not the ones the decoder trial cut"):
                    routes.cut_definition(PLACED, lefs)


def specimen(root, reach=True, twice=False):
    """A stand-in for the carrier's MIM 452, its fill cell and their dummy Metal2 and Metal3.

    Returns the stream. The dummy reaches the fill cell's north outline when `reach`
    is set, and the fill cell is placed twice in the specimen when `twice` is."""
    import klayout.db as db
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell("chip_top")
    mim = layout.create_cell(routes.SPECIMEN)
    fill = layout.create_cell(routes.FILL)
    device = layout.create_cell("cryo_mim_40")
    device.shapes(layout.layer(43, 0)).insert(db.Box(-50000, -60000, 50000, 60000))
    m2, m3 = layout.layer(36, routes.DUMMY), layout.layer(42, routes.DUMMY)
    edge = 65000 if reach else 63000
    fill.shapes(m2).insert(db.Box(-55400, 61000, 231400, edge))
    fill.shapes(m2).insert(db.Box(-55400, 10000, 231400, 40000))
    for n in range(64):
        fill.shapes(m3).insert(db.Box(-52600 + 4000 * n, 62000, -49600 + 4000 * n, edge))
    fill.shapes(m3).insert(db.Box(-52600, 0, 231400, 5000))
    fill.shapes(m3).insert(db.Box(210000, 20000, 210300, edge))
    fill.shapes(layout.layer(46, routes.DUMMY)).insert(db.Box(-55400, -65000, 231400, 65000))
    fill.insert(db.CellInstArray(device.cell_index(), db.Trans()))
    mim.insert(db.CellInstArray(fill.cell_index(), db.Trans()))
    if twice:
        mim.insert(db.CellInstArray(fill.cell_index(), db.Trans(1000, 0)))
    top.insert(db.CellInstArray(mim.cell_index(), db.Trans(1842400, 3640800)))
    path = root / f"specimen-{reach}-{twice}.gds"
    layout.write(str(path))
    return routes.stream(path)


class DummyCut(unittest.TestCase):
    def test_cuts_two_micrometres_from_the_north_dummy_and_nothing_else(self):
        import klayout.db as db
        with tempfile.TemporaryDirectory() as directory:
            layout = specimen(Path(directory))
            before, after, to_fill = routes.cut_dummy(layout)
            self.assertEqual(str(to_fill), "r0 1842400,3640800")
            # The band below the north outline, and with Metal3 the tile column too narrow to stay.
            band, column = db.Box(-55400, 63000, 231400, 65000), db.Box(210000, 20000, 210300, 65000)
            self.assertEqual(
                {name: int((before[name] - after[name]).area()) for name in routes.LAYERS},
                {"Metal2": band.area(), "Metal3": 64 * 3000 * band.height() + column.area()},
            )
            for name in routes.LAYERS:
                self.assertTrue((after[name] & db.Region(band)).is_empty(), name)
                self.assertTrue(((before[name] - after[name]) - db.Region(band) - db.Region(column)).is_empty(), name)
                self.assertTrue((db.Region(column) & after["Metal3"]).is_empty())
                self.assertEqual(after[name].bbox().top, 63000, name)
                saved = db.Region(layout.cell(routes.FILL).shapes(layout.layer(routes.LAYERS[name], routes.DUMMY)))
                self.assertTrue((saved ^ after[name]).is_empty(), name)
            # The tiles the band cut become 3 × 1 µm pieces, wider than the floor `sturdy` keeps.
            slivers = [p for p in after["Metal3"].each() if p.bbox().top == 63000]
            self.assertEqual(len(slivers), 64)
            # The Metal4 dummy is not the cut's to take.
            self.assertEqual(int(db.Region(layout.cell(routes.FILL).shapes(layout.layer(46, routes.DUMMY))).area()),
                             286800 * 130000)

    def test_refuses_a_fill_cell_away_from_the_outline_or_placed_twice(self):
        import klayout.db as db
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaisesRegex(ValueError, "does not reach the north outline"):
                routes.cut_dummy(specimen(root, reach=False))
            with self.assertRaisesRegex(ValueError, "not each placed once"):
                routes.cut_dummy(specimen(root, twice=True))
            empty = db.Layout()
            empty.create_cell("chip_top")
            (root / "empty.gds").write_bytes(b"")
            empty.write(str(root / "empty.gds"))
            with self.assertRaisesRegex(ValueError, "not each placed once"):
                routes.cut_dummy(routes.stream(root / "empty.gds"))

    def test_changed_refuses_metal_removed_from_the_carrier(self):
        import klayout.db as db
        old = db.Region(db.Box(0, 0, 100, 100))
        self.assertEqual(routes.changed("Metal2", old, old + db.Region(db.Box(200, 0, 300, 100))), (10000, 0))
        self.assertEqual(routes.changed("Via1", db.Region(), db.Region()), (0, 0))
        with self.assertRaisesRegex(ValueError, "The stage removed Metal3 from the carrier"):
            routes.changed("Metal3", old, db.Region(db.Box(50, 0, 150, 100)))


class StreamTests(unittest.TestCase):
    def test_installs_added_route_metal_and_keeps_every_untouched_layer_as_it_was(self):
        import klayout.db as db
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            layout = db.Layout()
            layout.dbu = 0.001
            top = layout.create_cell("chip_top")
            # Two overlapping boxes on each of two layers: the parent's masks in DEF units.
            before = {"Metal2": db.Region(db.Box(0, 0, 200, 200)) + db.Region(db.Box(100, 100, 600, 600)),
                      "Via2": db.Region(db.Box(200, 200, 400, 400)) + db.Region(db.Box(300, 300, 700, 700))}
            after = {layer: region.dup() for layer, region in before.items()}
            after["Metal2"] += db.Region(db.Box(800, 0, 1000, 280))
            for layer, region in before.items():
                top.shapes(layout.layer(STACK[layer], 0)).insert(region.transformed(db.ICplxTrans(0.5)))
            parent = root / "parent.gds"
            layout.write(str(parent))
            reopened = routes.stream(parent)
            rewritten = {layer for layer in after if not (
                routes.on_stream_grid(layer, before[layer])
                ^ routes.on_stream_grid(layer, after[layer])).is_empty()}
            self.assertEqual(rewritten, {"Metal2"})
            added, removed = routes.carrier_repair.install(
                reopened, before, after, root / "out.gds", routes.changed, lambda layer: layer in rewritten)
            self.assertEqual((added, removed), ({"Metal2": 100 * 140, "Via2": 0}, {"Metal2": 0, "Via2": 0}))
            saved = routes.stream(root / "out.gds")
            for layer, region in after.items():
                self.assertTrue((db.Region(saved.top_cell().shapes(saved.layer(STACK[layer], 0)))
                                 ^ region.transformed(db.ICplxTrans(0.5))).is_empty(), layer)
            # The untouched layer keeps the parent's two boxes, unmerged.
            self.assertEqual(saved.top_cell().shapes(saved.layer(STACK["Via2"], 0)).size(), 2)
            with self.assertRaisesRegex(ValueError, "The stage removed Metal2 from the carrier"):
                routes.carrier_repair.install(
                    reopened, before, before | {"Metal2": db.Region(db.Box(800, 0, 1000, 280))}, root / "cut.gds",
                    routes.changed, lambda layer: layer in rewritten)
            self.assertFalse((root / "cut.gds").exists())


def replay(root):
    """A replay directory whose every result names its two small stand-in streams."""
    out = Path(tempfile.mkdtemp(dir=root))
    (out / "candidate.gds").write_bytes(b"routed")
    (out / "candidate.def").write_bytes(b"routed def")
    (root / "parent.gds").write_bytes(b"parent")
    new, old = digest(out / "candidate.gds"), digest(root / "parent.gds")
    archive = out / routes.ARCHIVE
    archive.write_bytes(b"routes")
    built = {"parent_gds_sha256": old, "gds_sha256": new, "parent_def_sha256": "1" * 64,
             "def_sha256": digest(out / "candidate.def"), "routes_sha256": digest(archive),
             "total_fixed_nets": 582, "total_signal_nets": 1638}
    passes = []
    for number, closed in ((1, 89), (2, 1)):
        folder = out / f"pass-{number}"
        folder.mkdir()
        (folder / "routed.def").write_bytes(f"routed {number}".encode())
        (folder / "detail.drc").write_bytes(b"")
        passes.append({"pass": number, "closed": closed, "left_open": ["member_enable[11]"] if number == 1 else [],
                       "router_drc_findings": 1 if number == 1 else 0,
                       "routed_def_sha256": digest(folder / "routed.def"),
                       "detail_drc_sha256": digest(folder / "detail.drc")})
    run = {"routes_sha256": digest(archive), "route_script_sha256": digest(routes.SCRIPT), "passes": passes}
    files = {
        routes.BUILD: built,
        "interfaces.json": {"gds_sha256": new, "signal_nets_physically_connected": 582},
        "antenna-read.json": {"gds_sha256": new, "markers": {}, "locations": []},
        routes.ROUTE: run,
    }
    for name, content in files.items():
        (out / name).write_text(json.dumps(content))
    report(out / "parent/antenna.lyrdb", ANTENNA_RULES)
    report(out / "parent/dummy.lyrdb", DUMMY_RULES)
    report(out / "antenna.lyrdb", ANTENNA_RULES)
    report(out / "dummy.lyrdb", DUMMY_RULES)
    report(out / "metal-via.lyrdb", METAL_RULES)
    return out


class RecordTests(unittest.TestCase):
    def record(self, root, tune=None, **changes):
        return self.read(replay(root), tune, **changes)

    def read(self, out, tune=None, **changes):
        root = out.parent
        if tune is not None:
            tune(out)
        for name, value in changes.items():
            (out / name).write_text(json.dumps(value))
        return routes.record(
            out, out / "interfaces.json", out / "metal-via.lyrdb", out / "antenna.lyrdb",
            out / "antenna-read.json", root / "parent.gds", out / "parent/antenna.lyrdb",
            out / "dummy.lyrdb", out / "parent/dummy.lyrdb", "KLayout 0.30.12", "gf180mcuD")

    def test_keeps_the_decks_and_the_passes(self):
        with tempfile.TemporaryDirectory() as directory:
            out = replay(Path(directory))
            found = self.read(out)
            self.assertEqual(found["schema"], routes.SCHEMA)
            self.assertEqual(found["route"]["driver_sha256"], digest(routes.HERE / "decoder_routes.py"))
            self.assertEqual([p["closed"] for p in found["route"]["passes"]], [89, 1])
            native = found["native_drc"]
            self.assertEqual((native["version"], native["pdk"], native["variant"], native["mode"]),
                             ("KLayout 0.30.12", "gf180mcuD", "D", "deep"))
            self.assertEqual(native["decks"], [*routes.DECKS, "antenna", *routes.DUMMY_DECKS])
            self.assertEqual((native["metal_and_via"]["markers"], native["antenna"]["routed"]["markers"]), ({}, {}))
            self.assertEqual(native["antenna"]["routed"]["nets"], {})
            self.assertEqual(native["antenna"]["parent"]["markers"],
                             WINDOWED["native_drc"]["antenna"]["repaired"]["markers"])
            self.assertEqual((native["dummy_metal"]["routed"]["categories"],
                             native["dummy_metal"]["routed"]["markers"]), (15, {}))
            self.assertEqual(found["physical_interfaces"]["signal_nets_physically_connected"], 582)
            for key, value in json.loads((out / routes.BUILD).read_text()).items():
                self.assertEqual(found[key], value, key)

    def test_refuses_a_result_which_describes_another_stream_or_an_unconnected_net(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            out = replay(root)
            built = json.loads((out / routes.BUILD).read_text())
            interfaces = {"gds_sha256": built["gds_sha256"], "signal_nets_physically_connected": 582}
            self.assertEqual(self.read(out)["physical_interfaces"], interfaces)
            with self.assertRaisesRegex(ValueError, "does not hold the streams of its build record"):
                self.record(root, lambda out: (out / "candidate.gds").write_bytes(b"another stream"))
            with self.assertRaisesRegex(ValueError, "connects 581 of the 582 fixed nets"):
                self.record(root, **{"interfaces.json": interfaces | {"signal_nets_physically_connected": 581}})
            with self.assertRaisesRegex(ValueError, "probe describes another stream"):
                self.record(root, **{"interfaces.json": interfaces | {"gds_sha256": "0" * 64}})
            with self.assertRaisesRegex(ValueError, "does not hold the routes of its record"):
                self.record(root, lambda out: (out / routes.ARCHIVE).write_bytes(b"other routes"))
            with self.assertRaisesRegex(ValueError, "pass 2 is not the one its row read"):
                self.record(root, lambda out: (out / "pass-2" / "routed.def").write_bytes(b"another run"))

    def test_keeps_the_antenna_markers_with_the_nets_under_each_rule(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marked = lambda out: report(  # noqa: E731
                out / "antenna.lyrdb", ANTENNA_RULES, ["ANT.16_i_ANT.4", "ANT.16_i_ANT.6"])
            # A deck the reader has not read names no net, and is refused.
            with self.assertRaisesRegex(ValueError, "antenna reader describes"):
                self.record(root, marked)
            def reading(out):
                (out / "antenna-read.json").write_text(json.dumps({
                    "gds_sha256": digest(out / "candidate.gds"),
                    "markers": {"ANT.16_i_ANT.4": 1, "ANT.16_i_ANT.6": 1},
                    "locations": [{"rule": "ANT.16_i_ANT.4", "nets": ["bank_enable[17]"], "layer": "Metal3"},
                                  {"rule": "ANT.16_i_ANT.6", "nets": ["bank_enable[60]"], "layer": "Metal5"},
                                  {"rule": "ANT.16_i_ANT.6", "nets": [], "layer": "Metal5"}]}))
            found = self.record(root, lambda out: (marked(out), reading(out)))
            self.assertEqual(found["native_drc"]["antenna"]["routed"]["markers"], {"ANT.16_i_ANT.4": 1, "ANT.16_i_ANT.6": 1})
            self.assertEqual(found["native_drc"]["antenna"]["routed"]["nets"],
                             {"ANT.16_i_ANT.4": ["bank_enable[17]"], "ANT.16_i_ANT.6": ["bank_enable[60]"]})

    def test_refuses_a_marker_on_the_metal_via_or_dummy_decks(self):
        for name, rules, marker, message in (
            ("metal-via", METAL_RULES, "M4.2a", r"The native metal and via decks report \{'M4.2a': 1\}"),
            ("dummy", DUMMY_RULES, "DM4.3", r"The native dummy metal deck reports \{'DM4.3': 1\}"),
        ):
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                with self.assertRaisesRegex(ValueError, message):
                    self.record(root, lambda out, name=name, rules=rules, marker=marker: report(
                        out / f"{name}.lyrdb", rules, [marker]))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaisesRegex(ValueError, "The parent's antenna deck no longer reports"):
                self.record(root, lambda out: report(out / "parent/antenna.lyrdb", ANTENNA_RULES, ["ANT.f3"]))
            with self.assertRaisesRegex(ValueError, "Expected the 15-rule dummy metal deck on both streams"):
                self.record(root, lambda out: report(out / "parent/dummy.lyrdb", DUMMY_RULES[:14]))
            with self.assertRaisesRegex(ValueError, "24-rule antenna deck on both streams"):
                self.record(root, lambda out: report(out / "antenna.lyrdb", ANTENNA_RULES[:3]))
            with self.assertRaisesRegex(ValueError, "route script changed"):
                self.record(root, **{routes.ROUTE: {
                    "routes_sha256": hashlib.sha256(b"routes").hexdigest(),
                    "route_script_sha256": "0" * 64, "passes": []}})


class CommittedRoutes(unittest.TestCase):
    def test_the_archive_holds_the_90_decoder_nets_and_uses_what_the_cut_freed(self):
        with gzip.open(ARCHIVE, "rt") as f:
            nets = section(f.read(), "NETS")
        drawn = {name: entry for name, entry in nets.items() if " + ROUTED " in entry}
        self.assertEqual((len(nets), len(drawn)), (582, 90))
        for name, entry in drawn.items():
            declaration = entry.split(" + ROUTED ")[0]
            self.assertIn("( ctrl ", declaration, name)
            self.assertIn("( sw_bank_", declaration, name)
        self.assertEqual(sum("+ FIXED " in entry for entry in nets.values()), 492)
        # The band the cut opened above `spec_452`, in DEF units: some decoder route lies in it,
        # and none enters the specimen's outline, which its abstract obstructs.
        band = [3570000, 7411600, 4151600, 7415600]
        outline = [3574000, 7151600, 4147600, 7411600]
        self.assertTrue(any(decoder_first.crosses(entry, band) for entry in drawn.values()))
        self.assertFalse(any(decoder_first.crosses(entry, outline) for entry in drawn.values()))

    def test_the_record_binds_the_stage_to_the_windowed_carrier_and_the_trial(self):
        record = json.loads(RECORD.read_text())
        self.assertEqual(record["schema"], routes.SCHEMA)
        self.assertEqual((record["parent_def_sha256"], record["parent_gds_sha256"]),
                         (WINDOWED["def_sha256"], WINDOWED["gds_sha256"]))
        self.assertEqual((record["cut_keepouts_um"], routes.CUT),
                         (TRIAL["mim_452_cut_um"]["decoder-mim-452-cut"],) * 2)
        self.assertEqual((record["new_fixed_nets"], record["total_fixed_nets"], record["total_signal_nets"]),
                         (90, 582, 1638))
        self.assertEqual(record["blockages"], 6255)
        self.assertEqual(set(record["added_metal_inside_blockages"].values()), {0})
        self.assertTrue(all(record["added_metal_in_the_cut_keepouts_um2"][layer] > 0 for layer in ("Metal2", "Metal3")))
        route = record["route"]
        self.assertEqual(route["router_image"], decoder_first.IMAGE)
        self.assertEqual(route["openroad"], "26Q3-1510-g6cb3f2b704")
        self.assertEqual(route["route_script_sha256"], digest(routes.SCRIPT))
        self.assertEqual(route["driver_sha256"], digest(routes.HERE / "decoder_routes.py"))
        self.assertEqual((route["routes_sha256"], record["routes_sha256"]), (digest(ARCHIVE), digest(ARCHIVE)))
        self.assertEqual((len(route["passes"]), sum(p["closed"] for p in route["passes"])), (2, 90))
        self.assertEqual((route["passes"][-1]["left_open"], route["passes"][-1]["router_drc_findings"]), ([], 0))
        self.assertEqual(record["dummy_removed_nm2"], {"36/4": 573600000, "42/4": 434000000})
        self.assertEqual(record["dummy_clearance_edge_um"], {"Metal2": 3705.8, "Metal3": 3705.8})
        self.assertEqual(set(record["removed_mask_area_nm2"].values()), {0})

    def test_the_antenna_deck_reports_the_bank_enable_gates_and_nothing_else(self):
        record = json.loads(RECORD.read_text())
        found = record["native_drc"]["antenna"]["routed"]
        # The decoder drives the enable gates of the selector banks, and the deck measures
        # the routes against them at Metal3, and four of the nets again at Metal4 and Metal5.
        self.assertEqual(found["markers"], {"ANT.16_i_ANT.4": 21, "ANT.16_ii_ANT.4": 31,
                                            "ANT.16_i_ANT.5": 5, "ANT.16_i_ANT.6": 51})
        self.assertEqual(set(found["nets"]), set(found["markers"]))
        marked = sorted(set().union(*found["nets"].values()))
        self.assertEqual(len(marked), 12)
        self.assertTrue(all(net.startswith("bank_enable") for net in marked), marked)
        with gzip.open(ARCHIVE, "rt") as f:
            drawn = {name for name, entry in section(f.read(), "NETS").items() if " + ROUTED " in entry}
        self.assertTrue(set(marked) < drawn)
        ratios = [m["ratio"] for rule in found["measured"].values() for m in rule]
        self.assertEqual((min(ratios), max(ratios)), (466.4412, 3337.82608696))
        self.assertTrue(all(m["diodes_area"] == 0 for rule in ("ANT.16_i_ANT.4", "ANT.16_ii_ANT.4", "ANT.16_i_ANT.5")
                            for m in found["measured"][rule]))

    def test_the_probe_and_the_native_decks_describe_the_routed_stream(self):
        record = json.loads(RECORD.read_text())
        native = record["native_drc"]
        self.assertEqual((native["variant"], native["mode"]), ("D", "deep"))
        self.assertEqual((native["metal_and_via"]["categories"], native["metal_and_via"]["gds_sha256"]),
                         (52, record["gds_sha256"]))
        self.assertEqual(native["metal_and_via"]["markers"], {})
        self.assertEqual(native["antenna"]["parent"]["markers"], WINDOWED["native_drc"]["antenna"]["repaired"]["markers"])
        for deck in ("parent", "routed"):
            self.assertEqual((native["dummy_metal"][deck]["categories"], native["dummy_metal"][deck]["markers"]), (15, {}))
        probe = record["physical_interfaces"]
        self.assertEqual((probe["gds_sha256"], probe["signal_nets_physically_connected"]), (record["gds_sha256"], 582))
        parent = WINDOWED["physical_interfaces"]
        changed = {"gds_sha256", "signal_nets_physically_connected"}
        self.assertEqual({k: v for k, v in probe.items() if k not in changed},
                         {k: v for k, v in parent.items() if k not in changed})

    def test_the_broker_holds_the_routed_carrier_the_record_names(self):
        record = json.loads(RECORD.read_text())
        manifest = json.loads(MANIFEST.read_text())
        self.assertEqual(manifest["schema_version"], 1)
        entries = {entry["name"]: entry for entry in manifest["entries"]}
        self.assertEqual(sorted(entries), ["candidate.def", "candidate.gds"])
        for name, key in (("candidate.gds", "gds_sha256"), ("candidate.def", "def_sha256")):
            entry = entries[name]
            self.assertEqual(entry["sha256"], record[key])
            self.assertEqual((entry["kind"], entry["producer"]["tool"], entry["producer"]["version"]),
                             ("evidence", "KLayout", "0.30.14"))
            self.assertTrue(entry["uri"].endswith(entry["sha256"]))
            self.assertEqual(entry["producer"]["loom.repo"], "2AMLogic/gf180-cryo-char")
            self.assertRegex(entry["producer"]["commit"], r"^[0-9a-f]{40}$")

    @unittest.skipUnless(os.environ.get("DECODER_ROUTES_PARENT"),
                          "set DECODER_ROUTES_PARENT, CARRIER_LEFS and PDK_ROOT to rebuild the recorded stream")
    def test_apply_reproduces_the_recorded_stream(self):
        parent = Path(os.environ["DECODER_ROUTES_PARENT"])
        tech = Path(os.environ["PDK_ROOT"]) / "gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
        record = json.loads(RECORD.read_text())
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "out"
            out.mkdir()
            (out / "recorded.json").write_text(json.dumps(record["route"]))
            built = routes.apply(parent / "candidate.def", parent / "candidate.gds", Path(os.environ["CARRIER_LEFS"]),
                                 tech, ARCHIVE, out / "recorded.json", out / "candidate.def", out / "candidate.gds")
            self.assertEqual(digest(out / "candidate.gds"), record["gds_sha256"])
            self.assertEqual(digest(out / "candidate.def"), record["def_sha256"])
        self.assertEqual(built["gds_sha256"], record["gds_sha256"])


if __name__ == "__main__":
    unittest.main()
