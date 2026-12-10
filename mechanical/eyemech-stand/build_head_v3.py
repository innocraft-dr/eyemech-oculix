"""Printable fixed visor enclosure, based on the actual EyeMech frame.
Units mm. Frame hole-pattern center is XY zero; frame underside is Z=3.
No generated illustration is used as geometry. User: mechanism H~65, PCB~64x28.
"""
from pathlib import Path
import sys, json, zipfile, xml.etree.ElementTree as ET
import numpy as np
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'.deps'))
import manifold3d as md
import trimesh
from shapely.geometry import Polygon, Point
from shapely.ops import unary_union
from shapely.geometry.polygon import orient
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
sys.stdout.reconfigure(encoding='utf-8')
OUT=ROOT/'head-v3'; OUT.mkdir(exist_ok=True)
ASM=OUT/'assembly'; ASM.mkdir(exist_ok=True)
P={'mechanism_height_user_mm':65,'pcb_size_user_mm':[64,28],
   'wall_mm':3,'frame_raise_mm':3,'split_z_mm':14,'seam_gap_mm':.3,
   'board_center_xy_mm':[0,82],'board_standoff_min_mm':5,
   'front_opening_clear_at_midheight_mm':156.72,
   'front_opening_height_mm':71,'i2c_design_target_cm':[20,50]}
(OUT/'parameters.json').write_text(json.dumps(P,indent=2),encoding='utf-8')
survey=json.loads((ROOT/'v2/geometry-verification.json').read_text(encoding='utf-8'))
npz=np.load(ROOT/'references/frame.npz'); v=npz['vertices']; f=npz['faces']
center=np.array(survey['pattern_center_in_centered_mesh'])
fv=v-center;fv[:,2]+=P['frame_raise_mm']
frame=trimesh.Trimesh(fv,f,process=True)
holes=np.array([h['center'] for h in survey['bottom_holes']])[:,:2]-center[:2]

def solid(mesh):
    return md.Manifold(md.Mesh(np.asarray(mesh.vertices,dtype=np.float32),np.asarray(mesh.faces,dtype=np.uint32)))
def mesh_of(s):
    assert str(s.status())=='Error.NoError',str(s.status())
    m=s.to_mesh()
    return trimesh.Trimesh(np.asarray(m.vert_properties)[:,:3],np.asarray(m.tri_verts),process=True)
def cube(a,b):
    a=np.array(a);b=np.array(b)
    return md.Manifold.cube(tuple(b-a)).translate(tuple(a))
def cz(x,y,z,r,h,n=48):
    return md.Manifold.cylinder(h,r,r,n).translate((x,y,z))
def cy(x,y,z,r,h,n=48):
    return md.Manifold.cylinder(h,r,r,n).rotate((-90,0,0)).translate((x,y,z))
def cx(x,y,z,r,h,n=48):
    return md.Manifold.cylinder(h,r,r,n).rotate((0,90,0)).translate((x,y,z))
def xy_extrude(poly,h,z=0):
    contours=[np.asarray(orient(poly,sign=1).exterior.coords)[:-1]]
    return md.Manifold.extrude(md.CrossSection(contours),h).translate((0,0,z))
def capsule_xy(x,y,length,width,h,z=0):
    d=(length-width)/2
    return (cz(x-d,y,z,width/2,h)+cz(x+d,y,z,width/2,h)).hull()
def capsule_xz(x,y,z,length,height,depth):
    d=(length-height)/2
    return (cy(x-d,y,z,height/2,depth)+cy(x+d,y,z,height/2,depth)).hull()

def arc(cx,cz,r,a,b,n):
    angles=np.linspace(np.radians(a),np.radians(b),n)
    return np.column_stack((cx+r*np.cos(angles),cz+r*np.sin(angles)))
# Broad curved temples and brow; flat underside permits support-free carrier printing.
profile=np.vstack((arc(79,9,9,-90,0,10),arc(53,50,35,0,90,25),
                   arc(-53,50,35,90,180,25),arc(-79,9,9,180,270,10)))
stations=[(-58,.97,1),(-43,1,1),(64,1,1),(105,.84,.92)]
def section(sx,sz,inset=0):
    poly=Polygon(profile*np.array([sx,sz]))
    if inset: poly=poly.buffer(-inset,join_style=2)
    a=np.asarray(orient(poly,sign=1).exterior.coords)[:-1]
    # Keep vertex indexing identical between rings.
    k=np.lexsort((a[:,0],a[:,1]))[0];return np.roll(a,-k,axis=0)
def loft(rings):
    n=len(rings[0][1]);vv=[];ff=[]
    assert all(len(p)==n for _,p in rings)
    for y,p in rings:vv.extend([[x,y,z] for x,z in p])
    for j in range(len(rings)-1):
        for i in range(n):
            a=j*n+i;b=j*n+(i+1)%n;c=b+n;d=a+n
            ff.extend([[a,b,c],[a,c,d]])
    for j,reverse in [(0,True),(len(rings)-1,False)]:
        base=j*n
        for i in range(1,n-1):
            tri=[base,base+i,base+i+1];ff.append(tri[::-1] if reverse else tri)
    m=trimesh.Trimesh(vv,ff,process=True)
    if m.volume<0:m.invert()
    assert m.is_watertight and m.is_winding_consistent
    return solid(m)
outer=loft([(y,section(sx,sz)) for y,sx,sz in stations])
rear_t=(102-64)/(105-64)
inner_stations=[(-65,.97,1),(-43,1,1),(64,1,1),(102,1-.16*rear_t,1-.08*rear_t)]
inner=loft([(y,section(sx,sz,3)) for y,sx,sz in inner_stations])
shell=outer-inner
base=shell^cube((-100,-70,-.01),(100,110,14))
hood=shell^cube((-100,-70,14.3),(100,110,100))

# Open underside beneath frame; only the four supports and narrow arms remain.
base-=cube((-73.7,-41.643,-.1),(73.7,55.357,3.05))
for x,y in holes:
    side=82 if x>0 else -82
    arm=(cz(float(x),float(y),0,4,3)+cz(side,float(y),0,4,3)).hull()
    base+=arm+cz(float(x),float(y),0,5.5,3)
    base-=cz(float(x),float(y),-.1,2.2,3.3)

# Reliefs use actual underside slots, not assumed positions.
planar=f[np.all(np.isclose(v[f,2],v[:,2].min(),atol=.0001),axis=1)]
surface=unary_union([Polygon(v[t,:2]) for t in planar if Polygon(v[t,:2]).area>1e-10])
slot_report=[]
for poly in ([surface] if surface.geom_type=='Polygon' else surface.geoms):
    for ring in poly.interiors:
        opening=Polygon(ring)
        if any(opening.distance(Point(*h['center'][:2]))<.001 for h in survey['bottom_holes']):continue
        # Small latch/retainer apertures; broad openings remain open except support arms.
        if opening.area>500:continue
        p=opening.buffer(.5)
        from shapely.affinity import translate
        p=translate(p,xoff=-center[0],yoff=-center[1])
        cut=xy_extrude(p,3.3,-.1)
        removed=float((base^cut).volume())
        if removed>.001:base-=cut;slot_report.append(removed)

# Side-facing screws: lower carrier has nut pockets; removable hood has clearance holes.
for side in [-1,1]:
    for y in [-25,50]:
        peg=cube((78.5,y-5,0),(84.5,y+5,24))
        peg-=cx(78.3,y,20,1.7,10)
        peg-=cx(78.3,y,20,5.7/(2*np.cos(np.pi/6)),2.9,n=6)
        if side<0:peg=peg.mirror((1,0,0))
        base+=peg
        hole=cx(78,y,20,1.7,12)
        if side<0:hole=hole.mirror((1,0,0))
        hood-=hole

# Four adjustable mounting windows for spacers under the user's 64 x 28 PCB.
# M2.5 screws and >=9 mm washers bridge each 6 mm wide window.
for x in [-27,27]:
    for y in [72,92]:base-=capsule_xy(x,y,12,6,3.3,-.1)

# Low rear cable opening and two slots for a strain-relief cable tie.
port=capsule_xz(49,99,11.5,18,10,8)
base-=port;hood-=port
for x in [44,54]:base-=cube((x-1.6,81,-.1),(x+1.6,89,3.3))
# Rear ventilation slots, cut through tapered rear cap.
for z,length in [(43,56),(52,64),(61,56)]:
    hood-=capsule_xz(0,99,z,length,3.2,8)

# Flat removable front bezel. Wide open visor avoids inventing exact eye-center positions.
front_profile=section(.97,1)
mask=loft([(-62,front_profile),(-58.3,front_profile)])
aperture=np.asarray(orient(Polygon(front_profile).buffer(-7,join_style=2),sign=1).exterior.coords)[:-1]
mask-=loft([(-63,aperture),(-57,aperture)])
for x in [-81.5,81.5]:
    for z in [25,55]:
        boss=cy(x,-58,z,4.2,10)
        boss-=cy(x,-58.1,z,1.7,10.3)
        boss-=cy(x,-50.7,z,5.7/(2*np.cos(np.pi/6)),2.9,n=6)
        hood+=boss
        mask-=cy(x,-62.1,z,1.7,4)

def body_count(m):
    p=list(range(len(m.vertices)))
    def find(i):
        while p[i]!=i:p[i]=p[p[i]];i=p[i]
        return i
    for a,b,c in m.faces:
        a,b,c=map(int,(a,b,c));r=find(a);p[find(b)]=r;p[find(c)]=r
    return len({find(int(i)) for i in np.unique(m.faces)})
def check_mesh(m):
    return {'watertight':bool(m.is_watertight),'consistent_winding':bool(m.is_winding_consistent),
            'bodies':body_count(m),'volume_mm3':float(m.volume),'bounds_mm':m.bounds.tolist(),'triangles':len(m.faces)}
parts={};checks={}
for name,obj in [('01-carrier',base),('02-hood',hood),('03-visor',mask)]:
    m=mesh_of(obj);c=check_mesh(m)
    print(name,c,flush=True)
    assert c['watertight'] and c['consistent_winding'] and c['bodies']==1 and c['volume_mm3']>0
    m.export(ASM/(name+'.stl'));parts[name]=m
    printable=m.copy()
    if name=='02-hood':
        printable.vertices=np.column_stack((m.vertices[:,0],m.vertices[:,2],105-m.vertices[:,1]))
    elif name=='03-visor':
        printable.vertices=np.column_stack((m.vertices[:,0],-m.vertices[:,2],m.vertices[:,1]+62))
    printable.export(OUT/(name+'-PRINT.stl'))
    reread=trimesh.load(OUT/(name+'-PRINT.stl'),force='mesh');checks[name]=check_mesh(reread)
    assert checks[name]['watertight'] and checks[name]['consistent_winding'] and checks[name]['bodies']==1

frame_solid=solid(frame)
intersections={name:float((s^frame_solid).volume()) for name,s in [('carrier',base),('hood',hood),('visor',mask)]}
print('Frame overlaps:',intersections,flush=True)
assert all(abs(x)<.01 for x in intersections.values())
pair_overlaps={'carrier_hood':float((base^hood).volume()),'hood_visor':float((hood^mask).volume()),'carrier_visor':float((base^mask).volume())}
print('Part overlaps:',pair_overlaps,flush=True)
assert all(abs(x)<.01 for x in pair_overlaps.values())
pcb=trimesh.creation.box((64,28,1.6));pcb.apply_translation((0,82,8.8))
pcb_solid=solid(pcb)
pcb_overlaps={name:float((s^pcb_solid).volume()) for name,s in [('carrier',base),('hood',hood)]}
assert all(abs(x)<.01 for x in pcb_overlaps.values())
adapter=trimesh.load(ROOT/'v2/adapter-spider-v2-FIT-PROTOTYPE.stl',force='mesh');adapter.apply_translation((0,0,-28))
adapter_overlap=float((base^solid(adapter)).volume());assert abs(adapter_overlap)<.01
reserve=cube((-75.7,-50,3.01),(75.7,60,68))
reserve_overlap=float((hood^reserve).volume())
assert abs(reserve_overlap)<.01
report={'parameters':P,'source_frame':survey['source_files'],'frame_holes_mm':holes.tolist(),
        'exports':checks,'frame_overlap_mm3':intersections,'part_overlap_mm3':pair_overlaps,
        'pcb_bare_board_overlap_mm3':pcb_overlaps,'adapter_carrier_overlap_mm3':adapter_overlap,
        'slot_relief_removed_mm3':slot_report,'head_size_mm':[176,167,85],
        'conservative_hood_clearance_box_mm':[[-75.7,-50,3.01],[75.7,60,68]],
        'hood_clearance_box_overlap_mm3':reserve_overlap,
        'limits':['Full moving assembly is not supplied in assembled coordinates in the reviewed print plates.',
                  '65 mm height and PCB 64 x 28 mm are approximate user measurements.',
                  'No collision check of moving linkage, eye camera, connectors, wires or screw heads.',
                  'PCB slots accept a range of hole positions; verify actual hole pattern and component clearance.',
                  'No structural or stand stability load test. Physical fit required.']}
(OUT/'verification.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')

# Deterministic CAD previews. Reference eye hemispheres are shown only as pose guides.
SOURCE=(ROOT / survey['source_directory']);ns={'m':'http://schemas.microsoft.com/3dmanufacturing/core/2015/02'}
audit=[]
for p in sorted(SOURCE.glob('*.3mf')):
    with zipfile.ZipFile(p) as z:
        t=ET.fromstring(z.read('3D/3dmodel.model'))
        audit.append({'file':p.name,'mesh_count':len(t.findall('m:resources/m:object/m:mesh',ns)),
                      'build_items':len(t.findall('m:build/m:item',ns))})
(OUT/'source-inventory.json').write_text(json.dumps(audit,indent=2,ensure_ascii=False),encoding='utf-8')

colors={'01-carrier':'#394d5b','02-hood':'#d5dde1','03-visor':'#344552'}
def add_mesh(ax,m,color,alpha=1):
    normals=m.face_normals; light=np.array([-.4,-.6,.7]);light/=np.linalg.norm(light)
    shades=.66+.34*np.maximum(0,normals@light)
    from matplotlib.colors import to_rgb
    rgb=np.array(to_rgb(color)); fc=np.column_stack([np.clip(shades[:,None]*rgb,0,1),np.full(len(shades),alpha)])
    ax.add_collection3d(Poly3DCollection(m.vertices[m.faces],facecolors=fc,edgecolors='none',zsort='average'))
def setup(ax,elev,azim):
    ax.set_xlim(-100,100);ax.set_ylim(-77,125);ax.set_zlim(-32,130)
    ax.set_box_aspect((200,202,162));ax.view_init(elev=elev,azim=azim);ax.set_axis_off()

fig=plt.figure(figsize=(15,9),facecolor='#f4f6f8')
ax=fig.add_subplot(121,projection='3d');setup(ax,21,-60)
for name,m in parts.items():add_mesh(ax,m,colors[name])
add_mesh(ax,adapter,'#1c86b1');add_mesh(ax,frame,'#7c8d98')
ax.set_title('Złożenie • nieruchoma głowa',fontsize=14,pad=0)
ax=fig.add_subplot(122,projection='3d');setup(ax,32,42)
for name,m in parts.items():
    shifted=m.copy()
    if name=='02-hood':shifted.apply_translation((0,0,37))
    if name=='03-visor':shifted.apply_translation((0,-12,0))
    add_mesh(ax,shifted,colors[name])
add_mesh(ax,frame,'#7c8d98');add_mesh(ax,pcb,'#178b72');add_mesh(ax,adapter,'#1c86b1')
ax.set_title('Dostęp serwisowy • płytka 64 × 28 mm',fontsize=14,pad=0)
fig.suptitle('EyeMech ε3.2 / V3 — model obudowy do druku',fontsize=23,fontweight='bold',y=.95)
fig.text(.5,.88,'176 × 167 × 85 mm  |  trzy części  |  mocowanie 47 × 57,214 mm  |  bez obrotu głowy',ha='center',fontsize=13,color='#536576')
fig.text(.5,.07,'Widoki utworzone z tych samych siatek, które zapisano w STL. Pokazano oryginalną ramę; ruchome części pominięto.',ha='center',fontsize=10,color='#536576')
fig.text(.5,.035,'Wersja do przymiarki: sprawdzić ruch oczu i powiek, kamerę, złącza oraz przewody przed użyciem na pokazie.',ha='center',fontsize=10,color='#536576')
fig.subplots_adjust(left=.01,right=.99,bottom=.1,top=.84,wspace=0)
fig.savefig(OUT/'head-v3-cad.png',dpi=150);plt.close(fig)

fig,axs=plt.subplots(1,3,figsize=(15,6),facecolor='white')
for ax,axes,title in zip(axs,[(0,2),(1,2),(0,1)],['Przód','Bok','Płyta dolna / rozmieszczenie']):
    from matplotlib.collections import PolyCollection
    chosen=parts if axes!=(0,1) else {'01-carrier':parts['01-carrier']}
    for name,m in chosen.items():
        hull=trimesh.Trimesh(m.vertices,m.faces,process=False)
        ax.add_collection(PolyCollection(hull.vertices[hull.faces][:,:,axes],facecolors=colors[name],edgecolors='none',alpha=.5))
    if axes==(0,1):
        from matplotlib.patches import Rectangle,Circle
        ax.add_patch(Rectangle((-32,68),64,28,facecolor='#178b72',alpha=.7))
        ax.add_patch(Rectangle((-72.7,-40.643),145.4,95,fill=False,ec='#667785',ls='--'))
        for x,y in holes:ax.add_patch(Circle((x,y),2.2,color='#0086ba'))
        ax.text(0,82,'PCB\n64 × 28',ha='center',va='center',color='white',fontsize=9)
    ax.autoscale_view();ax.set_aspect('equal');ax.set_title(title);ax.grid(alpha=.15)
    ax.set_xlabel('XYZ'[axes[0]]+' [mm]');ax.set_ylabel('XYZ'[axes[1]]+' [mm]')
fig.suptitle('EyeMech V3 — gabaryty i rozmieszczenie elementów',fontsize=18)
fig.tight_layout();fig.savefig(OUT/'head-v3-layout.png',dpi=150);plt.close(fig)
print('Exported verified printable enclosure to',OUT,flush=True)
import runpy
runpy.run_path(str(ROOT/'render_head_v3.py'),run_name='__main__')
