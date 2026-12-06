"""The analog selection routing (issue #90, PR 3): the committed record names the
shipped stream, every bus is one extracted net from its pad landing to the pin of
every bank that carries it, the four MIM specimens reach their force and Kelvin
sense pins through bank 28, the routed path passes the connectivity probe where a
cut riser and a trunk short fail it, the sense buses keep their measured clearance
to the decoder and oscillator regions, the DRC record holds the whole-top density
rules alone and saw its own spacing control, and the stream places every bank,
riser, landing and fill window the record describes."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

from layout.records import sha256_file as sha
from layout.selection import bus_interface, probe

try:  # the pinned klt install brings the binding; the stream checks skip without it
    import klayout.db as db
except ImportError:
    db = route = route_verify = None
else:
    from layout.selection import route, route_verify

ROOT = Path(__file__).resolve().parents[1]
SELECTION = ROOT / "layout/selection"
RECORD = json.loads((SELECTION / "routing.json").read_text())
BANKS = json.loads((SELECTION / "switch-banks.json").read_text())["banks"]
INTERFACE = bus_interface.load()
FLOOR = RECORD["floorplan"]
PLACED = FLOOR["banks"]
BUSES = ("F1", "S1", "F2", "S2", "F3", "S3", "F4", "S4", "GUARD")
MIM_NETS = {f"{side}_{code}" for side in ("F1", "F2") for code in ("452", "453", "454", "455")}


def banks_with_pin(bus):
    return sorted(name for name, bank in BANKS.items() if any(pin == bus for pin, _, _ in bank["pins_nm"]))


class RecordTest(unittest.TestCase):
    def test_record_names_the_shipped_views(self):
        self.assertEqual(RECORD["files"]["gds_sha256"], sha(SELECTION / "routing.gds"))
        self.assertEqual(RECORD["sources"]["interface_sha256"], sha(bus_interface.JSON))
        self.assertEqual(RECORD["sources"]["banks_gds_sha256"], sha(SELECTION / "switch_banks.gds"))
        self.assertEqual(RECORD["sources"]["banks_record_sha256"], sha(SELECTION / "switch-banks.json"))
        self.assertEqual(RECORD["sources"]["mim_abstract_sha256"], sha(SELECTION / "mim-abstract.json"))
        self.assertEqual(RECORD["sources"]["pad_access_sha256"], sha(SELECTION / "pad-access.json"))
        self.assertEqual(RECORD["sources"]["open_pdks_commit"], INTERFACE["sources"]["open_pdks_commit"])
        self.assertEqual(RECORD["sources"]["klt"], "0.9.2")

    def test_the_probe_passes_on_the_routed_path_and_sees_both_faults(self):
        self.assertEqual(RECORD["probe"], [])
        cut, short = RECORD["controls"]["cut_riser"], RECORD["controls"]["trunk_short"]
        self.assertGreaterEqual(cut["probe_count"], 1)
        self.assertTrue(any(v.startswith("bank 05: F1 must be reached through exactly one isolation switch")
                            for v in cut["probe"]), cut["probe"])
        self.assertGreaterEqual(short["probe_count"], 1)
        self.assertTrue(any(v.startswith("force/sense short: F1 ") for v in short["probe"]), short["probe"])

    def test_every_bus_is_one_net_from_its_landing_to_every_bank_that_carries_it(self):
        pad_of = {bus["name"]: bus["analog_pad"] for bus in INTERFACE["buses"]}
        for bus in BUSES:
            entry = RECORD["connectivity"]["buses"][bus]
            self.assertEqual(entry["banks"], banks_with_pin(bus), bus)
            self.assertEqual(entry["pins_on_net"], 1 + len(banks_with_pin(bus)), bus)
            self.assertEqual(entry["analog_pad"], pad_of[bus])
            landing = next(p for p in FLOOR["pads"] if p["bus"] == bus)
            self.assertEqual(entry["landing_um"], [landing["stub_x_nm"] / 1000, (route.PAD_Y0 + route.BAR[2] + 1000) / 1000]
                             if route else entry["landing_um"])
            self.assertEqual(landing["stub_x_nm"], landing["x0_nm"] + 37500)
        self.assertEqual(RECORD["connectivity"]["buses"]["GUARD"]["banks"], [])

    def test_the_trunk_is_the_contract(self):
        pad_of = {bus["name"]: bus["analog_pad"] for bus in INTERFACE["buses"]}
        trunk = FLOOR["trunk"]
        self.assertEqual(trunk["order"], INTERFACE["tracks"]["order"])
        self.assertEqual((trunk["pitch_nm"], trunk["width_nm"]), (5000, 1000))
        self.assertEqual((trunk["layer"], trunk["stub_layer"]), ("Metal3", "Metal2"))
        self.assertEqual([bus for bus in trunk["order"] if bus == "GUARD"], ["GUARD"] * 5)
        pads = {p["bus"]: p for p in FLOOR["pads"]}
        for bus, pad in pad_of.items():
            self.assertEqual(pads[bus]["analog_pad"], pad)
        self.assertEqual([p["analog_pad"] for p in sorted(FLOOR["pads"], key=lambda p: p["x0_nm"])],
                         [1, 0, 2, 3, 4, 5, 6, 7, 8])
        self.assertEqual(FLOOR["fingers_x_nm"][0], [15340, 17880])
        self.assertEqual(len(FLOOR["fingers_x_nm"]), INTERFACE["pad"]["core_access"]["fingers"])

    def test_every_bank_is_placed_once_inside_the_core_without_overlap(self):
        self.assertEqual(sorted(PLACED), sorted(BANKS))
        core = FLOOR["core_nm"]
        boxes = []
        for name, at in PLACED.items():
            self.assertEqual([at["w"], at["h"]], BANKS[name]["outline_nm"][2:], name)
            box = [at["x"], at["y"], at["x"] + at["w"], at["y"] + at["h"]]
            self.assertTrue(core[0] <= box[0] and box[2] <= core[2] and core[1] <= box[1] and box[3] <= core[3], name)
            row = FLOOR["rows"][at["row"]]
            self.assertEqual(row["y_nm"] + row["height_nm"], at["y"] + at["h"], name)
            self.assertIn(int(name), FLOOR["rows"][at["row"]]["banks"])
            self.assertLess(box[3], FLOOR["trunk"]["track0_y_nm"] - 500, name)
            boxes.append((box, name))
        for i, (a, na) in enumerate(boxes):
            for b, nb in boxes[i + 1:]:
                self.assertFalse(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3], (na, nb))
                gap_nm = max(a[0] - b[2], b[0] - a[2], a[1] - b[3], b[1] - a[3])
                self.assertGreaterEqual(gap_nm, 4_000, (na, nb))
        self.assertLessEqual(max(at["x"] + at["w"] for at in PLACED.values()), 3_480_000)
        self.assertEqual(PLACED["28"]["row"], 0)
        self.assertEqual(PLACED["28"]["x"], min(at["x"] for at in PLACED.values()))

    def test_the_risers_of_a_bank_pass_through_windows_in_the_fill_of_every_bank_above(self):
        for name, upper in PLACED.items():
            left, right = upper["x"], upper["x"] + upper["w"]
            spans = []
            for lower in PLACED.values():
                if lower["row"] > upper["row"]:
                    lo, hi = lower["riser_column_nm"]
                    if lo < right and hi > left:
                        spans.append((max(lo, left), min(hi, right)))
            merged = []
            for lo, hi in sorted(spans):
                if merged and lo <= merged[-1][1]:
                    merged[-1][1] = max(hi, merged[-1][1])
                else:
                    merged.append([lo, hi])
            expected = [[lo, upper["y"] - 1000, hi, upper["y"] + upper["h"] + 1000]
                        for lo, hi in merged]
            self.assertEqual(sorted(upper["fill_windows_nm"]), expected, name)

    def test_every_mim_specimen_reaches_its_force_and_kelvin_pins_through_bank_28(self):
        self.assertEqual(set(RECORD["connectivity"]["mim"]), MIM_NETS)
        at28 = PLACED["28"]
        pins28 = {pin: (x, y) for pin, x, y in BANKS["28"]["pins_nm"]}
        for net in sorted(MIM_NETS):
            entry = RECORD["connectivity"]["mim"][net]
            self.assertEqual(entry["bank"], "28")
            self.assertEqual(entry["bank_pin_um"], [(at28["x"] + pins28[net][0]) / 1000, (at28["y"] + pins28[net][1]) / 1000])
            route_entry = RECORD["routing"]["mim"][net]
            self.assertEqual(route_entry["pins"], [f"F{net[1]}", f"S{net[1]}"])
            self.assertEqual(route_entry["approach_layer"], "Metal4" if net[1] == "1" else "Metal3")
            self.assertEqual(entry["approach_um"], [route_entry["approach_x_nm"] / 1000, route_entry["horizontal_y_nm"] / 1000])
            self.assertTrue(all(RECORD["mim_reach"][net]["pins"].values()), net)

    def test_the_drc_record_holds_the_whole_top_density_rules_alone_and_saw_its_control(self):
        native, curated = RECORD["drc"]["native"], RECORD["drc"]["curated"]
        self.assertEqual(set(native["rule_counts"]), {"DCF.1b", "M1.4", "M2.4", "M3.4", "M4.4", "M5.4", "MT.3", "PL.8"})
        self.assertEqual(native["status"], "density_only")
        self.assertEqual(native["violations"], 8)
        self.assertEqual(native["declared_categories"], 771)
        self.assertIn("M2.2a", native["control"]["rules"])
        self.assertEqual((curated["status"], curated["violations"]), ("clean", 0))

    def test_the_record_is_honest_about_what_is_name_joined(self):
        self.assertEqual(RECORD["name_joined"]["nets"], ["vdd", "vss", "men<m>", "men_b<m>"])
        self.assertEqual(RECORD["extraction"]["switches"], 2664)
        self.assertEqual(RECORD["extraction"]["devices"], 2 * RECORD["extraction"]["switches"])
        self.assertEqual(RECORD["routing"]["risers"], sum(1 for bank in BANKS.values() for pin, _, _ in bank["pins_nm"]
                                                          if pin in BUSES and pin != "GUARD"))

    def test_each_bus_has_lower_extracted_routing_capacitance(self):
        baseline = {"F1": 464.798411, "S1": 460.308142, "F2": 474.484735, "S2": 482.565298,
                    "F3": 446.005793, "S3": 452.275670, "F4": 311.994265, "S4": 314.944551}
        caps = RECORD["pin_only_bus_capacitance"]
        self.assertEqual(caps.keys(), baseline.keys())
        for bus, old_ground_ff in baseline.items():
            self.assertGreater(caps[bus]["ground_ff"], 0)
            self.assertLess(caps[bus]["ground_ff"], old_ground_ff, bus)
            self.assertGreater(caps[bus]["vertical_coupling_ff"], 0)

    def test_the_loading_block_counts_every_off_branch_of_the_extracted_tree(self):
        """Replayed from the bank record: per bus, the isolation switches of the other
        banks and the other member switches of the selected code's bank, on its force
        buses and, for a shared-contact class, its sense buses."""
        import csv
        loading = RECORD["loading"]
        dc = [r for r in csv.DictReader((ROOT / "sim/switch-loading/measurements.csv").open())
              if float(r["pmos_gate_v"]) == 3.3 and float(r["far_v"]) == 3.3]
        ac = [r for r in csv.DictReader((ROOT / "sim/switch-loading/ac-loading.csv").open()) if r["branches"] == "1"]
        self.assertEqual(loading["per_branch"]["dc_a"], max(abs(float(r["terminal_a"])) for r in dc))
        self.assertEqual(loading["per_branch"]["dc_condition"]["process"], "ff")
        self.assertEqual(loading["per_branch"]["ac_pa"], max(float(r["magnitude_pa"]) for r in ac))
        for bus, n in loading["banks_on"].items():
            self.assertEqual(n, len(banks_with_pin(bus)), bus)
        isolation = {(sw["local_bus"], name) for name, bank in BANKS.items() for sw in bank["switches"] if sw["name"].startswith("iso_")}
        members = {}
        for name, bank in BANKS.items():
            for sw in bank["switches"]:
                if not sw["name"].startswith("iso_"):
                    members[sw["local_bus"]] = members.get(sw["local_bus"], 0) + 1
        per = loading["per_branch"]
        built = {entry["class"] for entry in INTERFACE["codes"].values() if entry.get("pins")} - {"calibration"}
        self.assertEqual(set(loading["classes"]), built)
        for name, entry in loading["classes"].items():
            shared = INTERFACE["classes"][name]["sense_contact"] == "shared"
            worst = 0
            for code, bank in INTERFACE["codes"].items():
                if bank.get("class") != name or not bank.get("pins"):
                    continue
                for address, pins in bank["pins"].items():
                    number = f"{int(address) >> 4:02d}"
                    count = 0
                    for pin in pins:
                        buses = [pin[:2]] + ([f"S{pin[1]}"] if pin[0] == "F" and shared else [])
                        for bus in buses:
                            count += sum(1 for b, _ in isolation if b.startswith(bus + "_")) - 1 + members[f"{bus}_B{number}"] - 1
                    worst = max(worst, count)
            self.assertEqual(entry["worst"]["off_branches"], worst, name)
            loading_pa = worst * (abs(per["dc_a"]) * 1e12 if entry["kind"] == "dc" else per["ac_pa"])
            self.assertEqual(entry["loading_pa"], round(loading_pa, 4), name)
            self.assertEqual(entry["verdict"], "within" if loading_pa <= entry["allocation_pa"] else "miss", name)
        self.assertEqual([c for c, e in loading["classes"].items() if e["verdict"] == "within"], ["ro"])

    def test_the_probe_tolerates_a_foreign_label_on_a_shorted_net(self):
        """A bank-suffixed pin label on a net that joins force and sense is reported,
        not dereferenced: the routed model carries such labels on every bus."""
        model = {"nets": [["F1", "S1", "F1@00", "S1@00"], ["F1_B00"], ["S1_B00"], ["F1_001"]],
                 "switches": [{"a": "F1_B00", "b": "F1@00", "control": "ben00"},
                              {"a": "S1_B00", "b": "S1@00", "control": "ben00"},
                              {"a": "F1_001", "b": "F1_B00", "control": "men01"}]}
        violations = probe.run(model, INTERFACE)
        self.assertTrue(any(v.startswith("force/sense short: F1 ") for v in violations), violations)


@unittest.skipIf(db is None, "the pinned klayout binding is not installed")
class ModuleTest(unittest.TestCase):
    AS_SCRIPT = """\
import runpy, sys
sys.argv = ["route.py", "--help"]
try:
    runpy.run_path("route.py", run_name="__main__")
except SystemExit as e:
    assert e.code in (0, None), e.code
from layout.selection import route_verify
builder = sys.modules["layout.selection.route"]
assert builder.__name__ == "__main__", builder.__name__
assert route_verify.build is builder.build and route_verify.run is builder.run
"""

    def test_the_checks_live_in_the_sibling_over_the_builder_s_own_geometry(self):
        """`route.py` builds the stream and `route_verify.py` checks it (#234): every
        post-build check lives on the sibling and none on the builder, and the sibling
        reads the builder's geometry constants and helpers by reference, never a copy."""
        checks = ("box_distance", "sense_metal", "clearance", "LAYERS", "regions", "trace", "suffix", "top_model",
                  "pinonly_sibling", "extract_top", "bus_capacitance", "extract_banks", "connectivity", "mim_reach", "controls",
                  "DENSITY", "native_drc", "curated_drc", "ALLOCATION_PA", "per_branch", "population")
        for name in checks:
            self.assertTrue(hasattr(route_verify, name), name)
            self.assertFalse(hasattr(route, name), name)
        shared = ("BUSES", "METAL2", "VIA2", "METAL3", "VIA3", "METAL4", "VIA4", "METAL5", "MIM_ABSTRACT",
                  "MIM_SIZES", "MIM_X", "DECODER", "OSCILLATOR", "BAR", "PAD_W", "PAD_X0", "PAD_Y0",
                  "ROOT", "TOP", "TRUNK_PITCH",
                  "TRUNK_Y0", "build", "mim_routes", "run")
        for name in shared:
            self.assertIs(getattr(route_verify, name), getattr(route, name), name)

    def test_the_script_entry_is_the_builder_the_sibling_sees(self):
        """Run as a script (`uv run --script layout/selection/route.py`), `route.py` is
        `__main__`; it registers itself as `layout.selection.route`, so the sibling's
        imports resolve the running module instead of executing `route.py` a second time."""
        done = subprocess.run([sys.executable, "-"], input=self.AS_SCRIPT, cwd=SELECTION, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)


@unittest.skipIf(db is None, "the pinned klayout binding is not installed")
class StreamTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.layout = db.Layout()
        cls.layout.read(str(SELECTION / "routing.gds"))
        cls.top = cls.layout.cell("selection_top")
        cls.original = db.Layout()
        cls.original.read(str(SELECTION / "switch_banks.gds"))

    def test_the_stream_places_every_routed_bank_once_at_its_recorded_origin(self):
        self.assertEqual(self.layout.dbu, 0.001)
        self.assertEqual([c.name for c in self.layout.top_cells()], ["selection_top"])
        placed = sorted((i.cell.name, i.trans.disp.x, i.trans.disp.y) for i in self.top.each_inst()
                        if i.cell.name.startswith("sw_bank_"))
        self.assertEqual(placed, sorted((f"sw_bank_{n}", at["x"], at["y"]) for n, at in PLACED.items()))
        for name, at in PLACED.items():
            cell = self.layout.cell(f"sw_bank_{name}")
            self.assertEqual(cell.bbox(), db.Box(0, 0, at["w"], at["h"]), name)
            self.assertEqual(sum(1 for i in cell.each_inst() if i.cell.name == "sw_tg"), len(BANKS[name]["switches"]))

    def test_package_fingers_reject_an_exchanged_force_and_sense_landing(self):
        route.pad_access.check_landings(self.layout, self.top, INTERFACE, route.PAD_ACCESS)
        layout = db.Layout()
        layout.read(str(route.GDS))
        top = layout.cell(route.TOP)
        for shape in top.shapes(layout.layer(36, 10)).each():
            if shape.is_text() and shape.text.string in ("F1", "S1"):
                label = shape.text
                label.string = {"F1": "S1", "S1": "F1"}[label.string]
                shape.text = label
        with self.assertRaisesRegex(ValueError, r"F1.*analog_PAD"):
            route.pad_access.check_landings(layout, top, INTERFACE, route.PAD_ACCESS)

    def test_shared_risers_reach_the_lowest_bank_with_one_via_per_track(self):
        metal = db.Region(self.top.shapes(self.layout.layer(*route.METAL4)))
        cuts = [s.bbox().center() for s in self.top.shapes(self.layout.layer(*route.VIA3)).each()]
        for i, bus in enumerate(FLOOR["trunk"]["order"]):
            if bus == "GUARD":
                continue
            y = FLOOR["trunk"]["track0_y_nm"] + i * FLOOR["trunk"]["pitch_nm"]
            starts = {}
            for n, at in PLACED.items():
                for pin, dx, _ in BANKS[n]["pins_nm"]:
                    if pin == bus:
                        x, start = at["x"] + dx, at["y"] + at["h"] + route.STACK
                        starts[x] = min(starts.get(x, start), start)
            self.assertCountEqual([p.x for p in cuts if p.y == y], starts.keys(), bus)
            self.assertLess(len(starts), len(banks_with_pin(bus)), bus)
            length = 0
            for x, start in starts.items():
                half = route.WIRE // 2
                wire = db.Box(x - half, start - half, x + half, y + half)
                self.assertTrue((db.Region(wire) - metal).is_empty(), (bus, x))
                length += wire.height()
            self.assertEqual(RECORD["routing"]["length_um"][bus]["46/0"], length / 1000, bus)

    def test_open_area_inside_the_placed_device_bounds_is_below_5_percent(self):
        # GDS abstracts contain pins only. Transform each full LEF outline at its
        # streamed instance so that the blank space inside a MIM counts as occupied.
        mim = json.loads((SELECTION / "mim-abstract.json").read_text())["macros"]
        outlines = {f"{name}_abstract": db.Box(0, 0, *m["size_nm"]) for name, m in mim.items()}
        outlines.update({f"sw_bank_{n}": self.original.cell(f"sw_bank_{n}").bbox() for n in BANKS})
        instances = list(self.top.each_inst())
        self.assertCountEqual([i.cell.name for i in instances], outlines.keys())
        boxes = [i.trans * outlines[i.cell.name] for i in instances]
        occupied = db.Region(boxes).merged()
        self.assertEqual(occupied.area(), sum(b.width() * b.height() for b in boxes))
        self.assertTrue((occupied - db.Region(db.Box(*FLOOR["core_nm"]))).is_empty())
        bounds = occupied.bbox()
        total = bounds.width() * bounds.height()
        empty = (db.Region(bounds) - occupied).area()
        self.assertLess(100 * empty, 5 * total)
        self.assertEqual(FLOOR["placed_device_area"], {
            "bounds_nm": [bounds.left, bounds.bottom, bounds.right, bounds.top],
            "footprint_area_nm2": occupied.area(), "empty_area_nm2": empty,
            "empty_percent": round(100 * empty / total, 6)})

    def test_routes_enter_mim_footprints_only_at_their_lef_pins(self):
        macros = json.loads((SELECTION / "mim-abstract.json").read_text())["macros"]
        for at in FLOOR["mim"].values():
            name = at["macro"]
            inst, = (i for i in self.top.each_inst() if i.cell.name == f"{name}_abstract")
            self.assertEqual(inst.trans, db.Trans(at["x_nm"], at["y_nm"]))
            macro = macros[name]
            self.assertEqual(at["size_nm"], macro["size_nm"])
            outline = db.Region(inst.trans * db.Box(0, 0, *macro["size_nm"]))
            for layer in route_verify.LAYERS:
                pins = db.Region()
                for pin in macro["pins"].values():
                    if {"Metal3": route.METAL3, "Metal5": route.METAL5}[pin["layer"]] == layer:
                        pins.insert(inst.trans * db.Box(*pin["rect_nm"]))
                drawn = db.Region(self.top.shapes(self.layout.layer(*layer)))
                self.assertTrue(((drawn & outline) - pins).is_empty(), (name, layer))

    def test_trial_power_grid_clearance_and_controls(self):
        from layout.selection import trial_grid
        record = RECORD["trial_power_grid"]
        self.assertEqual(record["trial_record_sha256"], sha(trial_grid.TRIAL))
        self.assertEqual(record["gds_sha256"], sha(trial_grid.GRID))
        self.assertEqual(record["clearance_nm"], trial_grid.CLEARANCE_NM)
        self.assertEqual(record["dummy_clearance_nm"], 2000)
        trial_grid.check(self.layout, self.top, record["dummy_clearance_nm"])
        for layer, rail, box in [(route.METAL4, "VSS", (610000, 4600000, 611000, 4601000)),
                                 (route.METAL5, "VDD", (1154000, 4279000, 1155000, 4281000)),
                                 ((46, 4), "VSS", (616000, 4600000, 616500, 4601000)),
                                 # A stripe suppressed by MIM 454 in the original five-macro trial.
                                 (route.METAL5, "VDD", (700000, 3456000, 701000, 3457000))]:
            with self.subTest(rail=rail):
                fault = self.layout.dup()
                fault.top_cell().shapes(fault.layer(*layer)).insert(db.Box(*box))
                with self.assertRaisesRegex(ValueError, rail):
                    trial_grid.check(fault, fault.top_cell(), record["dummy_clearance_nm"])

    def test_the_routed_banks_differ_from_the_recorded_banks_only_by_their_fill_windows(self):
        from layout.selection import landing, trial_grid
        band = db.Box()
        for n, at in PLACED.items():
            band += db.Box(*BANKS[n]["outline_nm"]).moved(at["x"], at["y"])
        rails = trial_grid.continuous_stripes(band)
        restored = self.layout.dup()
        for li in restored.layer_infos():
            self.original.layer(li)
        for name, at in PLACED.items():
            master = f"sw_bank_{name}"
            fill = restored.cell(f"{master}__density_fill")
            original_fill = self.original.cell(fill.name)
            signal_windows = db.Region([db.Box(*w) for w in at["fill_windows_nm"]])
            for layer, number in trial_grid.LAYERS.items():
                grid = rails[layer, "VDD"] + rails[layer, "VSS"]
                cut = grid.sized(2000)
                if layer == "Metal4":
                    cut += signal_windows
                source = original_fill.shapes(self.original.layer(number, 4))
                expected = landing.sturdy(db.Region(source) - cut.moved(-at["x"], -at["y"]), restored.dbu)
                shapes = fill.shapes(restored.layer(number, 4))
                self.assertTrue((db.Region(shapes) ^ expected).is_empty(), (name, layer))
                shapes.clear()
                shapes.insert(source)
            self.assertTrue(db.LayoutDiff().compare(restored.cell(master), self.original.cell(master), 0, 0), name)

    def test_every_riser_carries_its_bank_pin_to_its_trunk_track_through_the_stack(self):
        regs = route_verify.regions(self.layout, self.top)
        pads = {p["bus"]: p for p in FLOOR["pads"]}
        for name, at in PLACED.items():
            for pin, x, y in BANKS[name]["pins_nm"]:
                if pin not in BUSES or pin == "GUARD":
                    continue
                reached = route_verify.trace(regs, route.METAL2, (at["x"] + x - 200, at["y"] + y - 400, at["x"] + x + 200, at["y"] + y - 200))
                k = FLOOR["trunk"]["order"].index(pin)
                yc = FLOOR["trunk"]["track0_y_nm"] + k * FLOOR["trunk"]["pitch_nm"]
                x = pads[pin]["stub_x_nm"]
                pad_via = db.Region(db.Box(x - route.VIA // 2, yc - route.VIA // 2,
                                           x + route.VIA // 2, yc + route.VIA // 2))
                self.assertTrue((pad_via - reached[route.VIA2]).is_empty(), (name, pin))
                self.assertFalse(reached[route.METAL4].is_empty(), (name, pin))

    def test_trunks_end_at_the_outermost_drawn_cuts_and_guards_span_the_channel(self):
        trunk = FLOOR["trunk"]
        metal = db.Region(self.top.shapes(self.layout.layer(*route.METAL3)))
        cuts = [shape.bbox().center() for layer in (route.VIA2, route.VIA3)
                for shape in self.top.shapes(self.layout.layer(*layer)).each()]
        half = trunk["width_nm"] // 2
        for i, bus in enumerate(trunk["order"]):
            y = trunk["track0_y_nm"] + i * trunk["pitch_nm"]
            channel = db.Region(db.Box(self.top.bbox().left, y - half, self.top.bbox().right, y + half))
            x0, x1 = trunk["x_nm"]
            if bus != "GUARD":
                taps = {cut.x for cut in cuts if cut.y == y}
                expected_taps = {at["x"] + x for n, at in PLACED.items()
                                 for pin, x, _ in BANKS[n]["pins_nm"] if pin == bus}
                expected_taps.add(next(p["stub_x_nm"] for p in FLOOR["pads"] if p["bus"] == bus))
                self.assertEqual(taps, expected_taps, bus)
                x0, x1 = min(taps) - half, max(taps) + half
            self.assertEqual(trunk["bus_x_nm"][bus], [x0, x1], bus)
            expected = db.Region(db.Box(x0, y - half, x1, y + half))
            self.assertTrue(((metal & channel) ^ expected).is_empty(), bus)

    def test_trace_keeps_concave_metal_and_requires_overlap_at_a_cut(self):
        regs = {layer: db.Region() for layer in route_verify.LAYERS}
        metal = db.Region(db.Box(0, 0, 20, 5)) + db.Region(db.Box(0, 0, 5, 20))
        regs[route.METAL2] = metal.merged()
        # The left cut lands on the L. The right cut only touches its outer edge.
        regs[route.VIA2] = db.Region([db.Box(1, 1, 3, 3), db.Box(20, 1, 22, 3)])
        reached = route_verify.trace(regs, route.METAL2, (1, 12, 3, 14))
        self.assertTrue((reached[route.METAL2] ^ metal).is_empty())
        self.assertTrue((reached[route.VIA2] ^ db.Region(db.Box(1, 1, 3, 3))).is_empty())

    def test_every_pad_landing_spans_the_pad_fingers_and_reaches_every_guard_track(self):
        regs = route_verify.regions(self.layout, self.top)
        for pad in FLOOR["pads"]:
            x0 = pad["x0_nm"]
            landing = pad["landing_nm"]
            self.assertLessEqual(landing[0], x0 + route.FINGERS[0][0])
            self.assertGreaterEqual(landing[2], x0 + route.FINGERS[-1][1])
            self.assertEqual(landing[3], route.PAD_Y0 + route.BAR[3])
            self.assertLess(landing[1], route.PAD_Y0)
        guard = FLOOR["trunk"]["order"].count("GUARD")
        pad = next(p for p in FLOOR["pads"] if p["bus"] == "GUARD")
        reached = route_verify.trace(regs, route.METAL2, (pad["stub_x_nm"] - 200, route.PAD_Y0 + route.BAR[2] + 1000,
                                                   pad["stub_x_nm"] + 200, route.PAD_Y0 + route.BAR[2] + 2000))
        ys = [FLOOR["trunk"]["track0_y_nm"] + k * FLOOR["trunk"]["pitch_nm"] for k, bus in enumerate(FLOOR["trunk"]["order"]) if bus == "GUARD"]
        for yc in ys:
            self.assertFalse(reached[route.METAL3].interacting(db.Region(db.Box(2300000, yc - 500, 2301000, yc + 500))).is_empty(), yc)
        self.assertEqual(guard, 5)

    def test_the_sense_metal_keeps_its_measured_clearance_in_the_stream(self):
        """Recomputed from routing.gds: every sense-carrying net traced through the
        stack from its own seed, the minimum over all of its edges, and the recorded
        nearest edge is a drawn edge of that net on that layer."""
        regs = route_verify.regions(self.layout, self.top)
        order = INTERFACE["tracks"]["order"]
        seeds = []
        for pad in FLOOR["pads"]:
            bus = pad["bus"]
            if bus in ("S1", "S2", "S3", "S4"):
                x = pad["stub_x_nm"]
                y = FLOOR["trunk"]["track0_y_nm"] + order.index(bus) * FLOOR["trunk"]["pitch_nm"]
                seeds.append((bus, route.METAL3, (x - 100, y - 100, x + 100, y + 100)))
        for net, entry in RECORD["routing"]["mim"].items():
            macro = json.loads((SELECTION / "mim-abstract.json").read_text())["macros"][entry["mim"]]
            for pin in entry["pins"]:
                p = macro["pins"][pin]
                x0, y0, x1, y1 = p["rect_nm"]
                mx, my = route.MIM_X[entry["code"]], FLOOR["mim"][entry["code"]]["y_nm"]
                seeds.append((net, {"Metal3": route.METAL3, "Metal5": route.METAL5}[p["layer"]],
                              (mx + x0 + 1, my + y0 + 1, mx + x1 - 1, my + y1 - 1)))
        self.assertEqual({s[0] for s in seeds}, MIM_NETS | {"S1", "S2", "S3", "S4"})
        edges = []
        for net, layer, seed in seeds:
            for lay, region in route_verify.trace(regs, layer, seed).items():
                if lay in (route.METAL2, route.METAL3, route.METAL4, route.METAL5):
                    edges += [(net, lay, e) for p in region.merged().each() for e in p.each_edge()]
        self.assertGreater(len(edges), 100)
        bank = json.loads((ROOT / "design" / "bank" / "verification.json").read_text())["placement"]["outline_um"]
        self.assertEqual(list(route.OSCILLATOR), [round(v * 1000) for v in bank], "the oscillator region is the bank placement")
        for name, region in FLOOR["regions_nm"].items():
            entry = RECORD["clearance"][name]
            self.assertEqual(entry["region_nm"], region)
            box = [region[0], region[1], region[2], region[3]]
            nearest = min(round(route_verify.box_distance(e.bbox(), db.Box(*box)) * 0.001, 3) for _, _, e in edges)
            self.assertEqual(entry["min_distance_um"], nearest, name)
            e = db.Box(*entry["closest_edge_nm"])
            self.assertEqual(round(route_verify.box_distance(e, db.Box(*box)) * 0.001, 3), entry["min_distance_um"], name)
            hits = [(n, l) for n, l, g in edges if g.bbox() == e]
            self.assertIn((entry["closest_net"], tuple(int(v) for v in entry["closest_layer"].split("/"))), hits, name)
            self.assertLess(entry["min_distance_um"], entry["bank_outline_min_distance_um"], name)
            self.assertLess(region[3], min(at["y"] for at in PLACED.values()))

    def test_the_mim_pin_rectangles_are_on_the_net_of_their_bank_pin(self):
        abstract = json.loads((SELECTION / "mim-abstract.json").read_text())
        reach = route_verify.mim_reach(self.layout, self.top, {"banks": {int(n): at for n, at in PLACED.items()},
                                                        "mim_y_nm": {c: m["y_nm"] for c, m in FLOOR["mim"].items()}},
                                {28: {"pins": BANKS["28"]["pins_nm"], "outline": BANKS["28"]["outline_nm"]}}, abstract,
                                RECORD["routing"]["mim"])
        self.assertEqual(reach, RECORD["mim_reach"])


if __name__ == "__main__":
    unittest.main()
