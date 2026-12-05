"""Cut the bank's dummy metal back from the 22 router pin windows.

The original step was run inline and read the windows from a carrier LEF of
the bank. That LEF's 22 pin rectangles are the windows `place.py` writes, so
this reads them from `windows.json`.

    python trim_landings.py <fourth.gds> <windows.json> <landing.gds> <landing.json>
"""
from pathlib import Path
import json,sys
from assemble import stream
from layout.selection import landing
from layout.gds import save_options
import klayout.db as db
source,windows,dest,report=(Path(a) for a in sys.argv[1:5])
bank=stream(source);c=bank.top_cell();boxes=[db.Box(*rect) for rect in json.loads(windows.read_text()).values()]; assert len(boxes)==22
window=landing.window(boxes,c.bbox(),landing.tracks());before=landing.over_pins(source,boxes,window);landing.trim(bank,bank.cell('density_fill'),window);bank.write(str(dest),save_options());after=landing.over_pins(dest,boxes,window);r=landing.clearance_evidence(before,after,boxes,window,landing.tracks(),{k:30 for k in after['density_percent']},before['pins_with_dummy']);report.write_text(json.dumps(r,indent=2)+'\n');print(r['untrimmed']['pins_with_dummy'],r['trimmed']['pins_with_dummy'],r['trimmed']['density_percent'])
