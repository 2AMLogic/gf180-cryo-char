"""Exercise both pad-finger checker CLIs with disconnected landings and uncovered Via2 pads."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from klayout import db

FLOW = Path(__file__).resolve().parents[1] / "flow/padframe-power"
MASTER = "gf180mcu_fd_io__test"


def write_carrier(root):
    """Build 18 six-finger pads and enough filler placements to exercise the populated checker."""
    tech = db.Technology()
    options = tech.load_layout_options
    config = options.lefdef_config
    config.produce_net_names = True
    config.net_property_name = 1
    options.lefdef_config = config
    tech.load_layout_options = options
    tech.save(str(root / "tech.lyt"))
    lefs = root / "lefs"
    lefs.mkdir()
    layers = []
    vias = []
    for level in range(2, 6):
        metal = f"Metal{level}"
        layers.append(f"LAYER {metal}\n TYPE ROUTING ; DIRECTION HORIZONTAL ; PITCH 1 ; WIDTH 1 ;\nEND {metal}")
        if level == 5:
            continue
        layers.append(f"LAYER Via{level}\n TYPE CUT ;\nEND Via{level}")
        for count in (2, 4):
            cuts = [f"+ RECT Via{level} ( {x} {y} ) ( {x + 100} {y + 100} )"
                    for x in (-300, 200) for y in (-300, 200)][:count]
            enclosure = "( -500 -500 ) ( 500 500 )"
            vias.append(f"- v{level}_{count} + RECT {metal} {enclosure} " + " ".join(cuts)
                        + f" + RECT Metal{level + 1} {enclosure} ;")
    (lefs / "tech.lef").write_text("VERSION 5.8 ;\n" + "\n".join(layers) + "\nEND LIBRARY\n")
    (lefs / "pad.lef").write_text(f"MACRO {MASTER}\n CLASS PAD ;\n SIZE 100 BY 100 ;\nEND {MASTER}\n")
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell("carrier")
    pad = layout.create_cell(MASTER)
    pad.shapes(layout.layer(36, 0)).insert(db.Box(0, 0, 100000, 100000))
    cells = []
    for i in range(1140):
        left = i * 300000
        top.insert(db.CellInstArray(pad.cell_index(), db.Trans(left // 2, 0)))
        cells.append(f"    - pad{i} {MASTER} + FIXED ( {left} 0 ) N ;")
    layout.write(str(root / "template.gds"))

    pads = {}
    routes = {"VSS": [], "VDD": []}
    for i in range(18):
        net = ("VSS", "VDD")[i % 2]
        left = i * 300000
        layer = 4 if i < 16 else 5
        fingers = []
        pads[f"pad{i}"] = {"net": net, "master": MASTER, "fingers": fingers}
        span = (f"( {left + 220000} 0 ) ( {left + 220000} 180000 )" if layer == 4 else
                f"( {left} 220000 ) ( {left + 180000} 220000 )")
        routes[net].append(f"Metal{layer} 5000 + SHAPE RING {span}")
        for n in range(6):
            offset = (n + 1) * 24000
            x, y, a, b = ((left + 180000, offset, left + 220000, offset) if layer == 4 else
                          (left + offset, 180000, left + offset, 220000))
            cuts = [[v, 2 if layer == 5 and n == 2 and v >= 3 else 4] for v in range(2, layer)]
            # As on the populated carrier, one strap runs to the far edge of the Via2
            # pad, and the narrow north stack sits 10 units off its strap's centre line.
            end = (a + 500, b) if layer == 4 else (a, b + 500)
            if layer == 5 and n == 2:
                a += 10
            fingers.append({"pad_m2": [x, y], "ring": [a, b], "ring_layer": f"Metal{layer}", "cuts": cuts})
            routes[net].append(f"Metal2 8000 + SHAPE STRIPE ( {x} {y} ) ( {end[0]} {end[1]} )")
            for v, count in cuts:
                routes[net].append(f"Metal{v} 0 + SHAPE STRIPE ( {a} {b} ) v{v}_{count}")
    (root / "pads.json").write_text(json.dumps(pads))
    lines = ["VERSION 5.8 ;", "DESIGN carrier ;", "UNITS DISTANCE MICRONS 2000 ;",
             f"VIAS {len(vias)} ;", *vias, "END VIAS", "COMPONENTS 1140 ;", *cells,
             "END COMPONENTS", "SPECIALNETS 2 ;"]
    for net, wires in routes.items():
        lines.append(f"    - {net} + FIXED " + "\n      NEW ".join(wires) + " ;")
    (root / "routed.def").write_text("\n".join([*lines, "END SPECIALNETS", "END DESIGN", ""]))


class FingerCheckerTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        write_carrier(self.root)

    def run_checker(self, script, *args):
        return subprocess.run(
            [sys.executable, FLOW / script, *args], cwd=self.root, capture_output=True, text=True, check=False
        )

    def test_gaps_in_each_ring_layer_fail_only_the_landing_in_the_gap(self):
        nominal = (self.root / "routed.def").read_text()
        cases = [
            ("pad0/0", "Metal4", "( 220000 0 )", "( 220000 18000 )",
             "( 220000 30000 )", "( 220000 180000 )"),
            ("pad16/0", "Metal5", "( 4800000 220000 )", "( 4818000 220000 )",
             "( 4830000 220000 )", "( 4980000 220000 )"),
        ]

        def check(text, failed):
            (self.root / "candidate.def").write_text(text)
            output = self.root / "fingers.json"
            output.unlink(missing_ok=True)
            run = self.run_checker("check_fingers.py", "candidate.def", "template.gds", "tech.lyt", "fingers.json",
                                   "--populated-lefs", "lefs")
            self.assertEqual(run.returncode, int(bool(failed)), run.stderr)
            report = json.loads(output.read_text())
            self.assertEqual((report["finger_count"], report["cut_count"]), (108, 904))
            self.assertEqual(report["failed"], failed)
            self.assertEqual([k for k, v in report["fingers"].items() if not v["ring_contact"]], failed)
            self.assertTrue(all(v["pad_port"] and v["complete_stripe"] for v in report["fingers"].values()))

        check(nominal, [])
        for finger, layer, start, before, after, end in cases:
            with self.subTest(finger=finger):
                ring = f"{layer} 5000 + SHAPE RING"
                damaged = nominal.replace(f"{ring} {start} {end}", f"{ring} {start} {before}\n      NEW {ring} {after} {end}")
                check(damaged, [finger])
                # Fill the gap with the opposite rail. The cut count and enclosure still match.
                wrong_net = damaged.replace("- VDD + FIXED ", f"- VDD + FIXED {ring} {before} {after}\n      NEW ")
                check(wrong_net, [finger])
                # A detached piece of same-net routing under the enclosure is also insufficient.
                pad, _ = finger.split("/")
                x, y = json.loads((self.root / "pads.json").read_text())[pad]["fingers"][0]["ring"]
                island = f"{layer} 200 + SHAPE STRIPE ( {x - 200} {y} ) ( {x + 200} {y} )"
                check(damaged.replace("- VSS + FIXED ", f"- VSS + FIXED {island}\n      NEW "), [finger])

    def test_strap_short_of_its_via2_pad_fails_only_that_finger(self):
        nominal = (self.root / "routed.def").read_text()
        cases = [("pad0/1", "( 180000 48000 ) ( 220500 48000 )", "( 180000 48000 ) ( 220000 48000 )"),
                 # The narrow stack moved a further 4 µm across its strap.
                 ("pad16/2", "( 4872010 220000 ) v", "( 4880010 220000 ) v")]
        plan = (self.root / "pads.json").read_text()
        for finger, drawn, faulty in cases:
            with self.subTest(finger=finger):
                self.assertIn(drawn, nominal)
                (self.root / "candidate.def").write_text(nominal.replace(drawn, faulty))
                pads = json.loads(plan)
                if finger == "pad16/2":
                    pads["pad16"]["fingers"][2]["ring"][0] += 8000
                (self.root / "pads.json").write_text(json.dumps(pads))
                run = self.run_checker("check_fingers.py", "candidate.def", "template.gds", "tech.lyt",
                                       "fingers.json", "--populated-lefs", "lefs")
                self.assertEqual(run.returncode, 1, run.stderr)
                report = json.loads((self.root / "fingers.json").read_text())
                self.assertEqual(report["failed"], [finger])
                self.assertEqual([k for k, v in report["fingers"].items() if not v["strap_covers_via2"]], [finger])
                self.assertTrue(all(v["complete_stripe"] and v["ring_contact"] for v in report["fingers"].values()))

    def test_open_control_needs_a_new_report_on_every_run(self):
        def control(template, lefs):
            return self.run_checker("check_open.py", ".", template, "tech.lyt", "--populated-lefs", lefs)

        good = control("template.gds", "lefs")
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertTrue((self.root / "open-finger.json").is_file())
        for template, lefs, missing in [("template.gds", "absent-lefs", "absent-lefs"),
                                        ("absent.gds", "lefs", "absent.gds")]:
            with self.subTest(missing=missing):
                failed = control(template, lefs)
                self.assertNotEqual(failed.returncode, 0)
                self.assertIn(missing, failed.stderr)
                self.assertNotIn("removed exactly one", failed.stdout)

    def test_open_control_refuses_a_plan_whose_strap_is_not_drawn(self):
        pads = json.loads((self.root / "pads.json").read_text())
        pads["pad0"]["fingers"][0]["pad_m2"][0] += 2
        (self.root / "pads.json").write_text(json.dumps(pads))
        run = self.run_checker("check_open.py", ".", "template.gds", "tech.lyt", "--populated-lefs", "lefs")
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("Expected one Metal2 strap from pad0/0 at (180002, 24000), found 0", run.stderr)
        self.assertFalse((self.root / "open-finger.def").exists())

