"""Survey original 3MF holes; generate the bottom-mounted V2 fit prototype.

The commercial-core holder is a labeled fit prototype using nominal 5/8 inch OD.
Coordinates: pattern centered at X=Y=0; printed bracket bottom at Z=0.
"""
from pathlib import Path
import sys, json, zipfile, xml.etree.ElementTree as ET
from collections import Counter, defaultdict
import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / '.deps'))
import manifold3d as md
import trimesh
from shapely.geometry import Polygon, Point
from shapely.ops import unary_union
from shapely.geometry.polygon import orient
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Polygon as PlotPolygon
from mpl_toolkits.mplot3d.art3d import Poly3DCollection

sys.stdout.reconfigure(encoding='utf-8')
SOURCE = Path(__file__).resolve().parent / "3D Prints"
NS = {'m': 'http://schemas.microsoft.com/3dmanufacturing/core/2015/02'}
OUT = ROOT / 'v2'
OUT.mkdir(exist_ok=True)

def read_frame(p):
    with zipfile.ZipFile(p) as archive:
        tree = ET.fromstring(archive.read('3D/3dmodel.model'))
    obj = next(o for o in tree.findall('m:resources/m:object', NS) if o.attrib['id'] == '17')
    v = np.array([[float(e.attrib[a]) for a in 'xyz'] for e in obj.findall('m:mesh/m:vertices/m:vertex', NS)])
    f = np.array([[int(e.attrib[a]) for a in ['v1','v2','v3']] for e in obj.findall('m:mesh/m:triangles/m:triangle', NS)])
    return v, f

def round_boundaries(v, f, axis, value):
    faces = f[np.all(np.isclose(v[f, axis], value, atol=.0001), axis=1)]
    count = Counter(tuple(sorted((int(a), int(b)))) for face in faces for a,b in zip(face,np.roll(face,-1)))
    graph = defaultdict(set)
    for (a,b),n in count.items():
        if n == 1:
            graph[a].add(b); graph[b].add(a)
    seen = set(); result = []
    axes = [i for i in range(3) if i != axis]
    for start in graph:
        if start in seen: continue
        todo = [start]; seen.add(start); component = []
        while todo:
            a=todo.pop(); component.append(a)
            for b in graph[a]:
                if b not in seen: seen.add(b); todo.append(b)
        if len(component) < 25: continue
        pts=v[component][:,axes]
        # Algebraic circle fit to the actual boundary vertices.
        solution=np.linalg.lstsq(np.column_stack([2*pts,np.ones(len(pts))]),(pts*pts).sum(1),rcond=None)[0]
        center=solution[:2]; radius=np.sqrt(solution[2]+center@center)
        residual=float(np.abs(np.linalg.norm(pts-center,axis=1)-radius).max())
        if residual > .002: continue
        xyz=np.zeros(3); xyz[axis]=value; xyz[axes]=center
        result.append({'center':xyz.tolist(),'diameter':float(2*radius),'max_circle_residual':residual,'vertices':len(component)})
    return sorted(result,key=lambda h:tuple(np.round(h['center'],3)))

v,f=read_frame(SOURCE/'EyeMech ε3.2 MG90s - A.3mf')
vb,fb=read_frame(SOURCE/'EyeMech ε3.2 MG90s - B.3mf')
bottom=round_boundaries(v,f,2,float(v[:,2].min()))
vertical=[h for h in bottom if abs(h['diameter']-4.5)<.01]
assert len(vertical)==4
side=[]
for x in [float(v[:,0].min()),float(v[:,0].max())]:
    side+=round_boundaries(v,f,0,x)
assert len(side)==6
centers=np.array([h['center'] for h in vertical])
pattern_center=centers.mean(0)
positions=centers[:,:2]-pattern_center[:2]
px=float(np.ptp(centers[:,0])); py=float(np.ptp(centers[:,1]))
thickness=[]
for hole in vertical:
    c=hole['center']; distance=np.linalg.norm(v[:,:2]-c[:2],axis=1)
    wall=v[np.abs(distance-hole['diameter']/2)<.002]
    thickness.append(float(np.ptp(wall[:,2])))

report={'source_directory':SOURCE.name,'source_files':['EyeMech ε3.2 MG90s - A.3mf','EyeMech ε3.2 MG90s - B.3mf'],
        'object_id':17,'units':'mm','frame_size':np.ptp(v,axis=0).tolist(),
        'A_B_identical_vertices':bool(np.array_equal(v,vb)),'A_B_identical_triangles':bool(np.array_equal(f,fb)),
        'bottom_holes':vertical,'side_holes':side,'bottom_pattern_pitch':[px,py],
        'pattern_center_in_centered_mesh':pattern_center.tolist(),'plate_thickness_at_holes':thickness,
        'bottom_holes_from_min_X_min_Y':(centers[:,:2]-v.min(0)[:2]).tolist()}

# Work in the coordinate system used by the printable adapter.
frame_v=v.copy(); frame_v[:,:2]-=pattern_center[:2]; frame_v[:,2]-=v[:,2].min(); frame_v[:,2]+=28
frame_mesh=trimesh.Trimesh(vertices=frame_v,faces=f,process=True)
report['reference_frame_watertight']=bool(frame_mesh.is_watertight)

# Actual contact patches from the planar underside, rather than bounding-box guesses.
planar=f[np.all(np.isclose(v[f,2],v[:,2].min(),atol=.0001),axis=1)]
surface=unary_union([Polygon(v[t,:2]) for t in planar if Polygon(v[t,:2]).area>1e-10])
contacts=[]
for hole in vertical:
    x,y,_=hole['center']
    annulus=Point(x,y).buffer(5,resolution=64).difference(Point(x,y).buffer(2.25,resolution=64))
    contacts.append(float(annulus.intersection(surface).area/annulus.area))
report['post_contact_annulus_supported_fraction']=contacts

def cyl(x,y,z,r,h,rt=None,n=96):
    return md.Manifold.cylinder(h,r,r if rt is None else rt,n).translate((x,y,z))

def bar_between(a,b,r,h,z=0):
    return (cyl(*a,z,r,h)+cyl(*b,z,r,h)).hull()

part=cyl(0,0,0,21,8)
for x,y in positions:
    part+=bar_between((0,0),(float(x),float(y)),7,8)
    part+=cyl(float(x),float(y),7.9,7,20.1,rt=5)
for x,y in positions:
    part-=cyl(float(x),float(y),-.1,2.2,28.2)
    part-=cyl(float(x),float(y),-.1,7.3/(2*np.cos(np.pi/6)),3.7,n=6)
part-=cyl(0,0,-.1,5.1,8.2)
for x in [-10,10]:
    for y in [-10,10]:
        part-=cyl(x,y,-.1,1.7,8.2)
        part-=cyl(x,y,4.8,3.2,3.3)

# Preserve access below the non-round snap/retainer slots. The left rear post
# would otherwise partly cover a slot adjacent to the mounting bore.
slot_keepouts=[]
for poly in ([surface] if surface.geom_type=='Polygon' else surface.geoms):
    for ring in poly.interiors:
        opening=Polygon(ring)
        if any(opening.distance(Point(*h['center'][:2]))<.001 for h in vertical):continue
        expanded=opening.buffer(.4)
        coords=np.asarray(orient(expanded,sign=1).exterior.coords)[:-1]-pattern_center[:2]
        keepout=md.Manifold.extrude(md.CrossSection([coords]),12.1).translate((0,0,16))
        removed=float((part^keepout).volume())
        if removed>.001:
            slot_keepouts.append({'removed_mm3':removed,'clearance_mm':.4,'depth_mm':12})
            part-=keepout
report['snap_slot_keepouts']=slot_keepouts

# Removable 12 mm deep core chamber. The existing metal Genesis reducer supplies
# the 3/8 female thread. Its 5/8 exterior is retained axially and against rotation.
# Only the threaded length (6 mm), NOT overall length or shoulder, was measured.
# The 6 mm spacer therefore remains a fit-trial part, adjustable after measurement.
socket=cyl(0,0,0,21,15)
socket-=cyl(0,0,3,8.15,12.1)
socket-=cyl(0,0,-.1,5.1,15.2)
socket-=cyl(0,0,14.4,8.15,.7,rt=8.5)
for x in [-10,10]:
    for y in [-10,10]:
        socket-=cyl(x,y,-.1,1.7,15.2)
        socket-=cyl(x,y,-.1,5.7/(2*np.cos(np.pi/6)),2.7,n=6)
for angle in [0,90,180,270]:
    bore=md.Manifold.cylinder(14.5,1.7,1.7,64).rotate((0,90,0)).translate((7.5,0,6)).rotate((0,0,angle))
    pocket=md.Manifold.cylinder(4.3,5.7/(2*np.cos(np.pi/6)),5.7/(2*np.cos(np.pi/6)),6).rotate((0,90,0)).translate((17.8,0,6)).rotate((0,0,angle))
    socket=socket-bore-pocket
spacer=cyl(0,0,0,7.95,6)-cyl(0,0,-.1,5.1,6.2)

# Flat inexpensive gauge with the actual 4-hole pattern and a front notch.
gauge=md.Manifold.cube((62,74,2),True).translate((0,0,1))
gauge-=md.Manifold.cube((34,44,2.2),True).translate((0,0,1))
for x,y in positions:gauge-=cyl(float(x),float(y),-.1,2.2,2.2)
gauge-=cyl(0,-37,-.1,2,2.2)

def body_count(mesh):
    parents=list(range(len(mesh.vertices)))
    def find(i):
        while parents[i]!=i:
            parents[i]=parents[parents[i]];i=parents[i]
        return i
    for a,b,c in mesh.faces:
        a,b,c=map(int,(a,b,c));ra=find(a)
        parents[find(b)]=ra;parents[find(c)]=ra
    return len({find(int(i)) for i in np.unique(mesh.faces)})

def export(name,solid):
    assert str(solid.status())=='Error.NoError',solid.status()
    meshdata=solid.to_mesh()
    mesh=trimesh.Trimesh(vertices=np.asarray(meshdata.vert_properties)[:,:3],faces=np.asarray(meshdata.tri_verts),process=True)
    assert mesh.is_watertight and mesh.is_winding_consistent and mesh.volume>0
    assert body_count(mesh)==1
    path=OUT/name;mesh.export(path)
    reread=trimesh.load(path,force='mesh')
    assert reread.is_watertight and reread.is_winding_consistent and body_count(reread)==1
    return mesh,{'file':name,'watertight':bool(reread.is_watertight),'one_body':body_count(reread)==1,
                 'volume_mm3':float(reread.volume),'bounds_mm':reread.bounds.tolist(),'triangles':len(reread.faces)}

adapter,adapter_check=export('adapter-spider-v2-FIT-PROTOTYPE.stl',part)
gauge_mesh,gauge_check=export('base-hole-gauge-v2.stl',gauge)
socket_mesh,socket_check=export('socket-12mm-FIT-PROTOTYPE.stl',socket)
spacer_mesh,spacer_check=export('core-spacer-6mm-FIT-PROTOTYPE.stl',spacer)
report['exports']=[adapter_check,gauge_check,socket_check,spacer_check]
report['metal_core']={'provided_by_user':'existing Genesis 3/8 to 5/8 reducer','nominal_outer_diameter_mm':15.875,
                     'reported_thread_length_mm':6,'pocket_diameter_mm':16.3,'pocket_depth_mm':12,
                     'spacer_height_trial_mm':6,'overall_height_and_flange_not_measured':True}

# Fixed-frame intersection check; moving parts and screws are deliberately excluded.
frame_solid=md.Manifold(md.Mesh(np.asarray(frame_v,dtype=np.float32),np.asarray(f,dtype=np.uint32)))
report['reference_manifold_status']=str(frame_solid.status())
if str(frame_solid.status())=='Error.NoError':
    overlap=float((frame_solid^part).volume())
    report['fixed_frame_adapter_overlap_mm3']=overlap
    assert overlap<.001
report['limits']=['Not a full mechanism motion-envelope check.','No strength or stand stability test.',
                  'Socket and spacer need a physical fit check: total metal core height/flange unconfirmed.',
                  'Bare 3/8 stand stud must reach the metal insert above the 3 mm retaining lip.','Printed parts require physical fit check.']
(OUT/'geometry-verification.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')

# Dimensioned drawing based on real mesh outlines. Front = minimum model Y.
fig,ax=plt.subplots(figsize=(10.5,8.5))
ax.set_aspect('equal'); ax.set_axis_off()
for poly in ([surface] if surface.geom_type=='Polygon' else surface.geoms):
    ax.add_patch(PlotPolygon(np.array(poly.exterior.coords),fc='#e7ecf2',ec='#9aa9bb',lw=.9))
    for interior in poly.interiors:ax.add_patch(PlotPolygon(np.array(interior.coords),fc='white',ec='#bac4d0',lw=.5))
for i,h in enumerate(vertical):
    x,y,_=h['center'];ax.add_patch(Circle((x,y),5,fc='#e2f0fd',ec='#0068af',lw=1.5))
    ax.add_patch(Circle((x,y),h['diameter']/2,fc='white',ec='#0068af',lw=1.5))
    ax.text(x+6,y+2,f'P{i+1}',fontsize=11,color='#003f70')
    ax.plot([x-3,x+3],[y,y],color='#0068af',lw=.7);ax.plot([x,x],[y-3,y+3],color='#0068af',lw=.7)
x1,x2=float(centers[:,0].min()),float(centers[:,0].max());y1,y2=float(centers[:,1].min()),float(centers[:,1].max())
def dimension(a,b,label,offset=(0,0)):
    ax.annotate('',xy=b,xytext=a,arrowprops={'arrowstyle':'<->','lw':1,'color':'#183a53'})
    mid=(np.array(a)+b)/2+offset;ax.text(*mid,label,ha='center',va='center',fontsize=11,color='#183a53',bbox={'facecolor':'white','edgecolor':'none','pad':2})
for x in [x1,x2]:ax.plot([x,x],[y2+3,56],color='#8a98a8',lw=.7)
dimension((x1,53),(x2,53),f'{px:.3f} mm',(0,3))
for y in [y1,y2]:ax.plot([x2+3,82],[y,y],color='#8a98a8',lw=.7)
dimension((79,y1),(79,y2),f'{py:.3f} mm',(14,0))
ax.annotate('PRZÓD / OCZY',xy=(0,-46),xytext=(0,-62),ha='center',fontsize=11,arrowprops={'arrowstyle':'->','color':'#183a53'},color='#183a53')
ax.set_xlim(-86,106);ax.set_ylim(-70,67)
fig.suptitle('EyeMech ε3.2 — cztery pionowe otwory w podstawie',fontsize=17,fontweight='bold',y=.97)
fig.text(.5,.905,'Widok od góry • pomiar siatki 3MF MG90S A/B • wymiary w mm',ha='center',fontsize=11,color='#526378')
fig.text(.5,.065,'4 × Ø4,500 mm   |   grubość przy otworach: 4,800 mm   |   podparcie Ø10 mm z wybraniem przy zatrzasku',ha='center',fontsize=10)
fig.text(.5,.035,'Otwory boczne Ø4,600 mm są inną grupą i nie są używane w adapterze V2.',ha='center',fontsize=10,color='#526378')
fig.savefig(OUT/'base-hole-pattern-v2.png',dpi=170);plt.close(fig)

# Transparent fixed-frame assembly preview, from deterministic CAD geometry.
fig=plt.figure(figsize=(10,8));ax=fig.add_subplot(111,projection='3d')
socket_assembled=socket_mesh.copy();socket_assembled.apply_translation((0,0,-15))
for mesh,color,alpha in [(frame_mesh,'#79899b',.18),(adapter,'#167fba',1),(socket_assembled,'#344b60',1)]:
    collection=Poly3DCollection(mesh.vertices[mesh.faces],facecolor=color,edgecolor='none',alpha=alpha,zsort='average')
    ax.add_collection3d(collection)
ax.set_xlim(-78,78);ax.set_ylim(-65,65);ax.set_zlim(-18,62);ax.set_box_aspect((156,130,80));ax.view_init(elev=25,azim=-55)
ax.set_axis_off();fig.suptitle('Adapter V2 — podparcie w czterech otworach podstawy',fontsize=15,y=.94)
fig.text(.5,.04,'Rama: oryginalna geometria 3MF. Niebieski: adapter. Grafitowy: gniazdo metalowej przejściówki.',ha='center',fontsize=10)
fig.savefig(OUT/'adapter-assembly-v2.png',dpi=160);plt.close(fig)
print(json.dumps({'pitch_mm':[px,py],'thickness_mm':thickness,'contact_fraction':contacts,'exports':report['exports'],
                  'frame_overlap':report.get('fixed_frame_adapter_overlap_mm3'),'variant_A_B_same':report['A_B_identical_vertices']},ensure_ascii=False,indent=2))
