"""Antenna repair 3: bridge branch-free portions of the two read nets down from Metal5 to Metal4.

    python antenna_lower.py <third.gds> <fourth.gds>
"""
from pathlib import Path
import sys
import klayout.db as db
from assemble import stream
from layout.gds import save_options as options
from selection_power import LAYERS
source,dest=Path(sys.argv[1]),Path(sys.argv[2])
g=stream(source);top=g.top_cell()
mask={n:db.Region(top.begin_shapes_rec(g.layer(n,0))).merged() for n in LAYERS}
graph=db.LayoutToNetlist('read',g.dbu)
for n,r in mask.items():graph.register(r,str(n));graph.connect(r)
for a,b in zip(LAYERS,LAYERS[1:]):graph.connect(mask[a],mask[b])
graph.extract_netlist()
target={graph.probe_net(mask[36],db.Point(t.text.x,t.text.y)).cluster_id:t.text.string for t in top.shapes(g.layer(36,10)).each() if t.is_text() and t.text.string in ('read','read_b')}
def replace(n,erase,add):
 s=top.shapes(g.layer(n,0));r=(db.Region(s)-erase)|add;s.clear();s.insert(r.merged())
def unfill(n,area):
 hits=[];idx=g.layer(n,4)
 for it in top.begin_shapes_rec_touching(idx,area.bbox()).each():
  sh=it.shape()
  if not (db.Region(sh.polygon.transformed(it.trans()))&area).is_empty():
   assert it.cell().name=='density_fill';hits.append(sh.dup())
 for sh in hits:sh.delete()
r=mask[81];m4=mask[46];via=mask[41];busy=m4.sized(650)|via.sized(620)
removed=db.Region();plates=db.Region();add=db.Region();cuts=db.Region();length={'read':0,'read_b':0}
# Work with drawn top-level wires so no child mask can survive the subtraction.
for poly in db.Region(top.shapes(g.layer(81,0))).merged().each():
 for tile in poly.decompose_trapezoids():
  box=tile.bbox()
  if tile.area()!=box.area():continue
  horizontal=box.width()>box.height();l=box.width() if horizontal else box.height();w=box.height() if horizontal else box.width()
  if l<6000 or w>700:continue
  q=box.center();net=graph.probe_net(r,q)
  if net is None or net.cluster_id not in target:continue
  label=target[net.cluster_id]
  start,end=(box.left,box.right) if horizontal else (box.bottom,box.top)
  center=q.y if horizontal else q.x
  def band(a,b,rad):
   return db.Box(a,center-rad,b,center+rad) if horizontal else db.Box(center-rad,a,center+rad,b)
  clear=db.Region(band(start+1000,end-1000,500))-busy
  # Only full-width clear segments are usable to bridge on the lower layer.
  forbidden=busy&db.Region(band(start+1000,end-1000,500))
  spans=[(start+1000,end-1000)]
  for f in forbidden.each():
   bx=f.bbox();a,b=(bx.left,bx.right) if horizontal else (bx.bottom,bx.top)
   spans=[s for lo,hi in spans for s in [(lo,min(a-400,hi)),(max(b+400,lo),hi)] if s[1]-s[0]>3500]
  for lo,hi in spans:
   lo=((lo+9)//10)*10;hi=(hi//10)*10
   if hi-lo<3500:continue
   segment=db.Region(band(lo,hi,500))
   if not ((r-db.Region(band(start,end,w//2))).sized(510)&segment).is_empty():continue
   if not (segment & add.sized(650)).is_empty():continue
   removed.insert(band(lo+100,hi-100,450))
   add.insert(band(lo-210,hi+210,210))
   for z in (lo,hi):
    plates.insert(band(z-300,z+300,300));cuts.insert(band(z-130,z+130,130))
   length[label]+=hi-lo
replace(81,removed,plates);replace(46,db.Region(),add|plates);replace(41,db.Region(),cuts)
unfill(46,(add|plates).sized(2000));unfill(81,plates.sized(2000))
print(length,cuts.count(),flush=True);g.write(str(dest),options())
