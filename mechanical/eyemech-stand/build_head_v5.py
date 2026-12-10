"""V5 curved head: fixed EyeMech interfaces, rebuilt rounded body and brow.
All dimensions in mm. Source reference pose and frame mounts come from V4/V2.
"""
from pathlib import Path
import json, sys, shutil
import numpy as np
ROOT=Path(__file__).resolve().parent
INPUT=ROOT if (ROOT/'head-v4/verification.json').exists() else ROOT/'source-inputs'
sys.path.insert(0,str(ROOT/'.deps'))
import manifold3d as md
import trimesh
from shapely.geometry import Point, Polygon, LineString, box
from shapely.affinity import scale, translate
from shapely.ops import unary_union
from shapely.geometry.polygon import orient
sys.stdout.reconfigure(encoding='utf-8')
OUT=ROOT/'head-v5'; ASM=OUT/'assembly'; REF=OUT/'references'
for p in [OUT,ASM,REF]:p.mkdir(exist_ok=True)
v4=json.loads((INPUT/'head-v4/verification.json').read_text(encoding='utf-8'))
survey=json.loads((INPUT/'v2/geometry-verification.json').read_text(encoding='utf-8'))
for p in (INPUT/'head-v4/references').glob('*.stl'):shutil.copyfile(p,REF/p.name)
shutil.copyfile(INPUT/'references/License.txt',REF/'License.txt')

def solid(m):return md.Manifold(md.Mesh(np.asarray(m.vertices,dtype=np.float32),np.asarray(m.faces,dtype=np.uint32)))
def load(p):return solid(trimesh.load(p,force='mesh'))
def mesh(s):
    assert str(s.status())=='Error.NoError',str(s.status())
    # Retriangulate after float32 quantization so collapsed coplanar triangles
    # do not turn into T junctions when binary STL is reloaded.
    a=s.to_mesh64()
    s=md.Manifold(md.Mesh(np.asarray(a.vert_properties[:,:3],dtype=np.float32),np.asarray(a.tri_verts,dtype=np.uint32))).simplify(.002)
    assert str(s.status())=='Error.NoError',str(s.status())
    a=s.to_mesh64();m=trimesh.Trimesh(np.asarray(a.vert_properties)[:,:3],np.asarray(a.tri_verts),process=True)
    m.vertices=np.asarray(m.vertices,dtype=np.float32).astype(float)
    m.merge_vertices();m.update_faces(m.nondegenerate_faces(height=1e-8));m.remove_unreferenced_vertices()
    return m
def cube(a,b):return md.Manifold.cube(tuple(np.array(b)-a)).translate(a)
def cz(x,y,z,r,h,n=64):return md.Manifold.cylinder(h,r,r,n).translate((x,y,z))
def cy(x,y,z,r,h,n=64):return md.Manifold.cylinder(h,r,r,n).rotate((-90,0,0)).translate((x,y,z))
def cx(x,y,z,r,h,n=64):return md.Manifold.cylinder(h,r,r,n).rotate((0,90,0)).translate((x,y,z))
def cap_xy(x,y,length,width,h,z):
    d=(length-width)/2;return (cz(x-d,y,z,width/2,h)+cz(x+d,y,z,width/2,h)).hull()
def cap_xz(x,y,z,length,height,depth):
    d=(length-height)/2;return (cy(x-d,y,z,height/2,depth)+cy(x+d,y,z,height/2,depth)).hull()
def radial(poly,n=192,origin=(0,35)):
    o=np.array(origin);pts=[]
    assert poly.contains(Point(*o))
    for t in np.linspace(0,2*np.pi,n,endpoint=False):
        h=LineString([o,o+300*np.array([np.cos(t),np.sin(t)])]).intersection(poly.boundary)
        assert h.geom_type=='Point',h.geom_type
        pts.append(h.coords[0])
    return np.array(pts)
def loft(rings):
    n=len(rings[0][1]);v=[];f=[]
    for y,p in rings:v.extend([[x,y,z] for x,z in p])
    for j in range(len(rings)-1):
        for i in range(n):
            a=j*n+i;b=j*n+(i+1)%n;c=b+n;d=a+n;f.extend([[a,b,c],[a,c,d]])
    for j,rev in [(0,True),(len(rings)-1,False)]:
        for i in range(1,n-1):
            q=[j*n,j*n+i,j*n+i+1];f.append(q[::-1] if rev else q)
    m=trimesh.Trimesh(v,f,process=True)
    if m.volume<0:m.invert()
    assert m.is_watertight and m.is_winding_consistent
    return solid(m)

# Shape-preserving cubic interpolation: continuously curved sides and crown.
stations=np.array([[-58,94,29,66],[-48,97,30,75],[-10,101,31,82],
                   [25,101,31,83],[60,97,29,78],[96,85,27,69],
                   [111,72,29,58],[124,48,34,39],[131,20,38,17],[134,.8,39,.8]],float)
def pchip(x,y,xq):
    h=np.diff(x);d=np.diff(y)/h;s=np.zeros(len(x));s[0]=d[0];s[-1]=d[-1]
    for i in range(1,len(x)-1):
        if d[i-1]*d[i]>0:
            w1=2*h[i]+h[i-1];w2=h[i]+2*h[i-1]
            s[i]=(w1+w2)/(w1/d[i-1]+w2/d[i])
    k=np.clip(np.searchsorted(x,xq)-1,0,len(x)-2);t=(xq-x[k])/h[k]
    return (2*t**3-3*t**2+1)*y[k]+(t**3-2*t**2+t)*h[k]*s[k]+(-2*t**3+3*t**2)*y[k+1]+(t**3-t**2)*h[k]*s[k+1]
def section(y,inset=0):
    rx,zc,rz=[pchip(stations[:,0],stations[:,i],y) for i in [1,2,3]]
    p=translate(scale(Point(0,0).buffer(1,resolution=128),xfact=rx,yfact=rz,origin=(0,0)),yoff=zc)
    if inset:p=p.buffer(-inset).intersection(box(-150,-10,150,160))
    else:p=p.intersection(box(-150,0,150,160))
    return p,zc

ys=np.unique(np.r_[np.arange(-58,131,.9),stations[:,0],132,133,134])
outer=loft([(float(y),radial(section(y)[0],origin=(0,section(y)[1]))) for y in ys])
# The cavity contracts in Y as well as XZ near the rear to retain a substantial cap.
inner_rings=[]
for y in ys[ys<=131]:
    p,z=section(y,3.6)
    yy=y-3.6*max(0,(y-60)/(134-60))
    inner_rings.append((float(yy),radial(p,origin=(0,z))))
inner_rings[0]=(-59,inner_rings[0][1])
inner=loft(inner_rings)
shell=outer-inner
base_skirt=shell^cube((-150,-60,-.01),(150,140,14))
hood=shell^cube((-150,-60,14.3),(150,140,160))

# Preserve the verified frame support arms; rebuild the visible lower perimeter.
oldbase=load(INPUT/'head-v4/assembly/01-carrier.stl')
center=np.array(survey['pattern_center_in_centered_mesh'])
holes=np.array([h['center'] for h in survey['bottom_holes']])[:,:2]-center[:2]
floor=outer^cube((-150,-60,0),(150,140,3))
floor-=cube((-73.7,-41.643,-.1),(73.7,55.357,3.1))
base=base_skirt+floor
# Side levers and servo retainers cross the previous transverse support arms.
# Two inboard rails connect the same four pads to a rear crossmember at Y=36.
for side in [-1,1]:
    x=23.5*side
    base+=(cz(x,-28.6070259,0,4,3)+cz(x,36,0,4,3)).hull()
    base+=(cz(x,36,0,5,3)+cz(90*side,36,0,5,3)).hull()
for x,y in holes:
    base+=cz(float(x),float(y),0,5.5,3,n=48)
    base-=cz(float(x),float(y),-.1,2.2,3.3,n=48)
# Retain the original underside latch/retainer clearances in the new rails.
npz=np.load(INPUT/'references/frame.npz');fv=npz['vertices'];ff=npz['faces']
bottom=ff[np.all(np.isclose(fv[ff,2],fv[:,2].min(),atol=.0001),axis=1)]
surface=unary_union([Polygon(fv[t,:2]) for t in bottom if Polygon(fv[t,:2]).area>1e-10])
for poly in ([surface] if surface.geom_type=='Polygon' else surface.geoms):
    for ring in poly.interiors:
        opening=Polygon(ring)
        if opening.area>500 or any(opening.distance(Point(*h['center'][:2]))<.001 for h in survey['bottom_holes']):continue
        p=translate(opening.buffer(.5),xoff=-center[0],yoff=-center[1])
        contour=np.asarray(orient(p,sign=1).exterior.coords)[:-1]
        base-=md.Manifold.extrude(md.CrossSection([contour]),3.3).translate((0,0,-.1))
for side in [-1,1]:
    for y in [-25,50]:
        peg=cube((78.5,y-5,0),(84.5,y+5,24))
        peg-=cx(78.3,y,20,1.7,10)
        peg-=cx(78.3,y,20,5.7/(2*np.cos(np.pi/6)),2.9,n=6)
        boss=cx(84.8,y,20,5.0,23)^outer
        boss-=cx(84.7,y,20,1.7,25)
        access=cx(87,y,20,3.3,25)
        if side<0:peg=peg.mirror((1,0,0));boss=boss.mirror((1,0,0));access=access.mirror((1,0,0))
        base+=peg;hood=(hood+boss)-access
for x in [-27,27]:
    for y in [72,92]:base-=cap_xy(x,y,12,6,3.3,-.1)
for x in [44,54]:base-=cube((x-1.6,81,-.1),(x+1.6,89,3.3))

# Rear cable slot splits across the service seam. Ventilation follows the curved back.
port=cap_xz(0,112,14,22,12,28)
base-=port;hood-=port
for z,length in [(58,40),(67,48),(76,40)]:hood-=cap_xz(0,108,z,length,3.2,32)

# Face keeps the actual V4 eye position and front outline; only the brow transition changes.
face=translate(scale(Point(0,0).buffer(1,resolution=128),xfact=90,yfact=44,origin=(0,0)),yoff=30)
front=radial(face);rear=radial(section(-58)[0]);ri=radial(section(-58)[0].buffer(-7))
rings=[(-84,radial(face.buffer(-1.4))),(-83.6,radial(face.buffer(-.65))),
       (-82.8,radial(face.buffer(-.1))),(-82.2,front)]
# Ease the upper face into the curved brow with dense rings, preserving the original face.
for y in np.arange(-81,-58.299,.8):
    t=(y+82.2)/(82.2-58.3);u=t*t*(3-2*t)
    rings.append((float(y),(1-u)*front+u*rear))
rings.append((-58.3,rear))
mask_outer=loft(rings)
mask=mask_outer
fi=radial(face.buffer(-3.2))
mask-=loft([(-80.6,fi),(-75,.75*fi+.25*ri),(-65,.25*fi+.75*ri),(-57.9,ri)])
ez=v4['eye_axes_mm']['z'];ey=v4['eye_axes_mm']['y']
for x in [-37.5,37.5]:
    t=np.linspace(0,2*np.pi,128,endpoint=False)
    mask-=loft([(y,np.column_stack((x+r*np.cos(t),ez+r*np.sin(t)))) for y,r in [(-85,26),(-84,25.2),(-83.7,24.6),(-83.1,24),(-82.5,24),(-81.3,24.8),(-79.8,26),(-78.8,26)]])
for x in [-81.5,81.5]:
    for z in [25,55]:
        mask+=(cy(x,-62,z,4.1,3.7)+cy(np.sign(x)*94,-62,z,4.1,3.7)).hull()^mask_outer
        mask-=cy(x,-86,z,3.2,24)
        mask-=cy(x,-62.1,z,1.7,4)
        rib=(cy(x,-58,z,4.5,10)+cy(np.sign(x)*99,-58,z,4.5,10)).hull()^outer
        rib-=cy(x,-58.1,z,1.7,10.3)
        rib-=cy(x,-50.7,z,5.7/(2*np.cos(np.pi/6)),2.9,n=6)
        hood+=rib
keepouts=[md.Manifold.sphere(24,96).translate((x,ey,ez)) for x in [-37.5,37.5]]
keepouts += [cube((a,-81,-8),(b,-40,14)) for a,b in [(-63,-49),(49,63)]]
for k in keepouts:mask-=k;base-=k
loose=base.decompose();discarded=sorted(float(s.volume()) for s in loose)[:-1]
base=max(loose,key=lambda s:float(s.volume()))

def body_count(m):
    p=list(range(len(m.vertices)))
    def find(i):
        while p[i]!=i:p[i]=p[p[i]];i=p[i]
        return i
    for a,b,c in m.faces:
        a,b,c=map(int,(a,b,c));r=find(a);p[find(b)]=r;p[find(c)]=r
    return len({find(int(i)) for i in np.unique(m.faces)})
def check(m):return {'watertight':bool(m.is_watertight),'consistent_winding':bool(m.is_winding_consistent),'bodies':body_count(m),'volume_mm3':float(m.volume),'size_mm':m.extents.tolist(),'bounds_mm':m.bounds.tolist(),'triangles':len(m.faces)}
exports={};parts={};solids={}
for name,s in [('01-carrier',base),('02-hood',hood),('03-eye-mask',mask)]:
    m=mesh(s.simplify(.012));q=check(m);print(name,q,flush=True)
    if not q['watertight']:
        edges,counts=np.unique(m.edges_sorted,axis=0,return_counts=True)
        print('Bad edges',[(int(c),m.vertices[e].tolist()) for e,c in zip(edges[counts!=2][:15],counts[counts!=2][:15])],flush=True)
    assert q['watertight'] and q['consistent_winding'] and q['bodies']==1 and q['volume_mm3']>0,q
    m.export(ASM/(name+'.stl'));parts[name]=m;solids[name]=solid(m)
    pm=m.copy()
    if name=='02-hood':pm.vertices=np.column_stack((m.vertices[:,0],-m.vertices[:,2],m.vertices[:,1]+58))
    elif name=='03-eye-mask':pm.vertices=np.column_stack((m.vertices[:,0],-m.vertices[:,2],m.vertices[:,1]+84))
    pm.export(OUT/(name+'-PRINT.stl'))
    q=check(trimesh.load(OUT/(name+'-PRINT.stl'),force='mesh'));exports[name]=q
    assert q['watertight'] and q['consistent_winding'] and q['bodies']==1 and q['volume_mm3']>0,q

g=mesh(mask^cube((-120,-84,-30),(120,-81,130)))
g.vertices=np.column_stack((g.vertices[:,0],-g.vertices[:,2],g.vertices[:,1]+84));g.export(OUT/'00-eye-fit-gauge-PRINT.stl')
exports['00-eye-fit-gauge']=check(trimesh.load(OUT/'00-eye-fit-gauge-PRINT.stl',force='mesh'))
assert exports['00-eye-fit-gauge']['watertight'] and exports['00-eye-fit-gauge']['bodies']==1

overlaps={}
names=list(solids)
for i,a in enumerate(names):
    for b in names[i+1:]:overlaps[a+' / '+b]=float((solids[a]^solids[b]).volume())
refs={p.stem:load(p) for p in REF.glob('part-*.stl')}
refchecks={a:{b:float((s^r).volume()) for b,r in refs.items()} for a,s in solids.items()}
print('Part intersections',overlaps,flush=True)
print('Reference intersections',refchecks,flush=True)
assert all(abs(v)<.03 for v in overlaps.values()),overlaps
assert all(abs(v)<.03 for row in refchecks.values() for v in row.values()),refchecks
reserve=cube((-75.7,-50,3.01),(75.7,60,68))
reserve_overlap=float((solids['02-hood']^reserve).volume())
print('Hood conservative mechanism clearance:',reserve_overlap,flush=True)
assert abs(reserve_overlap)<.03,reserve_overlap
pcb_keepout=cube((-34,66,7.9),(34,98,35))
pcbchecks={a:float((s^pcb_keepout).volume()) for a,s in solids.items()}
assert all(abs(v)<.03 for v in pcbchecks.values()),pcbchecks
adapter=load(INPUT/'v2/adapter-spider-v2-FIT-PROTOTYPE.stl').translate((0,0,-28))
adapterchecks={a:float((s^adapter).volume()) for a,s in solids.items()}
assert all(abs(v)<.03 for v in adapterchecks.values()),adapterchecks
mount_changes={}
for x,y in holes:
    area=cz(float(x),float(y),-.01,5.3,3.03)
    mount_changes[f'{x:.3f},{y:.3f}']=float(((base^area)-(oldbase^area)).volume())+float(((oldbase^area)-(base^area)).volume())
assert all(abs(v)<.01 for v in mount_changes.values()),mount_changes
report={'version':'V5','date':'2026-10-16','eye_axes_mm':v4['eye_axes_mm'],
        'eye_opening_min_diameter_mm':48,'body_section_stations_y_rx_centerz_rz_mm':stations.tolist(),
        'transverse_wall_offset_mm':3.6,'split_z_mm':[14,14.3],
        'head_bounds_mm':np.array([np.vstack([m.vertices for m in parts.values()]).min(0),np.vstack([m.vertices for m in parts.values()]).max(0)]).tolist(),
        'exports':exports,'part_overlap_mm3':overlaps,'reference_pose_overlap_mm3':refchecks,
        'hood_conservative_clearance_bounds_mm':[[-75.7,-50,3.01],[75.7,60,68]],
        'hood_conservative_clearance_overlap_mm3':reserve_overlap,
        'pcb_reserved_space_bounds_mm':[[-34,66,7.9],[34,98,35]],'pcb_reserved_space_overlap_mm3':pcbchecks,
        'adapter_overlap_mm3':adapterchecks,'frame_mount_change_volume_mm3':mount_changes,
        'discarded_carrier_fragments_mm3':discarded,
        'limits':['Reference pose, not full motion simulation.','Servo bodies, screws, cables, camera and board connectors require physical check.',
                  'Nominal transverse wall offset is not a global minimum wall thickness claim.',
                  'No physical print, structural or stability test.']}
(OUT/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print('V5 exports and fit checks complete.',flush=True)
