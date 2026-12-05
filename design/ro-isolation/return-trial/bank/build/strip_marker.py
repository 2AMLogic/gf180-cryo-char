"""Remove the fill-extent marker (layer 999/0) from a filled island.

    python strip_marker.py <filled.gds> <island.gds>
"""
from pathlib import Path
import sys
from assemble import stream
from layout.gds import save_options as options
g=stream(Path(sys.argv[1]));g.clear_layer(g.layer(999,0));g.write(sys.argv[2],options())
