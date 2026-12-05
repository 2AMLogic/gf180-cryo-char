"""Place the eight isolated cores and their level shifters, and write the router inputs.

Each island is flattened into one master with its own dummy fill removed; the
bank is filled once after routing. The 21 pins of the earlier oscillator bank
keep their socket windows and `vsub` is added. Writes `placed.gds`,
`bank.def`, `lef/`, `pins.json` and `windows.json` (the 22 Metal2 windows).

    python place.py <island-dir> <tech.lef> <socket.json> <out-dir>
"""
from pathlib import Path
import math,json,re,shutil,sys
import klayout.db as db
from assemble import stream
from specimen_banks import write_lef
from layout.gds import save_options as options
src,tech_lef,socket,out=(Path(a) for a in sys.argv[1:5])
lib=out/'lef';lib.mkdir(exist_ok=True)
shutil.copyfile(tech_lef,lib/'tech.lef')
g=db.Layout();g.dbu=0.001;top=g.create_cell('ro_bank')
sockets={}
for k in ('7t','9t','12t','shifter'):
 fn=f'ro_{k}_island.gds' if k!='shifter' else 'efuse_ls_islands.gds'
 srcg=stream(src/fn);orig=srcg.top_cell();orig.flatten(True)
 # Defer dummy fill to the integrated bank. Keep every drawn mask and labeled pin.
 for lay in srcg.layer_indices():
  if srcg.get_info(lay).datatype==4:srcg.clear_layer(lay)
 bounds=orig.bbox();trans=db.Trans(-bounds.left+500,-bounds.bottom+500)
 master=g.create_cell('isolated_'+k)
 labels={}
 for lay in srcg.layer_indices():
  info=srcg.get_info(lay);dst=master.shapes(g.layer(info))
  for sh in orig.shapes(lay).each():
   if sh.is_text():
    text=sh.text.transformed(trans)
    if info.datatype==10:labels[text.string]=(info.layer,db.Point(text.x,text.y))
   else:dst.insert(sh,trans)
 public=('in','out','vdd33','vprog','vss','vsub') if k=='shifter' else ('en','rx','read','read_b','vro','vss','vsub')
 pins={}
 # Move the access site along the connected conductor if the center label is on a corner.
 for pin in public:
  number,pt=labels[pin]
  reg=db.Region(master.begin_shapes_rec(g.layer(number,0))).merged()
  box=None
  for half in (230,200,160,135,115):
   for dx,dy in ((0,0),(80,0),(-80,0),(0,-80),(0,80),(140,0),(-140,0)):
    cand=db.Box(pt.x+dx-half,pt.y+dy-half,pt.x+dx+half,pt.y+dy+half)
    if (db.Region(cand)-reg).is_empty(): box=cand;break
   if box:break
  if not box:raise ValueError((k,pin,pt,number))
  pins[pin]={'layer':number,'rect_nm':[box.left,box.bottom,box.right,box.top]}
 sz=(bounds.width()+1000,bounds.height()+1000)
 sockets[k]={'width_nm':sz[0],'height_nm':sz[1],'pins':pins,'master':master.name}
 from abstract import detailed_lef
 detailed_lef(master,labels,public,sz,lib/(master.name+'.lef'))
 # Use regular signal routes for both body rails during focused interconnect checks.
 fp=lib/(master.name+'.lef');s=fp.read_text();fp.write_text(s.replace('USE POWER ;','USE SIGNAL ;'))
# Two columns with four shelves. Shifters sit next to their source oscillator.
# Keep this experiment separate from the existing bank's published socket.
mapping={482:'7t',483:'9t',484:'9t',487:'12t',994:'7t',995:'9t',996:'9t',999:'12t'}
def snap(x):return math.ceil(x/560)*560
place={}
width=max(v['width_nm'] for k,v in sockets.items() if k!='shifter')
col_w=snap(width+sockets['shifter']['width_nm']+18000)
for col,codes in enumerate([(482,483,484,487),(994,995,996,999)]):
 y=6500
 for code in codes:
  k=mapping[code]
  x=snap(7000+col*col_w);y=snap(y)
  place[f'core_{code}']=(k,x,y)
  place[f'shift_{code}']=('shifter',snap(x+width+6000),y)
  y+=max(sockets[k]['height_nm'],sockets['shifter']['height_nm'])+5000
W=snap(col_w*2+6000);H=snap(y+7000)
components=[]
for name,(kind,x,y0) in place.items():
 m=g.cell(sockets[kind]['master']);top.insert(db.CellInstArray(m.cell_index(),db.Trans(x,y0)))
 components.append(f'    - {name} {m.name} + FIXED ( {2*x} {2*y0} ) N ;')
nets={}
def link(name,inst,pin):nets.setdefault(name,[]).append(f'( {inst} {pin} )')
for code,k in mapping.items():
 c=f'core_{code}';s=f'shift_{code}'
 for key in ('read','read_b','vro','vss','vsub'):link(key,c,key)
 for key,net in [('in',f'rx_{code}'),('out',f'ro_clk_{code}'),('vdd33','vro'),('vprog','vprog'),('vss','vss'),('vsub','vsub')]:link(net,s,key)
 link(f'en_{code}',c,'en');link(f'rx_{code}',c,'rx')
published=[n for n in nets if not n.startswith('rx_')]
pins=[]
required=json.loads(socket.read_text())
assert set(published)-{'vsub'}==set(required)
required['vsub']={'center_nm':[152000,403360],'rect_nm':[151500,402860,152500,403860]}
for name in published:
 data=required[name];cx,cy=data['center_nm'];x0,y0,x1,y1=data['rect_nm']
 pins.append(f'    - {name} + NET {name} + DIRECTION INOUT + USE SIGNAL + PORT + LAYER Metal2 ( {2*(x0-cx)} {2*(y0-cy)} ) ( {2*(x1-cx)} {2*(y1-cy)} ) + FIXED ( {2*cx} {2*cy} ) N ;')
 top.shapes(g.layer(36,0)).insert(db.Box(x0,y0,x1,y1));top.shapes(g.layer(36,10)).insert(db.Text(name,db.Trans(cx,cy)))
 link(name,'PIN',name)
defined=[]
for name,ends in sorted(nets.items()):defined.append('    - '+name+' '+' '.join(ends)+' + USE SIGNAL ;')
lines=['VERSION 5.8 ;','DIVIDERCHAR "/" ;','BUSBITCHARS "[]" ;','DESIGN ro_bank ;','UNITS DISTANCE MICRONS 2000 ;',f'DIEAREA ( 0 0 ) ( {W*2} {H*2} ) ;']
for ln in range(1,6):
 for axis,dim in [('X',W),('Y',H)]:
  lines.append(f'TRACKS {axis} 1120 DO {dim//560} STEP 1120 LAYER Metal{ln} ;')
for sec,vals in [('COMPONENTS',components),('PINS',pins),('NETS',defined)]:
 lines.extend([f'{sec} {len(vals)} ;',*vals,'END '+sec])
lines.append('END DESIGN')
(out/'bank.def').write_text('\n'.join(lines)+'\n');g.write(str(out/'placed.gds'),options())
(out/'pins.json').write_text(json.dumps({'sockets':sockets,'placements':place,'nets':nets,'outline':[W,H]},indent=2))
(out/'windows.json').write_text(json.dumps({name:required[name]['rect_nm'] for name in sorted(published)},indent=2)+'\n')
print(W,H,len(nets),len(published))
