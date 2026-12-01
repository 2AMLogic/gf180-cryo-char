import importlib.util
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
RINGS = ROOT / "design" / "rings"
HAS_KLAYOUT = importlib.util.find_spec("klayout") is not None


def statements(text):
    """Non-comment statements with `+` continuations joined, as the comparison reads them."""
    out = []
    for line in text.splitlines():
        if line.startswith("*") or not line.strip():
            continue
        if line.startswith("+"):
            out[-1] += " " + line[1:]
        else:
            out.append(line.strip())
    return out


def first_device(lines):
    return next(i for i, s in enumerate(lines) if s.startswith("X$"))


@unittest.skipUnless(HAS_KLAYOUT, "design/rings/verify.py imports klayout.db")
class NetlistComparison(unittest.TestCase):
    """verify.py compares the committed ring PEX netlist with a fresh extraction structurally."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(RINGS))
        spec = importlib.util.spec_from_file_location("rings_verify", RINGS / "verify.py")
        cls.verify = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.verify)
        cls.committed = (RINGS / "ro_7t.pex.spice").read_text()

    @classmethod
    def tearDownClass(cls):
        sys.path.remove(str(RINGS))
        sys.modules.pop("generate", None)

    def canonical(self, text):
        return self.verify.canonical_netlist(text)

    def test_permuted_engine_counters_are_accepted(self):
        original = statements(self.committed)
        self.assertGreater(len([s for s in original if s.startswith("X$")]), 100)
        self.assertRegex(original[first_device(original)],
                         r"^X\$1 \\\$\d+ en__t\d+ vss__t\d+ vss__t\d+ nfet_06v0")
        devices, parasitics, others = [], [], []
        for statement in original:
            if statement.startswith("X$"):
                statement = re.sub(r"^X\$(\d+)", lambda m: f"X${999 - int(m[1])}", statement)
                devices.append(statement)
            elif statement[0] in "RC":
                parasitics.append(statement)
            else:
                others.append(statement)
        relabelled = [
            re.sub(r"__t(\d+)", lambda m: f"__t{999 - int(m[1])}",
                   re.sub(r"\\\$(\d+)", lambda m: f"\\${999 - int(m[1])}", statement))
            for statement in devices + parasitics
        ]
        split = len(devices)
        parasitics = sorted(relabelled[split:], key=lambda statement: statement.split()[1:])
        permuted = "\n".join([others[0], others[1], *relabelled[:split], *parasitics, *others[2:]]) + "\n"
        self.assertNotEqual(permuted, self.committed)
        self.assertEqual(self.canonical(permuted), self.canonical(self.committed))

    def test_changed_device_parameter_is_rejected(self):
        lines = statements(self.committed)
        i = first_device(lines)
        lines[i] = re.sub(r"L=[0-9.]+U", "L=9.9U", lines[i], count=1)
        self.assertNotEqual(lines[i], statements(self.committed)[i])
        self.assertNotEqual(self.canonical("\n".join(lines)), self.canonical(self.committed))

    def test_missing_device_is_rejected(self):
        lines = statements(self.committed)
        del lines[first_device(lines)]
        self.assertNotEqual(self.canonical("\n".join(lines)), self.canonical(self.committed))

    def test_changed_named_net_connection_is_rejected(self):
        lines = statements(self.committed)
        i = first_device(lines)
        tokens = lines[i].split()
        self.assertTrue(tokens[2].startswith("en__t"))
        tokens[2] = "out__t0"
        lines[i] = " ".join(tokens)
        self.assertNotEqual(self.canonical("\n".join(lines)), self.canonical(self.committed))

    def test_renamed_named_net_is_rejected(self):
        lines = [re.sub(r"(?<= )en(?=_| |$)", "ena", statement) for statement in statements(self.committed)]
        self.assertNotEqual(lines, statements(self.committed))
        self.assertNotEqual(self.canonical("\n".join(lines)), self.canonical(self.committed))

    def test_changed_parasitic_is_rejected(self):
        lines = statements(self.committed)
        i = next(i for i, s in enumerate(lines) if s.startswith("R") and "__t" in s)
        lines[i] = re.sub(r"[0-9.]+$", "1.0", lines[i])
        self.assertNotEqual(self.canonical("\n".join(lines)), self.canonical(self.committed))
        del lines[i]
        self.assertNotEqual(self.canonical("\n".join(lines)), self.canonical(self.committed))


if __name__ == "__main__":
    unittest.main()
