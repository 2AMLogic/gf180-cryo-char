"""Draw the detailed routes of a routed DEF on the placed bank.

    python stream_bank.py <route-dir> <routed.def> <gf180mcu.lyt>

Reads `placed.gds` and `lef/` from the route directory and writes `wired.gds`.
"""
from pathlib import Path
import sys
import klayout.db as db
from assemble import route_masks,on_stream_grid,STACK,stream
from layout.carrier import lef_files_in
from layout.gds import save_options as options
p,routed,tech=(Path(a) for a in sys.argv[1:4])
g=stream(p/'placed.gds');top=g.top_cell()
masks=route_masks(routed,tech,lefs=lef_files_in(p/'lef'))
for n,r in masks.items():top.shapes(g.layer(STACK[n],0)).insert(on_stream_grid(n,r))
g.write(str(p/'wired.gds'),options())
