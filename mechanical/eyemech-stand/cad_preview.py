"""Orthographic depth-buffer render of exported STL geometry, without AI imagery."""
from pathlib import Path
import sys
import numpy as np
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT/'.deps'))
import trimesh
from PIL import Image, ImageDraw, ImageFont
OUT=ROOT/'head-v4'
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
