"""Check that the carrier's router input and its archive validators select the same nets.

The trial driver's `router_input` selects the nets a stage's router is given, and the
isolated-FET and decoder stages' `carried` select the nets their archive must hold. A
difference between the two lets a route the router drew fail its own installation, so
each check reads one DEF through both. The committed carrier input, the route archives
and the parents reconstructed from them stand in for a stream, with the fixed-metal
extraction stubbed: no OpenROAD, technology LEF or replay parent is needed. Each stage's
entry in `STAGES` names the driver that validates its archive, the archive, the nets it
routes and the nets fixed before it there."""

import gzip
from pathlib import Path
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "flow/shuttle-stream"))
import decoder_routes  # noqa: E402
import isofet_routes  # noqa: E402
import trial_route  # noqa: E402
from prepare_carrier import section, write_section  # noqa: E402

DEVICE = ROOT / "flow/shuttle-stream/device-carrier"
PLACED = gzip.decompress((DEVICE / "input.def.gz").read_bytes()).decode()
STAGES = {
    "isolated-fets": (isofet_routes, "isofet-routes.def.gz", 64, 428),
    "decoder": (decoder_routes, "decoder-routes.def.gz", 90, 492),
}
ARCHIVES = {
    stage: section(gzip.decompress((DEVICE / name).read_bytes()).decode(), "NETS")
    for stage, (_, name, _, _) in STAGES.items()
}


def carrier(nets):
    """The committed carrier input holding `nets` in place of its own: a router input is
    prepared from a whole DEF, and an archive holds a NETS section alone."""
    return write_section(PLACED, "NETS", nets)


def prepared(text, stage):
    """The trial driver's router input for `stage` on `text`, without the fixed metal."""
    with mock.patch.object(trial_route, "fixed_metal", return_value={}):
        return trial_route.router_input(text, stage, None, None)


def assert_net_entries_equal(case, selected, expected):
    """Compare entries by name without asking unittest to diff route geometry."""
    for name, entry in expected.items():
        case.assertTrue(selected[name] == entry, f"Router entry differs for net {name}")


def open_nets(carried):
    """The nets of a validator's selection that the stage has not fixed, in its order."""
    return [name for name, entry in carried.items() if "+ FIXED " not in entry]


def drawn(archive):
    """The nets the archive holds as the stage routed them, in its order."""
    return [name for name, entry in archive.items() if " + ROUTED " in entry]


def parent_of(archive):
    """The net entries the stage started from: each fixed net as the archive holds it, and
    each routed net as the declaration its route was drawn on."""
    return {
        name: entry.split(" + ROUTED ", 1)[0].rstrip() if " + ROUTED " in entry else entry
        for name, entry in archive.items()
    }


class StageSelection(unittest.TestCase):
    def test_the_router_input_and_the_validator_select_the_same_nets_in_the_same_order(self):
        placed = section(PLACED, "NETS")
        for stage, (driver, _, _, _) in STAGES.items():
            for source, nets in (("carrier input", placed), ("route archive", ARCHIVES[stage])):
                with self.subTest(stage=stage, source=source):
                    subset, new = prepared(carrier(nets), stage)
                    selected = section(subset, "NETS")
                    carried = driver.carried(nets)
                    self.assertEqual(
                        list(selected),
                        list(carried),
                        "Router net order differs from validator",
                    )
                    assert_net_entries_equal(self, selected, carried)
                    self.assertEqual(new, open_nets(carried))

    def test_the_carrier_input_covers_the_stages_own_nets_and_the_archive_the_nets_fixed_before_it(self):
        placed = section(PLACED, "NETS")
        self.assertFalse(any("+ FIXED " in entry for entry in placed.values()))
        for stage, (driver, _, routed, fixed) in STAGES.items():
            with self.subTest(stage=stage):
                on_input = driver.carried(placed)
                on_archive = driver.carried(ARCHIVES[stage])
                self.assertEqual((len(on_input), len(open_nets(on_input))), (routed, routed))
                self.assertEqual((len(on_archive), len(open_nets(on_archive))), (routed + fixed, routed))
                self.assertEqual(sorted(open_nets(on_input)), sorted(drawn(ARCHIVES[stage])))


class ArchiveInstallation(unittest.TestCase):
    def test_the_router_selects_the_archives_nets_and_the_install_fixes_the_nets_it_routed(self):
        for stage, (driver, _, routed, _) in STAGES.items():
            with self.subTest(stage=stage):
                archive = ARCHIVES[stage]
                before = parent_of(archive)
                subset, new = prepared(carrier(before), stage)
                selected = section(subset, "NETS")
                self.assertEqual(
                    list(selected),
                    list(archive),
                    "Router net order differs from archive",
                )
                assert_net_entries_equal(self, selected, before)
                self.assertEqual(new, drawn(archive))
                self.assertEqual(len(new), routed)
                nets = dict(before)
                self.assertEqual(driver.install(nets, archive), sorted(new))
                self.assertEqual(
                    nets,
                    {
                        name: entry.replace(" + ROUTED ", " + FIXED ", 1) if " + ROUTED " in entry else entry
                        for name, entry in archive.items()
                    },
                )


if __name__ == "__main__":
    unittest.main()
