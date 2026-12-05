"""The isolated-return oscillator bank is rebuilt by its committed flow (issue 312).

`Record` needs no tools: the build record, the committed mask, the recorded
route and the step scripts must name one another's digests. `Replay` runs the
whole flow and compares every output with the record and the committed
`ro_bank.gds.gz`; it needs the KLayout 0.30.14 Python module, the gf180mcuD
PDK under `$PDK_ROOT` (default `~/.ciel`) and the pinned fill script
(`$GF180_FILL_SCRIPT`, or its pinned URL). `FreshRoute` reruns OpenROAD and
needs Docker with the recorded image; set `RO_BANK_FRESH_ROUTE=1` to run it.
"""

import gzip
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
BANK = ROOT / "design/ro-isolation/return-trial/bank"
SPEC = importlib.util.spec_from_file_location("isolated_bank_generate", BANK / "generate.py")
GENERATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GENERATOR)
MASK = "87600d0f01b1a5d967e80f646d3e3603740c70f1446db3bd63e6e28fa9e4abca"
PDK = Path(os.environ.get("PDK_ROOT", Path.home() / ".ciel")) / "gf180mcuD"


def klayout_version():
    try:
        import klayout.db as db
    except ImportError:
        return None
    return db.__version__


class Record(unittest.TestCase):
    def test_record_mask_route_and_scripts_agree(self):
        self.assertEqual(GENERATOR.check_committed(), [])
        record = json.loads(GENERATOR.RECORD.read_text())
        self.assertEqual(record["outputs"]["ro_bank.gds"], MASK)
        self.assertEqual(
            hashlib.sha256(gzip.decompress(GENERATOR.MASK.read_bytes())).hexdigest(), MASK
        )
        self.assertEqual(record["tools"]["fill_script_sha256"], GENERATOR.FILL_SHA256)
        self.assertEqual(record["route"]["image"], GENERATOR.ROUTER_IMAGE)
        self.assertEqual(
            record["route"]["fresh_route"]["routed_def_sha256"],
            record["route"]["routed_def_sha256"],
        )

    def test_every_recorded_script_and_no_other_is_committed(self):
        record = json.loads(GENERATOR.RECORD.read_text())
        listed = subprocess.run(
            ["git", "ls-files", "build"], cwd=BANK, text=True, stdout=subprocess.PIPE, check=True
        ).stdout.split()
        self.assertEqual(
            sorted(Path(name).name for name in listed), sorted([*record["scripts"], "routed.def"])
        )

    def test_the_recording_platform_is_named(self):
        self.assertRegex(json.loads(GENERATOR.RECORD.read_text())["tools"]["platform"], r"^[a-z0-9]+-[a-z0-9_]+$")

    def test_the_compressed_stream_is_rebuilt_from_the_mask(self):
        blob = GENERATOR.MASK.read_bytes()
        if GENERATOR.zlib.ZLIB_RUNTIME_VERSION != json.loads(GENERATOR.RECORD.read_text())["tools"]["zlib"]:
            self.skipTest("the committed stream was deflated by zlib 1.2.12")
        self.assertEqual(GENERATOR.compress(gzip.decompress(blob)), blob)

    def altered(self, name, change):
        """Problems reported for a copy of the bank directory with one file changed."""
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "bank"
            shutil.copytree(BANK, copy, ignore=shutil.ignore_patterns("__pycache__"))
            (copy / name).write_bytes(change((copy / name).read_bytes()))
            with mock.patch.multiple(
                GENERATOR, HERE=copy, BUILD=copy / "build", MASK=copy / "ro_bank.gds.gz",
                RECORD=copy / "build-record.json",
            ):
                return GENERATOR.check_committed()

    def test_an_altered_step_script_is_reported(self):
        problems = self.altered("build/place.py", lambda b: b.replace(b"18000", b"18001"))
        self.assertEqual(len(problems), 1)
        self.assertRegex(problems[0], r"^build script place\.py: recorded ab2498cef3ab1ae2, found ")

    def test_an_altered_recorded_route_is_reported(self):
        problems = self.altered("build/routed.def", lambda b: b.replace(b"core_482", b"core_483", 1))
        self.assertEqual(len(problems), 1)
        self.assertRegex(problems[0], r"^recorded route routed\.def: recorded f2688f90d34dd33c, found ")

    def test_an_altered_mask_is_reported(self):
        def change(blob):
            mask = bytearray(gzip.decompress(blob))
            mask[-100] ^= 1
            return gzip.compress(bytes(mask))

        problems = self.altered("ro_bank.gds.gz", change)
        self.assertEqual(len(problems), 2)
        self.assertRegex(
            problems[0], r"^committed ro_bank\.gds\.gz, decompressed: recorded 87600d0f01b1a5d9, found "
        )
        self.assertRegex(problems[1], r"^committed ro_bank\.gds\.gz: recorded 0af422c215b083d7, found ")

    def test_an_altered_evidence_digest_or_window_is_reported(self):
        def change(text):
            data = json.loads(text)
            data["gds_sha256"] = "0" * 64
            data["router_pin_clearance"]["windows_nm"]["vsub"][0] += 10
            return (json.dumps(data, indent=2) + "\n").encode()

        self.assertEqual(self.altered("evidence.json", change), [
            "evidence.json gds_sha256: recorded 87600d0f01b1a5d9, found 0000000000000000",
            "evidence.json router windows differ from the generated route/windows.json",
        ])

    def test_an_altered_master_is_reported(self):
        master = "design/ro-crossing/efuse_ls.gds"
        with tempfile.TemporaryDirectory() as tmp:
            for name in GENERATOR.SOURCES:
                (Path(tmp) / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, Path(tmp) / name)
            with (Path(tmp) / master).open("r+b") as stream:
                stream.seek(-200, os.SEEK_END)
                byte = stream.read(1)
                stream.seek(-200, os.SEEK_END)
                stream.write(bytes([byte[0] ^ 1]))
            with mock.patch.object(GENERATOR, "ROOT", Path(tmp)):
                problems = GENERATOR.check_committed()
        self.assertEqual(len(problems), 1)
        self.assertRegex(problems[0], rf"^input {master}: recorded 391a624740b1cfbd, found ")


def replay_tools():
    """None when the replay can run, else the reason it cannot."""
    version = klayout_version()
    if version != GENERATOR.KLAYOUT:
        return f"the flow needs the KLayout {GENERATOR.KLAYOUT} Python module, found {version}"
    missing = [rel for rel in GENERATOR.PDK_FILES.values() if not (PDK / rel).is_file()]
    if missing:
        return f"no gf180mcuD PDK under $PDK_ROOT or ~/.ciel: missing {missing[0]}"
    return None


class Built(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        reason = replay_tools()
        if reason:
            raise unittest.SkipTest(reason)
        cls.scratch = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.scratch.cleanup)
        cls.fill = Path(cls.scratch.name) / "fill_partitions.py"
        given = os.environ.get("GF180_FILL_SCRIPT")
        try:
            if given:
                code = Path(given).read_bytes()
            else:
                with urlopen(GENERATOR.FILL_SOURCE, timeout=30) as response:
                    code = response.read()
        except OSError as error:
            raise unittest.SkipTest(f"the pinned fill script is unavailable: {error}")
        cls.fill.write_bytes(code)

    def generate(self, name, *extra):
        out = Path(self.scratch.name) / name
        command = [sys.executable, str(BANK / "generate.py"), "--pdk", str(PDK), "--out", str(out),
                   "--fill-script", str(self.fill), "--check", *extra]
        done = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return out, done


def assert_mask(case, out, record, strict=None):
    """What a finished build must hold of the mask, on any host.

    The stream always decompresses to the generated mask. The generated mask is
    the committed one byte for byte where the fill order is the recorded one,
    and the same layout elsewhere. The compressed bytes are the committed file
    where zlib is the recorded one."""
    built = (out / "ro_bank.gds").read_bytes()
    case.assertEqual(gzip.decompress((out / "ro_bank.gds.gz").read_bytes()), built)
    if GENERATOR.exact_order(record, strict):
        case.assertEqual(hashlib.sha256(built).hexdigest(), MASK)
    else:
        case.assertTrue(GENERATOR.same_layout(out / "ro_bank.gds", GENERATOR.MASK))
    if GENERATOR.exact_order(record, strict) and GENERATOR.exact_stream(record):
        case.assertEqual((out / "ro_bank.gds.gz").read_bytes(), GENERATOR.MASK.read_bytes())


class Replay(Built):
    def test_the_flow_reproduces_every_recorded_output_and_the_committed_mask(self):
        out, done = self.generate("replay")
        self.assertEqual(done.returncode, 0, done.stdout)
        record = json.loads(GENERATOR.RECORD.read_text())
        assert_mask(self, out, record)
        skipped = GENERATOR.unchecked(record)
        digests = json.loads((out / "digests.json").read_text())
        self.assertEqual(
            {k: v for k, v in digests.items() if k not in skipped},
            {k: v for k, v in record["outputs"].items() if k not in skipped},
        )
        # The 22 windows the trim used are the ones the carrier reads from the bank record.
        evidence = json.loads((BANK / "evidence.json").read_text())
        self.assertEqual(
            json.loads((out / "route/windows.json").read_text()),
            evidence["router_pin_clearance"]["windows_nm"],
        )

    def test_one_moved_route_segment_changes_every_later_digest(self):
        text = (GENERATOR.BUILD / "routed.def").read_text()
        moved = text.replace("+ ROUTED Metal2 ( 77280 43680 ) ( * 50400 )",
                             "+ ROUTED Metal2 ( 77280 43680 ) ( * 51520 )", 1)
        self.assertNotEqual(moved, text)
        altered = Path(self.scratch.name) / "moved.def"
        altered.write_text(moved)
        _, done = self.generate("moved", "--route", str(altered))
        self.assertNotEqual(done.returncode, 0)
        lines = done.stdout.splitlines()
        self.assertIn("The bank build differs from its record:", lines)
        problems = lines[lines.index("The bank build differs from its record:") + 1:]
        record = json.loads(GENERATOR.RECORD.read_text())
        later = ["fill.json", "filled.gds", "first.gds", "fourth.gds", "ro_bank.gds",
                 "ro_bank.gds.gz", "route/routed.def", "route/wired.gds", "third.gds"]
        skipped = GENERATOR.unchecked(record)
        expected = [f"output {name}" for name in later if name not in skipped]
        if not GENERATOR.exact_order(record):
            # The digests of filled outputs are not compared here; the mask's layout is.
            expected.append("ro_bank.gds layout")
        self.assertEqual([line.split(":")[0] for line in problems], expected)
        if "ro_bank.gds" not in skipped:
            self.assertTrue(
                problems[expected.index("output ro_bank.gds")]
                .startswith("output ro_bank.gds: recorded 87600d0f01b1a5d9, found ")
            )


def router_missing():
    if os.environ.get("RO_BANK_FRESH_ROUTE") != "1":
        return "set RO_BANK_FRESH_ROUTE=1 to rerun OpenROAD (about a minute, needs Docker)"
    if not shutil.which("docker"):
        return "no docker on PATH"
    found = subprocess.run(["docker", "image", "inspect", GENERATOR.ROUTER_IMAGE],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return None if found.returncode == 0 else f"the recorded router image is not present: {GENERATOR.ROUTER_IMAGE}"


class FreshRoute(Built):
    @classmethod
    def setUpClass(cls):
        reason = router_missing()
        if reason:
            raise unittest.SkipTest(reason)
        super().setUpClass()

    def test_a_fresh_route_reproduces_the_recorded_route_and_mask(self):
        out, done = self.generate("fresh", "--route", "fresh")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual((out / "route/routed.def").read_bytes(), (GENERATOR.BUILD / "routed.def").read_bytes())
        self.assertIn("DETAILED_ROUTED 1", (out / "route/route.log").read_text())
        assert_mask(self, out, json.loads(GENERATOR.RECORD.read_text()))


if __name__ == "__main__":
    unittest.main()
