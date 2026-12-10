"""Orthographic depth-buffer render of exported STL geometry, without AI imagery."""
from pathlib import Path
import sys
import numpy as np
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT/'.deps'))
import trimesh
from PIL import Image, ImageDraw, ImageFont
OUT=ROOT/'head-v3'
def font(n,bold=False):
    return ImageFont.truetype('C:/Windows/Fonts/segoeuib.ttf' if bold else 'C:/Windows/Fonts/segoeui.ttf',n)
def render(items,w,h,azimuth,elevation):
    az,el=np.radians([azimuth,elevation])
    near=np.array([np.cos(az)*np.cos(el),np.sin(az)*np.cos(el),np.sin(el)])
    right=np.array([-np.sin(az),np.cos(az),0]);up=np.cross(near,right)
    basis=np.column_stack((right,up,near))
    projections=[m.vertices@basis for m,c in items]
    allp=np.vstack(projections);lo=allp[:,:2].min(0);hi=allp[:,:2].max(0)
    scale=min((w-60)/(hi[0]-lo[0]),(h-60)/(hi[1]-lo[1]));mid=(lo+hi)/2
    pixels=np.full((h,w,3),248,np.uint8);depth=np.full((h,w),-np.inf)
    light=np.array([-.35,-.55,.8]);light/=np.linalg.norm(light)
    for (m,color),projected in zip(items,projections):
        xy=np.column_stack(((projected[:,0]-mid[0])*scale+w/2,
                            h/2-(projected[:,1]-mid[1])*scale))
        for fi,face in enumerate(m.faces):
            normal=m.face_normals[fi]
            if normal@near<0:continue
            tri=xy[face];zz=projected[face,2]
            x0=max(0,int(np.floor(tri[:,0].min())));x1=min(w-1,int(np.ceil(tri[:,0].max())))
            y0=max(0,int(np.floor(tri[:,1].min())));y1=min(h-1,int(np.ceil(tri[:,1].max())))
            if x1<x0 or y1<y0:continue
            a,b,c=tri;den=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1])
            if abs(den)<1e-9:continue
            yy,xx=np.mgrid[y0:y1+1,x0:x1+1];xx=xx+.5;yy=yy+.5
            u=((b[1]-c[1])*(xx-c[0])+(c[0]-b[0])*(yy-c[1]))/den
            v=((c[1]-a[1])*(xx-c[0])+(a[0]-c[0])*(yy-c[1]))/den
            ww=1-u-v;z=u*zz[0]+v*zz[1]+ww*zz[2]
            old=depth[y0:y1+1,x0:x1+1]
            hit=(u>=-1e-6)&(v>=-1e-6)&(ww>=-1e-6)&(z>old)
            old[hit]=z[hit]
            shade=.52+.48*max(0,float(normal@light))
            pixels[y0:y1+1,x0:x1+1][hit]=np.asarray(np.array(color)*shade,dtype=np.uint8)
    return Image.fromarray(pixels)
def load(p,offset=(0,0,0)):
    m=trimesh.load(p,force='mesh');m.apply_translation(offset);return m
parts=[load(OUT/'assembly'/n) for n in ['01-carrier.stl','02-hood.stl','03-visor.stl']]
colors=[(73,96,111),(217,226,230),(51,70,83)]
frame=load(ROOT/'references/original-frame.stl',(-72.7000046,-40.6429755,3))
adapter=load(ROOT/'v2/adapter-spider-v2-FIT-PROTOTYPE.stl',(0,0,-28))
pcb=trimesh.creation.box((64,28,1.6));pcb.apply_translation((0,82,8.8))
assembly=list(zip(parts,colors))+[(frame,(127,144,153)),(adapter,(31,143,183)),(pcb,(28,161,126))]
exploded=[]
for i,(m,c) in enumerate(zip(parts,colors)):
    copy=m.copy()
    if i==1:copy.apply_translation((0,0,65))
    if i==2:copy.apply_translation((0,-18,0))
    exploded.append((copy,c))
exploded.extend([(frame,(127,144,153)),(adapter,(31,143,183)),(pcb,(28,161,126))])
canvas=Image.new('RGB',(1920,1120),(248,248,248));d=ImageDraw.Draw(canvas)
d.text((70,35),'EyeMech ε3.2 / V3',font=font(48,True),fill=(24,45,60))
d.text((70,105),'Nieruchoma obudowa • rzeczywista geometria STL',font=font(27),fill=(65,87,103))
d.text((70,158),'176 × 167 × 85 mm    |    trzy części    |    płytka 64 × 28 mm    |    otwory 47 × 57,214 mm',font=font(23),fill=(65,87,103))
d.line((70,207,1850,207),fill=(32,139,176),width=3)
canvas.paste(render(assembly,880,690,-65,24),(40,280))
canvas.paste(render(exploded,880,690,58,29),(1000,280))
d=ImageDraw.Draw(canvas)
d.text((70,235),'Złożenie',font=font(29,True),fill=(24,45,60))
d.text((1030,235),'Rozłożenie / dostęp do elektroniki',font=font(29,True),fill=(24,45,60))
d.text((70,1005),'Widoki z wyeksportowanych STL. Szary: oryginalna rama. Zielony: obrys płytki. Niebieski: adapter V2.',font=font(21),fill=(65,87,103))
d.text((70,1043),'Ruchome części pominięto. Wydruk wymaga przymiarki z oczami, powiekami, kamerą i przewodami.',font=font(21),fill=(65,87,103))
canvas.save(OUT/'head-v3-cad.png')

# Legible carrier inspection without transparent projected triangles.
carrier_image=render([(parts[0],colors[0]),(pcb,(28,161,126))],1300,900,90,85)
carrier_image.save(OUT/'carrier-and-pcb.png')
print('Rendered actual CAD with depth buffering.')
