"""Split a 7T or 9T read ring into two guarded deep-Nwell islands, before fill.

The thin read-switch island moves 18 um left of the ring and receives its own
deep-Nwell pickup, fed from the VRO pin on Metal5. Layer 999/0 reserves the
fill extent and is removed after the fill.

    python island_ring.py <7t|9t> <ro_<kind>_read.gds> <unfilled.gds>
"""
from pathlib import Path
import klayout.db as db
import sys
from assemble import stream
from layout.gds import save_options as options
kind,source,dest=sys.argv[1],Path(sys.argv[2]),Path(sys.argv[3])
org=stream(source)
cell=org.top_cell();cut=-2700;delta=18000
layout=db.Layout();layout.dbu=org.dbu;top=layout.create_cell(cell.name)
left=db.Region(db.Box(-90000,-50000,cut,200000));right=db.Region(db.Box(cut,-50000,90000,200000))
for idx in org.layer_indices():
 info=org.get_info(idx);number=layout.layer(info);new=top.shapes(number)
 if info.datatype==4:continue
 region=db.Region(cell.begin_shapes_rec(idx)).merged()
 if not region.is_empty():
  slices=region&db.Region(db.Box(cut,-50000,cut+1,200000))
  if not slices.is_empty():assert info.layer in (34,42),(info,slices.count())
  revised=(region&left).moved(-delta,0)+(region&right)
  for s in slices.each():
   b=s.bbox();revised.insert(db.Box(cut-delta,b.bottom,cut,b.top))
  new.insert(revised.merged())
 it=cell.begin_shapes_rec(idx)
 while not it.at_end():
  if it.shape().is_text():
   txt=it.shape().text.transformed(it.trans())
   if txt.x<=cut:txt.x-=delta
   new.insert(txt)
  it.next()
def reg(n):return db.Region(top.begin_shapes_rec(layout.layer(n,0))).merged()
def add(n,shape):top.shapes(layout.layer(n,0)).insert(shape)
active,nwell,m1=reg(22),reg(21),reg(34)
guardpins=[]
for group,side in enumerate([left,right]):
 env= ((active+nwell)&side).bbox().enlarged(850)
 deep=env.enlarged(2500)
 if group==0:
  # Thin read-switch island has only NMOS and needs its own deep Nwell pickup.
  deep.right+=3000
  x=env.right+1700
  clear=db.Region()
  for layer in (34,36,42,46,81):clear+=reg(layer).sized(590)
  for y in range(env.bottom+750,env.top-750,100):
   if (db.Region(db.Box(x-270,y-270,x+270,y+270))&clear).is_empty():
    pwr=db.Point(x,y)
    break
  else:raise ValueError('No clear deep-well tap stack')
  pick=db.Box(pwr.x-450,pwr.y-450,pwr.x+450,pwr.y+450)
  add(21,pick.enlarged(650));add(22,pick);add(32,pick.enlarged(160));add(33,db.Box(pwr.x-110,pwr.y-110,pwr.x+110,pwr.y+110))
 else:add(55,db.Region(deep.enlarged(500)))
 add(204,db.Region(env)-nwell);add(12,db.Region(deep))
 inside=deep.enlarged(2500);outside=inside.enlarged(650)
 guard=db.Region(outside)-db.Region(inside)
 add(22,guard);add(31,db.Region(outside.enlarged(200))-db.Region(inside.enlarged(-200)))
 metal=(guard-m1.sized(350)).sized(-120).sized(120)
 add(34,metal)
 for horizontal,off in ((True,outside.bottom+325),(True,outside.top-325),(False,outside.left+325),(False,outside.right-325)):
  start,end=(outside.left,outside.right) if horizontal else (outside.bottom,outside.top)
  for along in range(start+1100,end-1000,1000):
   x,y=(along,off) if horizontal else (off,along)
   c=db.Box(x-110,y-110,x+110,y+110)
   if (db.Region(c.enlarged(100))-metal).is_empty():add(33,c)
 guardpins.append(db.Point(outside.left+325,outside.bottom+1500))
# Reserve M5 for the thin-island deep Nwell bias. Feed it from the external VRO pad.
labels={sh.text.string:db.Point(sh.text.x,sh.text.y) for sh in top.shapes(layout.layer(36,10)).each() if sh.is_text()}
vro=labels['vro']
for point,start in [(pwr,0),(vro,1)]:
 for metal_no in (34,36,42,46,81)[start:]:add(metal_no,db.Box(point.x-270,point.y-270,point.x+270,point.y+270))
 for via in (35,38,40,41)[start:]:add(via,db.Box(point.x-130,point.y-130,point.x+130,point.y+130))
add(81,db.Path([pwr,db.Point(pwr.x,vro.y),vro],450).polygon())
# Both outer rings have labeled access through the common substrate.
top.shapes(layout.layer(34,10)).insert(db.Text('vsub',db.Trans(guardpins[0])))
print('guardpins',guardpins,'supply',pwr,vro,'bbox',top.bbox())
top.shapes(layout.layer(999,0)).insert(top.bbox().enlarged(6200))
layout.write(str(dest),options())
