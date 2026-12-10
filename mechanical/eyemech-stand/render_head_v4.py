"""V4 previews from actual exported geometry, including reference eye/lid pose."""
from pathlib import Path
import json,sys
import numpy as np
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT/'.deps'))
import trimesh
from PIL import Image,ImageDraw
from cad_preview import render,font,load
OUT=ROOT/'head-v4';report=json.loads((OUT/'verification.json').read_text(encoding='utf-8'))
parts=[load(OUT/'assembly'/n) for n in ['01-carrier.stl','02-hood.stl','03-eye-mask.stl']]
colors=[(57,78,90),(177,194,203),(231,235,229)]
refs=[]
for p in sorted((OUT/'references').glob('part-*.stl')):
    key=p.stem[5:]
    color=(235,237,233) if key in ['1','eye-right'] else ((49,66,76) if key in ['25','29','33','37'] else (111,133,145))
    refs.append((load(p),color))
def disk(x,y,z,r,h):
    m=trimesh.creation.cylinder(r,h,sections=64)
    m.apply_transform(trimesh.transformations.rotation_matrix(-np.pi/2,[1,0,0]));m.apply_translation((x,y+h/2,z));return m
# Colored discs only explain gaze in the preview; they are not exported print parts.
for x in [-37.5,37.5]:
    y=report['eye_axes_mm']['y']-14.6;z=report['eye_axes_mm']['z']
    refs.extend([(disk(x,y,z,6.5,.25),(50,140,155)),(disk(x,y-.15,z,3.1,.15),(17,29,35))])
adapter=load(ROOT/'v2/adapter-spider-v2-FIT-PROTOTYPE.stl',(0,0,-28))
assembly=list(zip(parts,colors))+refs+[(adapter,(32,111,142))]

canvas=Image.new('RGB',(1920,1170),(248,248,248));d=ImageDraw.Draw(canvas)
d.text((65,30),'EyeMech ε3.2 / V4',font=font(48,True),fill=(24,45,60))
d.text((65,100),'Zaokrąglona maska dopasowana wokół obu oczu',font=font(29),fill=(65,87,103))
d.text((65,153),'Dwa otwory Ø48 mm  •  rozstaw osi 75 mm  •  łagodny mostek  •  zgodność z osłoną V3',font=font(23),fill=(65,87,103))
d.line((65,203,1855,203),fill=(37,130,153),width=3)
canvas.paste(render(assembly,1060,760,-65,14),(15,245))
canvas.paste(render(assembly,785,580,-90,0),(1110,285))
d=ImageDraw.Draw(canvas)
d.text((65,222),'Widok przestrzenny',font=font(25,True),fill=(24,45,60))
d.text((1140,245),'Przód',font=font(25,True),fill=(24,45,60))
d.text((1140,895),'Oczy i powieki z oryginalnego projektu.',font=font(21),fill=(65,87,103))
d.text((1140,930),'Pozycja referencyjna z danych części 3MF.',font=font(21),fill=(65,87,103))
d.text((65,1055),'Geometria maski pochodzi z pliku STL. Kolory i źrenice są poglądowe.',font=font(22),fill=(65,87,103))
d.text((65,1095),'Dołączono cienki sprawdzian otworów. Pełny ruch powiek i kamerę sprawdź podczas przymiarki.',font=font(22),fill=(65,87,103))
canvas.save(OUT/'head-v4-cad.png')
render([(parts[2],colors[2])],1300,900,-65,20).save(OUT/'mask-v4-detail.png')
print('V4 CAD previews rendered.')
