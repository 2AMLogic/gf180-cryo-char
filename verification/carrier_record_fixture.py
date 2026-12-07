"""The replay stand-ins and the record refusals the three repair-stage test modules share.

`test_isofet_antenna.py`, `test_isofet_windows.py` and `test_decoder_antenna.py` each
replay their stage's directory on two stand-in streams and call the stage's `record`
on it, and the record checks they reach are `carrier_record.py`'s and
`carrier_repair.py`'s, the same for the three stages. This module holds what the three
test modules copied between them, as `carrier_record.py` holds the checks: `report`,
the writer of a deck's report; `stand_ins`, the two stand-in streams with the head of
the build record; `write_results`; and `StageRecordTests`, the tests of the refusals
every stage makes. A module's `RecordTests` mixes `StageRecordTests` in and names its
stage with four class attributes, `repair`, `DUMMY`, `PARENT_CARRIER` and
`REBUILD_VARIABLE`; its `replay()`, its geometry tests and the assertions on its own
record stay in the module. Without the `test_` prefix, this module is neither in the
shard plan nor collected."""

import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "flow/shuttle-stream"))
import carrier_record  # noqa: E402
from assemble import digest  # noqa: E402

KLAYOUT = "KLayout 0.30.12"
PDK = "gf180mcuD"
REPORT = "<report-database><categories>{categories}</categories><items>{items}</items></report-database>"
# The metal and via decks declare one category per rule, 52 between them.
METAL_RULES = [f"R{n}" for n in range(52)]
ANTENNA_RULES = [f"ANT.f{n}" for n in range(24)]
DUMMY_RULES = [f"DM.f{n}" for n in range(15)]
ITEM = ("<item><category>{rule}</category><values><value>polygon: (0,0;0,1;1,1;1,0)</value>"
        "<value>[#GATE_AREA] float: 0.4746</value><value>[#RATIO] float: 1.5</value></values></item>")


def report(path, rules, items=()):
    """Write a deck's report: a category per rule and an item per entry of `items`, on its rule."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(REPORT.format(
        categories="".join(f"<category><name>{rule}</name></category>" for rule in rules),
        items="".join(ITEM.format(rule=rule) for rule in items)))


def stand_ins(root, build, jumpers):
    """Write the two stand-in streams under `root` and return the stage directory with its build record.

    The repaired stream lies in the stage directory as `candidate.gds` and `candidate.def`,
    and the parent stream beside it as `parent.gds`. The record names the three by digest
    and carries `jumpers` and the stage's own `build` entries."""
    out = root / "out"
    out.mkdir(exist_ok=True)
    (out / "candidate.gds").write_bytes(b"repaired")
    (out / "candidate.def").write_bytes(b"repaired def")
    (root / "parent.gds").write_bytes(b"parent")
    new, old = digest(out / "candidate.gds"), digest(root / "parent.gds")
    return out, {"parent_gds_sha256": old, "gds_sha256": new, "def_sha256": digest(out / "candidate.def"),
                 "jumpers": jumpers, **build}


def write_results(out, files):
    """Write each JSON result to the file of its stem in the stage directory."""
    for stem, content in files.items():
        (out / f"{stem}.json").write_text(json.dumps(content))


class StageRecordTests:
    """The record checks every repair stage makes on a replay of its directory.

    A module's `RecordTests` mixes this in after naming its stage: `repair` is the stage's
    module, `DUMMY` says whether its record reads the two dummy metal decks, `PARENT_CARRIER`
    is the word its parent is named by in one refusal, and `REBUILD_VARIABLE` names the parent
    stream of a full rebuild. The module's `replay()`, its parent stage's record `PARENT` and
    the committed `RECORD` are read from the module the `RecordTests` class is defined in."""

    @property
    def test_module(self):
        """The module of the `RecordTests` class, which keeps what the stage keeps apart."""
        return sys.modules[type(self).__module__]

    def arguments(self, root, out, parent=None):
        """The paths `record` takes before the KLayout version and the PDK.

        The results lie in the stage directory `out`, with the two dummy metal decks where the
        stage reads them, and the parent stream is `parent`, the stand-in beside `root`
        unless named."""
        return (out, out / "interfaces.json", out / "metal-via.lyrdb", out / "antenna.lyrdb",
                out / "antenna-read.json", parent or root / "parent.gds", out / "parent/antenna.lyrdb",
                *((out / "dummy.lyrdb", out / "parent/dummy.lyrdb") if self.DUMMY else ()),
                out / "ratios.json", out / "ratios-parent.json")

    def record(self, root, tune=None, **changes):
        """The stage's `record` on a fresh replay under `root`, and the replay directory.

        `tune` edits the directory before the call. Each of `changes` replaces the result
        file of its name: passed as a keyword, an underscore in the name stands for the
        hyphen in the file's stem."""
        out, _ = self.test_module.replay(root)
        if tune is not None:
            tune(out)
        write_results(out, {name.replace("_", "-"): value for name, value in changes.items()})
        return self.repair.record(*self.arguments(root, out), KLAYOUT, PDK), out

    def assert_record_bound_to_its_parent(self, record, jumpers):
        """The record carries the stage's schema, the digests of its parent stage's record and its `jumpers`."""
        parent = self.test_module.PARENT
        self.assertEqual(record["schema"], self.repair.SCHEMA)
        self.assertEqual(record["parent_gds_sha256"], parent["gds_sha256"])
        self.assertEqual(record["parent_def_sha256"], parent["def_sha256"])
        self.assertEqual(record["jumpers"], jumpers)

    def check_rebuilt(self, built, record):
        """A stage's further checks on the build result, once its two streams read as recorded."""

    def test_reads_the_stage_and_refuses_a_probe_of_another_stream(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            out, files = self.test_module.replay(root)
            built, gds, probe, metal = carrier_record.checked_stage(
                out, out / "interfaces.json", out / "metal-via.lyrdb", self.repair.FIXED)
            self.assertEqual((built, gds, probe), (files["build"], out / "candidate.gds", files["interfaces"]))
            self.assertEqual((metal["gds_sha256"], metal["categories"], metal["markers"]), (digest(gds), 52, {}))
            (out / "another.json").write_text(json.dumps(
                {"gds_sha256": "0" * 64, "signal_nets_physically_connected": self.repair.FIXED}))
            with self.assertRaisesRegex(ValueError, "The probe describes another stream"):
                carrier_record.checked_stage(out, out / "another.json", out / "metal-via.lyrdb", self.repair.FIXED)

    def test_refuses_a_parent_other_than_the_committed_carrier(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "parent.def").write_text("DESIGN chip_top ;\n")
            (root / "parent.gds").write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "Stale parent DEF: not the committed parent stage"):
                self.repair.build(root / "parent.def", root / "parent.gds", root, root / "tech.lyt", root / "out")
            self.assertFalse((root / "out").exists())
            record = root / "record.json"
            record.write_text(json.dumps({"def_sha256": digest(root / "parent.def"), "gds_sha256": "0" * 64}))
            with self.assertRaisesRegex(ValueError, "Stale parent GDS: not the committed parent stage"):
                self.repair.build(root / "parent.def", root / "parent.gds", root, root / "tech.lyt", root / "out",
                                  record=record)
            self.assertFalse((root / "out").exists())

    def test_refuses_a_parent_deck_read_on_another_stream(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            out, _ = self.test_module.replay(root)
            (root / "another.gds").write_bytes(b"another stream")
            with self.assertRaisesRegex(
                    ValueError, f"The parent's antenna report was not read on the {self.PARENT_CARRIER} carrier"):
                self.repair.record(*self.arguments(root, out, parent=root / "another.gds"), KLAYOUT, PDK)

    def test_build_reproduces_the_recorded_stream(self):
        if not os.environ.get(self.REBUILD_VARIABLE):
            self.skipTest(f"set {self.REBUILD_VARIABLE}, CARRIER_LEFS and PDK_ROOT to rebuild the recorded stream")
        parent = Path(os.environ[self.REBUILD_VARIABLE])
        tech = Path(os.environ["PDK_ROOT"]) / "gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
        record = json.loads(self.test_module.RECORD.read_text())
        with tempfile.TemporaryDirectory() as directory:
            built = self.repair.build(parent / "candidate.def", parent / "candidate.gds",
                                      Path(os.environ["CARRIER_LEFS"]), tech, Path(directory) / "out")
            self.assertEqual(digest(Path(directory) / "out/candidate.gds"), record["gds_sha256"])
            self.assertEqual(digest(Path(directory) / "out/candidate.def"), record["def_sha256"])
        self.assertEqual(built["gds_sha256"], record["gds_sha256"])
        self.check_rebuilt(built, record)
