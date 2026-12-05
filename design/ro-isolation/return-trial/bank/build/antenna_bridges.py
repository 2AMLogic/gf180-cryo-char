"""Antenna repair 2: break the long read and read_b conductors with upper-layer bridges.

    python antenna_bridges.py <first.gds> <third.gds>
"""
from pathlib import Path
import sys
import klayout.db as db
from assemble import stream
from layout.gds import save_options as options
source,dest=Path(sys.argv[1]),Path(sys.argv[2]);g=stream(source);top=g.top_cell()
def metal(n):return db.Region(top.begin_shapes_rec(g.layer(n,0))).merged()
def rect(x,low,high,r):return db.Box(x-r,low,x+r,high)
def addroot(n,removed,added):
 s=top.shapes(g.layer(n,0));r=(db.Region(s)-removed)|added;s.clear();s.insert(r.merged())
def unfill(n,roi):
 idx=g.layer(n,4); it=top.begin_shapes_rec_touching(idx,roi.bbox());hits=[]
 while not it.at_end():
  sh=it.shape()
  if not (db.Region(sh.polygon.transformed(it.trans())) & roi).is_empty():
   assert it.cell().name=='density_fill'
   hits.append(sh.dup())
  it.next()
 for sh in hits:sh.delete()
 return len(hits)
for logical,below,cut,above,x,y0,y1 in [('read',36,38,42,184240,72700,159600),('read',46,41,81,179760,160900,400100),('read_b',46,41,81,174160,84700,400100),('read',46,41,81,21840,70800,400100),('read_b',46,41,81,16240,70200,400100)]:
 lower=metal(below); upper=metal(above); vias=metal(cut)
 # The intermediate wire must contain no branch connection or landing on the lower layer.
 previous=metal(35 if below==36 else 40)
 obstacle=upper.sized(750 if above==81 else 560)|vias.sized(580)|previous.sized(520)
 sleeve=db.Region(rect(x,y0,y1,600))
 plain=db.Region(rect(x,y0,y1,140))
 # The given x only selects a known straight routed segment. Skip every
 # region where a drawn junction or an overlapping device changes its width.
 forbidden=(obstacle & sleeve)|((lower & sleeve)-plain).sized(500)|((plain-lower).sized(500))
 spans=[(y0,y1)]
 for fragment in forbidden.each():
  lo=fragment.bbox().bottom-750;hi=fragment.bbox().top+750
  spans=[part for a,b in spans for part in ((a,min(b,lo)),(max(a,hi),b)) if part[1]-part[0]>=4000]
 if below==46:
  # Retain each long M4 conductor and break it into short isolated sections during fabrication.
  # Only the 2.4 um bridges add Metal5 perimeter to the final net.
  bridges=[]
  for a,b in spans:
   n=max(1,(b-a)//24000); mid=[a+(2*i+1)*(b-a)//(2*n) for i in range(n)]
   bridges.extend((y-1200,y+1200) for y in mid)
  spans=bridges
 removed=db.Region();pads=db.Region();wires=db.Region();cuts=db.Region()
 for a,b in spans:
  lo=((a+9)//10)*10;hi=(b//10)*10
  if hi-lo<1900:continue
  removed.insert(rect(x,lo+100,hi-100,180))
  for y in (lo,hi):
   pads.insert(rect(x,y-300,y+300,300));cuts.insert(rect(x,y-130,y+130,130))
  width=250 if above==81 else 210
  wires.insert(rect(x,lo-width,hi+width,width))
 if cuts.is_empty():continue
 addroot(below,removed,pads);addroot(cut,db.Region(),cuts);addroot(above,db.Region(),wires|pads)
 fill=unfill(below,pads.sized(2000))+unfill(above,(wires|pads).sized(2000))
 print(logical,below,'to',above,'at x',x,'relieved nm',sum(b-a for a,b in spans),'cuts',cuts.size(),'fill',fill,flush=True)
g.write(str(dest),options())
