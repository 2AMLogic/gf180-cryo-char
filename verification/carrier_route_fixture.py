"""Rebuild fresh carrier NETS dictionaries from the committed routing stages."""

import gzip
import sys
from pathlib import Path

FLOW = Path(__file__).resolve().parents[1] / "flow/shuttle-stream"
sys.path.insert(0, str(FLOW))
from fixture_routes import install
from prepare_carrier import section

CARRIER = FLOW / "device-carrier"


def stage_routes(folder):
    """Read a stage's archived routes before they are fixed into the parent."""
    with gzip.open(FLOW / folder / "routes.def.gz", "rt") as f:
        return section(f.read(), "NETS")


def receiver_nets():
    """Overlay the fixed receiver routes on the original placement."""
    with gzip.open(CARRIER / "input.def.gz", "rt") as f:
        nets = section(f.read(), "NETS")
    receiver = section((CARRIER / "receiver-routes.def").read_text(), "NETS")
    for name, entry in receiver.items():
        nets[name] = entry.replace("+ ROUTED ", "+ FIXED ", 1)
    return nets


def pad_control_nets():
    """Install the archived pad controls on a fresh receiver parent."""
    nets = receiver_nets()
    install(nets, stage_routes("pad-control-routing"))
    return nets
