"""The one controller corner-STA driver shared by block v1 and block v2.

Each manifest-named script runs, from outside the checkout, in a temporary copy
of the tree with a stand-in `openroad` that replays the committed reports with
local paths expanded. The run must reproduce the committed reports and summary
byte-for-byte and leave no scratch files, also when OpenROAD fails. No OpenROAD
or PDK is needed, so this checks the driver and is not a fresh timing run.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORNERS = ("ss_125C_3v00", "tt_025C_3v30", "ff_n40C_3v60")
# Controller directory, script, summary, PDK_ROOT OpenROAD sees when the caller sets none.
CONTROLLERS = (
    ("layout/block/controller", "sta_ctrl_v1.py", "ctrl_v1_sta.json", "unset"),
    ("layout/block/controller_v2", "sta_ctrl_v2.py", "ctrl_v2_sta.json", "default"),
)
OPENROAD = f"""#!{sys.executable}
import os, sys
from pathlib import Path
tcl = Path(sys.argv[-1])
assert sys.argv[1:-1] == ["-no_init", "-exit"], sys.argv
log = Path(os.environ["STUB_LOG"])
(log / tcl.name).write_text(tcl.read_text())
(log / (tcl.stem + ".pdk")).write_text(os.environ.get("PDK_ROOT", "unset"))
if os.environ.get("STUB_FAIL"):
    sys.exit(3)
report = (Path(os.environ["STUB_REPORTS"]) / (tcl.stem + ".rpt")).read_text()
label = os.environ["STUB_LABEL"]
sys.stdout.write(report.replace("$PDK_ROOT", os.environ["STUB_PDK"])
                 .replace(label + "/", os.environ["STUB_TREE"] + "/" + label + "/"))
"""


class ControllerStaReplayTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.tree, self.home, self.cwd = (self.work / n for n in ("tree", "home", "cwd"))
        for path in (self.home, self.cwd, self.work / "bin"):
            path.mkdir()
        scripts = [f"{folder}/{script}" for folder, script, _, _ in CONTROLLERS]
        for name in ("layout/__init__.py", "layout/block/__init__.py",
                     "layout/block/controller_sta.py", *scripts):
            (self.tree / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, self.tree / name)
        stub = self.work / "bin/openroad"
        stub.write_text(OPENROAD)
        stub.chmod(0o755)

    def run_script(self, folder, script, pdk, case, fail=False):
        """Run one script; return the process, its scratch directory and the stand-in's log."""
        scratch, log = self.work / f"scratch-{case}", self.work / f"log-{case}"
        scratch.mkdir()
        log.mkdir()
        env = {k: v for k, v in os.environ.items() if k not in ("PDK_ROOT", "PYTHONPATH")}
        env.update(
            PATH=f"{self.work / 'bin'}{os.pathsep}{os.environ['PATH']}", HOME=str(self.home),
            TMPDIR=str(scratch), PYTHONDONTWRITEBYTECODE="1", STUB_LOG=str(log),
            STUB_REPORTS=str(ROOT / folder / "sta"), STUB_LABEL=folder,
            STUB_TREE=str(self.tree), STUB_PDK=str(pdk or self.home / ".ciel"),
            STUB_FAIL="1" if fail else "",
        )
        if pdk:
            env["PDK_ROOT"] = str(pdk)
        done = subprocess.run([sys.executable, str(self.tree / folder / script)], cwd=self.cwd,
                              env=env, capture_output=True, text=True, timeout=120)
        return done, scratch, log

    def test_each_script_replays_its_committed_reports_and_summary(self):
        for folder, script, summary, unset_pdk in CONTROLLERS:
            for pdk in (self.work / "pdk", None):
                with self.subTest(script=script, pdk_root_set=bool(pdk)):
                    case = f"{script}-{'set' if pdk else 'unset'}"
                    done, scratch, log = self.run_script(folder, script, pdk, case)
                    self.assertEqual(done.returncode, 0, done.stderr)
                    sta, committed = self.tree / folder / "sta", ROOT / folder / "sta"
                    names = {summary, *(f"{c}.rpt" for c in CORNERS)}
                    self.assertEqual({p.name for p in sta.iterdir()}, names)
                    for name in names:
                        self.assertEqual((sta / name).read_bytes(), (committed / name).read_bytes(), name)
                    self.assertEqual(done.stdout, (committed / summary).read_text())
                    self.assertEqual(list(scratch.iterdir()), [])

                    default = {"unset": "unset", "default": str(self.home / ".ciel")}[unset_pdk]
                    libs = f"{pdk or self.home / '.ciel'}/gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0"
                    for corner in CORNERS:
                        self.assertEqual((log / f"{corner}.pdk").read_text(), str(pdk) if pdk else default)
                        tcl = (log / f"{corner}.tcl").read_text().splitlines()
                        for line in (
                            f"read_liberty {libs}/lib/gf180mcu_fd_sc_mcu7t5v0__{corner}.lib",
                            f"read_verilog {self.tree / folder}/cryo_char_ctrl.asbuilt.v",
                            f"read_spef {self.tree / folder}/cryo_char_ctrl.spef",
                            "create_clock -name clk -period 20.0 [get_ports clk]",
                            "report_checks -path_delay min -from [get_ports {{addr*}}] -format full",
                            "report_checks -path_delay max -to [get_ports ready] -format full",
                        ):
                            self.assertIn(line, tcl)
                    shutil.rmtree(sta)

    def test_a_failed_corner_fails_the_script_and_leaves_no_scratch(self):
        for folder, script, _, _ in CONTROLLERS:
            with self.subTest(script=script):
                done, scratch, log = self.run_script(folder, script, None, script, fail=True)
                self.assertNotEqual(done.returncode, 0)
                self.assertIn("CalledProcessError", done.stderr)
                self.assertEqual([p.name for p in log.glob("*.tcl")], [f"{CORNERS[0]}.tcl"])
                self.assertEqual(list((self.tree / folder / "sta").iterdir()), [])
                self.assertEqual(list(scratch.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
