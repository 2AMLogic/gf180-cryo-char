import klayout.db as db
from specimen_banks import rectangle,um
from selection_power import LAYERS

def rects(region):
 for p in region.merged().each():
  for t in p.decompose_trapezoids():
   box=t.bbox()
   if t.area()!=box.area():raise ValueError(box)
   yield box

def detailed_lef(master,labels,public,size,path):
 g=master.layout()
 masks={n:db.Region(master.begin_shapes_rec(g.layer(n,0))).merged() for n in LAYERS}
 l2n=db.LayoutToNetlist(master.name,g.dbu)
 for n,r in masks.items():l2n.register(r,str(n));l2n.connect(r)
 for a,b in zip(LAYERS,LAYERS[1:]):l2n.connect(masks[a],masks[b])
 l2n.extract_netlist()
 metal=LAYERS[::2];names={n:f'Metal{i+1}' for i,n in enumerate(metal)}
 used={n:db.Region() for n in metal}
 rows=['VERSION 5.8 ;','BUSBITCHARS "[]" ;','DIVIDERCHAR "/" ;',f'MACRO {master.name}','  CLASS BLOCK ;','  ORIGIN 0 0 ;',f'  SIZE {um(size[0])} BY {um(size[1])} ;','  SYMMETRY X Y ;']
 for pin in public:
  n,pt=labels[pin];target=l2n.probe_net(masks[n],pt).cluster_id
  rows.extend([f'  PIN {pin}','    DIRECTION INOUT ;','    USE SIGNAL ;','    PORT'])
  window=db.Region(db.Box(pt.x-3360,pt.y-3360,pt.x+3360,pt.y+3360))
  hits=0
  for lev in metal:
   shape=db.Region()
   for box in rects(masks[lev]&window):
    hit=l2n.probe_net(masks[lev],box.center())
    if hit and hit.cluster_id==target:shape.insert(box)
   if shape.is_empty():continue
   hits+=shape.count();used[lev]+=shape
   rows.append(f'      LAYER {names[lev]} ;')
   rows.extend(f'      RECT {rectangle(b)} ;' for b in rects(shape))
  assert hits,pin
  rows+=['    END',f'  END {pin}']
 rows+=['  OBS']
 for lev in metal:
  rows.append(f'    LAYER {names[lev]} ;')
  rows.extend(f'    RECT {rectangle(b)} ;' for b in rects(masks[lev]-used[lev]))
 rows += ['  END',f'END {master.name}','END LIBRARY','']
 path.write_text('\n'.join(rows))
