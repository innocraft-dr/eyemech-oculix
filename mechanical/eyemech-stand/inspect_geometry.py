"""Read the user's unmodified 3MF and inspect the fixed frame (units: mm)."""
from pathlib import Path
import json
import sys
import zipfile
import xml.etree.ElementTree as ET
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import PolyCollection

sys.stdout.reconfigure(encoding='utf-8')
SOURCE = Path(__file__).resolve().parent / "3D Prints"
OUT = Path(__file__).parent / 'references'
OUT.mkdir(exist_ok=True)
NS = {'m': 'http://schemas.microsoft.com/3dmanufacturing/core/2015/02'}
with zipfile.ZipFile(next(SOURCE.glob('*MG90s - A.3mf'))) as z:
    root = ET.fromstring(z.read('3D/3dmodel.model'))
    obj = next(o for o in root.findall('m:resources/m:object', NS) if o.attrib['id'] == '17')
    vertices = np.array([[float(v.attrib[a]) for a in 'xyz'] for v in obj.findall('m:mesh/m:vertices/m:vertex', NS)])
    faces = np.array([[int(f.attrib[a]) for a in ['v1','v2','v3']] for f in obj.findall('m:mesh/m:triangles/m:triangle', NS)])
    settings = ET.fromstring(z.read('Metadata/model_settings.config'))
    part = next(p for p in settings.findall('.//part') if p.attrib['id'] == '17')
    metadata = {m.attrib['key']:m.attrib['value'] for m in part.findall('metadata')}
    print('FRAME METADATA', json.dumps(metadata, ensure_ascii=False))

np.savez(OUT/'frame.npz', vertices=vertices, faces=faces)
fig, axs = plt.subplots(1, 3, figsize=(17, 7), gridspec_kw={'width_ratios':[1.3,1.3,0.8]})
for ax,(horizontal,vertical,depth),title in zip(axs,[(0,1,2),(0,1,2),(1,2,0)],['Rzut XY od góry','Rzut XY od spodu','Rzut YZ']):
    triangles=vertices[faces]
    order=np.argsort(triangles[:,:,depth].mean(1))
    if title.endswith('spodu'): order=order[::-1]
    polys=triangles[order][:,:,[horizontal,vertical]]
    shades=triangles[order,:,depth].mean(1)
    collection=PolyCollection(polys,linewidth=0.13,edgecolors='#223047',cmap='Blues')
    collection.set_array(shades)
    ax.add_collection(collection)
    ax.autoscale_view();ax.set_aspect('equal');ax.grid(alpha=.2)
    ax.set_title(title);ax.set_xlabel('XYZ'[horizontal]+' [mm]');ax.set_ylabel('XYZ'[vertical]+' [mm]')
fig.suptitle('EyeMech ε3.2 / MG90S A — nieruchoma rama, obiekt 17 / 145,4 × 95,0 × 15,891 mm')
fig.tight_layout()
fig.savefig(OUT/'frame-views.png',dpi=150)
print('Saved frame-views.png')
