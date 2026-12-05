"""Split the level shifter into two guarded deep-Nwell islands, before fill.

The output half moves 18 um right; the Metal2 crossings are extended over the
gap. Layer 999/0 reserves the fill extent and is removed after the fill.

    python island_shifter.py <efuse_ls.gds> <unfilled.gds>
"""
from pathlib import Path
import sys
import klayout.db as db
from assemble import stream
from layout.gds import save_options as options
source,dest=Path(sys.argv[1]),Path(sys.argv[2])
org=stream(source)
cell=org.top_cell();cut=4700;delta=18000
layout=db.Layout();layout.dbu=org.dbu
top=layout.create_cell('efuse_ls')
left=db.Region(db.Box(-50000,-50000,cut,50000));right=db.Region(db.Box(cut,-50000,100000,50000))
for idx in org.layer_indices():
 info=org.get_info(idx);number=layout.layer(info);new=top.shapes(number)
 if info.datatype==4:continue
 region=db.Region(cell.begin_shapes_rec(idx)).merged()
 if not region.is_empty():
  crossings=region&db.Region(db.Box(cut,-50000,cut+1,50000))
  if not crossings.is_empty():assert (info.layer,info.datatype)==(36,0),info
  result=(region & left)+(region & right).moved(delta,0)
  for island in crossings.each():
   b=island.bbox();result.insert(db.Box(cut,b.bottom,cut+delta,b.top))
  new.insert(result.merged())
 it=cell.begin_shapes_rec(idx)
 while not it.at_end():
  if it.shape().is_text():
   text=it.shape().text.transformed(it.trans())
   if text.x>cut:text.x+=delta
   new.insert(text)
  it.next()
def rr(n):return db.Region(top.begin_shapes_rec(layout.layer(n,0))).merged()
def add(n,reg):top.shapes(layout.layer(n,0)).insert(reg)
active,nw=rr(22),rr(21)
guards=[]
pockets=[]
for zone in (left,right):
 # Both sides of the gap contain no active diffusion or Nwell.
 envelope=((active+nw)&zone).bbox().enlarged(850)
 dw=envelope.enlarged(2500);ib=dw.enlarged(2500);ob=ib.enlarged(650)
 ring=db.Region(ob)-db.Region(ib);imp=db.Region(ob.enlarged(200))-db.Region(ib.enlarged(-200))
 print('well',dw,'guard',ob,'M1 clearance conflicts',(ring&rr(34).sized(230)).area())
 add(204,db.Region(envelope)-nw);add(12,db.Region(dw));add(22,ring);add(31,imp);add(34,ring)
 for horizontal,off in ((True,ob.bottom+325),(True,ob.top-325),(False,ob.left+325),(False,ob.right-325)):
  a,b=(ob.left,ob.right) if horizontal else (ob.bottom,ob.top)
  for along in range(a+1100,b-1000,800):
   x,y=(along,off) if horizontal else (off,along)
   add(33,db.Box(x-110,y-110,x+110,y+110))
 if len(guards):add(55,db.Region(dw.enlarged(500)))
 guards.append(ob)
a,b=guards
add(34,db.Box(a.right-325,600,b.left+325,1000))
top.shapes(layout.layer(34,10)).insert(db.Text('vsub',db.Trans(a.left+325,800)))
print('extent',top.bbox())
# Reserve a 6 um density fill border similar to the ring masters.
top.shapes(layout.layer(999,0)).insert(top.bbox().enlarged(6000))
layout.write(str(dest),options())
