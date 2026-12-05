"""Antenna repair 1: hop `en_487` from Metal2 to Metal3 over one 2.8 um section.

    python antenna_jumper.py <filled.gds> <first.gds>
"""
from pathlib import Path
import sys
import klayout.db as db
from assemble import stream
from layout.gds import save_options as options
source,dest=Path(sys.argv[1]),Path(sys.argv[2]);g=stream(source);top=g.top_cell()
def metal(n):return db.Region(top.begin_shapes_rec(g.layer(n,0))).merged()
m2=metal(36);m3=metal(42);v2=metal(38)
def box(x,y,h):return db.Box(x-h,y-h,x+h,y+h)
def setroot(n,erase,add):
 sh=top.shapes(g.layer(n,0));r=db.Region(sh);r-=erase;r+=add;sh.clear();sh.insert(r.merged())
def unfill(n,roi):
 it=top.begin_shapes_rec_touching(g.layer(n,4),roi.bbox());hits=[]
 while not it.at_end():
  sh=it.shape()
  if not (db.Region(sh.polygon.transformed(it.trans())) & roi).is_empty():
   assert it.cell().name=='density_fill', it.cell().name
   hits.append(sh.dup())
  it.next()
 for sh in hits:sh.delete()
 return len(hits)
x=3920
for y in range(283360,160000,-560):
 hi=y;lo=y-2800
 column=db.Region(db.Box(x-140,lo,x+140,hi))
 if not (column-m2).is_empty():continue
 keepout=db.Region(db.Box(x-650,lo-650,x+650,hi+650))
 if not (m3&keepout).is_empty() or not (v2&keepout).is_empty():continue
 pads=db.Region(box(x,lo,250))+db.Region(box(x,hi,250))
 wire=db.Region(db.Box(x-210,lo-210,x+210,hi+210))+pads
 original=m2.interacting(db.Region(box(x,y-1400,2)))
 if not ((m2-original)&pads.sized(280)).is_empty():continue
 cut=db.Region(db.Box(x-210,lo+100,x+210,hi-100))
 setroot(36,cut,pads);setroot(42,db.Region(),wire)
 setroot(38,db.Region(),db.Region(box(x,lo,130))+db.Region(box(x,hi,130)))
 print('en_487 M2 to M3 jumper',x,lo,hi,'cleared dummy tiles',unfill(36,pads.sized(2000)),unfill(42,wire.sized(2000)),flush=True)
 break
else:raise ValueError('No legal M3 jumper')
g.write(str(dest),options())
