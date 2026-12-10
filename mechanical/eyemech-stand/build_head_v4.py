"""V4: rounded two-eye face, retaining V3 hood and mount interfaces.
Reference pose restored from 3MF source offsets; physical motion still needs checking.
"""
from pathlib import Path
import sys,json,zipfile,xml.etree.ElementTree as ET,shutil
import numpy as np
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT/'.deps'))
import manifold3d as md
import trimesh
from shapely.geometry import Polygon,Point,LineString
from shapely.affinity import scale,translate
from shapely.geometry.polygon import orient
sys.stdout.reconfigure(encoding='utf-8')
OUT=ROOT/'head-v4';ASM=OUT/'assembly';REF=OUT/'references'
for p in [OUT,ASM,REF]:p.mkdir(exist_ok=True)
survey=json.loads((ROOT/'v2/geometry-verification.json').read_text(encoding='utf-8'))
ns={'m':'http://schemas.microsoft.com/3dmanufacturing/core/2015/02'}
source=(ROOT / survey['source_directory'])/'EyeMech ε3.2 MG90s - A.3mf'
with zipfile.ZipFile(source) as z:
    tree=ET.fromstring(z.read('3D/3dmodel.model'));cfg=ET.fromstring(z.read('Metadata/model_settings.config'))
    meta={int(o.attrib['id']):{q.attrib['key']:q.attrib['value'] for q in o.findall('metadata')} for o in cfg.findall('.//part')}
    def read_obj(i):
        o=tree.find(f'm:resources/m:object[@id="{i}"]',ns)
        v=np.array([[float(q.attrib[a]) for a in 'xyz'] for q in o.findall('m:mesh/m:vertices/m:vertex',ns)])
        f=np.array([[int(q.attrib[a]) for a in ['v1','v2','v3']] for q in o.findall('m:mesh/m:triangles/m:triangle',ns)])
        return trimesh.Trimesh(v,f,process=True)
    frame_offset=np.array([float(meta[17]['source_offset_'+a]) for a in 'xyz'])
    pattern=np.array(survey['pattern_center_in_centered_mesh'])
    shift=-(frame_offset+pattern);shift[2]+=3
    reference={}
    ids=[17,19,21,41,45,46,48,49,50,51,25,29,33,37,24,28,32,36,1]
    for i in ids:
        m=read_obj(i);offset=np.array([float(meta[i]['source_offset_'+a]) for a in 'xyz'])
        m.apply_translation(offset+shift);reference[str(i)]=m;m.export(REF/f'part-{i}.stl')
    right=reference['1'].copy();right.apply_translation((75,0,0));reference['eye-right']=right;right.export(REF/'part-eye-right.stl')
    reference_evidence={str(i):{'name':meta[i]['name'],'source_file':meta[i]['source_file'],
        'source_offset':[float(meta[i]['source_offset_'+a]) for a in 'xyz']} for i in ids}

EYE_Z=float(shift[2]);EYE_Y=float(shift[1]);EYE_X=37.5
def solid(m):return md.Manifold(md.Mesh(np.asarray(m.vertices,dtype=np.float32),np.asarray(m.faces,dtype=np.uint32)))
def mesh(s):
    assert str(s.status())=='Error.NoError',str(s.status())
    a=s.to_mesh64();return trimesh.Trimesh(np.asarray(a.vert_properties)[:,:3],np.asarray(a.tri_verts),process=True)
def cube(a,b):return md.Manifold.cube(tuple(np.array(b)-a)).translate(a)
def cy(x,y,z,r,h,n=96):return md.Manifold.cylinder(h,r,r,n).rotate((-90,0,0)).translate((x,y,z))
def arc(cx,cz,r,a,b,n):
    t=np.linspace(np.radians(a),np.radians(b),n);return np.column_stack((cx+r*np.cos(t),cz+r*np.sin(t)))
old_profile=np.vstack((arc(79,9,9,-90,0,10),arc(53,50,35,0,90,25),arc(-53,50,35,90,180,25),arc(-79,9,9,180,270,10)))
rear_poly=Polygon(old_profile*np.array([.97,1]))
face_poly=translate(scale(Point(0,0).buffer(1,resolution=128),xfact=90,yfact=44,origin=(0,0)),yoff=30)
def radial(poly,n=192):
    origin=np.array([0,35]);pts=[]
    for t in np.linspace(0,2*np.pi,n,endpoint=False):
        far=origin+250*np.array([np.cos(t),np.sin(t)])
        hit=LineString([origin,far]).intersection(poly.boundary)
        assert hit.geom_type=='Point',hit.geom_type
        pts.append(hit.coords[0])
    return np.array(pts)
def loft(rings):
    dense=[]
    for (y0,p0),(y1,p1) in zip(rings,rings[1:]):
        count=max(1,int(np.ceil(abs(y1-y0)/1.5)))
        for t in np.arange(count)/count:dense.append((y0+(y1-y0)*t,p0+(p1-p0)*t))
    rings=dense+[rings[-1]]
    n=len(rings[0][1]);vv=[];ff=[]
    for y,p in rings:assert len(p)==n;vv.extend([[x,y,z] for x,z in p])
    for j in range(len(rings)-1):
        for i in range(n):
            a=j*n+i;b=j*n+(i+1)%n;c=b+n;d=a+n;ff.extend([[a,b,c],[a,c,d]])
    for j,rev in [(0,True),(len(rings)-1,False)]:
        for i in range(1,n-1):
            q=[j*n,j*n+i,j*n+i+1];ff.append(q[::-1] if rev else q)
    m=trimesh.Trimesh(vv,ff,process=True)
    if m.volume<0:m.invert()
    assert m.is_watertight and m.is_winding_consistent
    return solid(m)
def round_port(x,z,sections):
    t=np.linspace(0,2*np.pi,128,endpoint=False)
    return loft([(y,np.column_stack((x+r*np.cos(t),z+r*np.sin(t)))) for y,r in sections])

back=radial(rear_poly);front=radial(face_poly)
outer=loft([(-84,radial(face_poly.buffer(-1.4))),(-83.6,radial(face_poly.buffer(-.65))),
            (-82.8,radial(face_poly.buffer(-.1))),(-82.2,front),
            (-74,.69*front+.31*back),(-67,.25*front+.75*back),(-61.85,back)])
inner_front=radial(face_poly.buffer(-3.2));inner_back=radial(rear_poly.buffer(-7))
cavity=loft([(-80.6,inner_front),(-73,.6*inner_front+.4*inner_back),(-61.8,inner_back),(-57.9,inner_back)])
mask=outer-cavity
old_mask=solid(trimesh.load(ROOT/'head-v3/assembly/03-visor.stl',force='mesh'))
mask+=old_mask
for x in [-EYE_X,EYE_X]:
    mask-=round_port(x,EYE_Z,[(-85,26),(-84,25.2),(-83.7,24.6),(-83.1,24),(-82.5,24),(-81.3,24.8),(-79.8,26),(-78.8,26)])
# Four original fasteners retain their seating plane at Y=-62 and original M3x16 length.
for x in [-81.5,81.5]:
    for z in [25,55]:
        mask+=cy(x,-62,z,4.1,3.7)
        mask-=cy(x,-86,z,3.2,24)
        mask-=cy(x,-62.1,z,1.7,4)

base=solid(trimesh.load(ROOT/'head-v3/assembly/01-carrier.stl',force='mesh'))
hood=solid(trimesh.load(ROOT/'head-v3/assembly/02-hood.stl',force='mesh'))
keepouts=[]
for x in [-EYE_X,EYE_X]:
    keepouts.append(md.Manifold.sphere(24,96).translate((x,EYE_Y,EYE_Z)))
for side in [-1,1]:
    a,b=(49,63) if side>0 else (-63,-49)
    keepouts.append(cube((a,-81,-8),(b,-40,14)))
removed={}
for name,s in [('mask',mask),('carrier',base)]:
    before=float(s.volume())
    for k in keepouts:s-=k
    removed[name]=before-float(s.volume())
    if name=='mask':mask=s
    else:base=s

# Clearing both lid sweeps disconnects a short, non-load-bearing strip at the
# original front edge. Remove that loose strip; retain the carrier with its four mounts.
base_bodies=base.decompose()
discarded_carrier_volumes=sorted([float(s.volume()) for s in base_bodies])[:-1]
base=max(base_bodies,key=lambda s:float(s.volume()))
mask=mask.simplify(.005)

def body_count(m):
    p=list(range(len(m.vertices)))
    def find(i):
        while p[i]!=i:p[i]=p[p[i]];i=p[i]
        return i
    for a,b,c in m.faces:
        a,b,c=map(int,(a,b,c));r=find(a);p[find(b)]=r;p[find(c)]=r
    return len({find(int(i)) for i in np.unique(m.faces)})
def check(m):
    return {'watertight':bool(m.is_watertight),'consistent_winding':bool(m.is_winding_consistent),
            'bodies':body_count(m),'volume_mm3':float(m.volume),'bounds_mm':m.bounds.tolist(),'triangles':len(m.faces)}
def stl_precision(m):
    # Binary STL stores float32 coordinates. Weld at that precision and remove
    # zero-area faces created by quantization before checking the actual export.
    m.vertices=np.asarray(m.vertices,dtype=np.float32).astype(float)
    m.merge_vertices();m.update_faces(m.nondegenerate_faces(height=1e-8));m.remove_unreferenced_vertices()
    return m
exports={};parts={}
for name,s in [('01-carrier',base),('02-hood',hood),('03-eye-mask',mask)]:
    m=stl_precision(mesh(s));c=check(m);print(name,c,flush=True)
    assert c['watertight'] and c['consistent_winding'] and c['bodies']==1 and c['volume_mm3']>0
    m.export(ASM/(name+'.stl'));parts[name]=m
    if name=='02-hood':
        shutil.copyfile(ROOT/'head-v3/02-hood-PRINT.stl',OUT/(name+'-PRINT.stl'))
    else:
        pm=m.copy()
        if name=='03-eye-mask':pm.vertices=np.column_stack((m.vertices[:,0],-m.vertices[:,2],m.vertices[:,1]+84))
        pm=stl_precision(pm)
        pm.export(OUT/(name+'-PRINT.stl'))
    again=trimesh.load(OUT/(name+'-PRINT.stl'),force='mesh');exports[name]=check(again)
    assert exports[name]['watertight'] and exports[name]['bodies']==1 and exports[name]['volume_mm3']>0

# Cheap front-face-only gauge: exactly the first 3 mm of the new mask, same openings and origin.
gauge=mask^cube((-100,-84,-30),(100,-81,100))
gm=mesh(gauge);gc=check(gm);assert gc['watertight'] and gc['bodies']==1
gm.vertices=np.column_stack((gm.vertices[:,0],-gm.vertices[:,2],gm.vertices[:,1]+84))
gm=stl_precision(gm)
gm.export(OUT/'00-eye-fit-gauge-PRINT.stl')
exports['00-eye-fit-gauge']=check(trimesh.load(OUT/'00-eye-fit-gauge-PRINT.stl',force='mesh'))
checks={}
for name,s in [('mask_frame',mask),('carrier_frame',base),('hood_frame',hood)]:
    checks[name]=float((s^solid(reference['17'])).volume())
checks.update({'mask_hood':float((mask^hood).volume()),'mask_carrier':float((mask^base).volume()),'carrier_hood':float((base^hood).volume())})
assert all(abs(v)<.02 for v in checks.values()),checks
ref_collisions={}
for name,m in reference.items():
    s=solid(m)
    if str(s.status())=='Error.NoError':ref_collisions[name]=float((mask^s).volume())
    else:ref_collisions[name]={'not_checked':str(s.status())}
print('Mask vs reference pose:',ref_collisions,flush=True)
assert all(not isinstance(v,float) or abs(v)<.02 for v in ref_collisions.values()),ref_collisions
keepout_checks=[float((mask^k).volume()) for k in keepouts]
assert all(abs(v)<.02 for v in keepout_checks)
report={'date':'2026-10-16','eye_axes_mm':{'x':[-EYE_X,EYE_X],'y':EYE_Y,'z':EYE_Z,'pitch':75},
        'eye_opening_min_diameter_mm':48,'eye_sphere_keepout_radius_mm':24,
        'source_frame_to_V3_translation_mm':shift.tolist(),'source_pose_evidence':reference_evidence,
        'hood_print_byte_identical_to_v3':(OUT/'02-hood-PRINT.stl').read_bytes()==(ROOT/'head-v3/02-hood-PRINT.stl').read_bytes(),
        'unchanged_mount_centers_xz_mm':[[x,z] for x in [-81.5,81.5] for z in [25,55]],
        'exports':exports,'part_overlap_mm3':checks,'mask_reference_pose_overlap_mm3':ref_collisions,
        'eye_and_lower_linkage_keepout_overlap_mm3':keepout_checks,'relief_removed_mm3':removed,
        'detached_front_strip_removed_mm3':discarded_carrier_volumes,
        'limits':['Source offsets restore a reference pose, not a complete calibrated motion model.',
                  'Servo bodies, screws, wires and custom camera assembly are not included in reference pose.',
                  'Check fit gauge on the physical mechanism before printing the complete face.',
                  'No physical print or full range-of-motion test.']}
(OUT/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print('V4 mask, carrier reliefs and gauge verified.',flush=True)
