"""V5 views rendered from exported print geometry and original reference parts."""
from pathlib import Path
import sys,json
import numpy as np
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT/'.deps'))
INPUT=ROOT if (ROOT/'v2/adapter-spider-v2-FIT-PROTOTYPE.stl').exists() else ROOT/'source-inputs'
import trimesh
from PIL import Image,ImageDraw
from cad_preview import render,font,load
OUT=ROOT/'head-v5'
report=json.loads((OUT/'verification.json').read_text(encoding='utf-8'))
parts=[load(OUT/'assembly'/n) for n in ['01-carrier.stl','02-hood.stl','03-eye-mask.stl']]
colors=[(54,75,87),(188,205,211),(232,236,232)]
refs=[]
for p in sorted((OUT/'references').glob('part-*.stl')):
    key=p.stem[5:]
    c=(235,237,233) if key in ['1','eye-right'] else ((49,66,76) if key in ['25','29','33','37'] else (111,133,145))
    refs.append((load(p),c))
def disk(x,y,z,r,h):
    m=trimesh.creation.cylinder(r,h,sections=64)
    m.apply_transform(trimesh.transformations.rotation_matrix(-np.pi/2,[1,0,0]));m.apply_translation((x,y+h/2,z));return m
for x in [-37.5,37.5]:
    y=report['eye_axes_mm']['y']-14.6;z=report['eye_axes_mm']['z']
    refs.extend([(disk(x,y,z,6.5,.25),(50,140,155)),(disk(x,y-.15,z,3.1,.15),(17,29,35))])
adapter=load(INPUT/'v2/adapter-spider-v2-FIT-PROTOTYPE.stl',(0,0,-28))
assembly=list(zip(parts,colors))+refs+[(adapter,(32,111,142))]
canvas=Image.new('RGB',(1920,1290),(248,248,248));d=ImageDraw.Draw(canvas)
d.text((60,30),'EyeMech ε3.2 / V5',font=font(48,True),fill=(24,45,60))
d.text((60,100),'Wypukłe boki • łukowe sklepienie • zaokrąglony tył',font=font(29),fill=(65,87,103))
d.text((60,151),'Nowy korpus i dopasowana maska  |  202 × 218 × 128 mm  |  zachowane mocowanie EyeMech',font=font(23),fill=(65,87,103))
d.line((60,202,1860,202),fill=(37,130,153),width=3)
canvas.paste(render(assembly,1110,850,-54,18),(0,250))
canvas.paste(render(assembly,790,455,-90,0),(1120,248))
canvas.paste(render(assembly,790,435,0,8),(1120,735))
d=ImageDraw.Draw(canvas)
d.text((60,222),'Nowa bryła',font=font(25,True),fill=(24,45,60))
d.text((1150,222),'Przód',font=font(25,True),fill=(24,45,60))
d.text((1150,714),'Profil',font=font(25,True),fill=(24,45,60))
d.text((60,1190),'Podgląd z rzeczywistych plików STL. Oczy i powieki z oryginalnego projektu; kolory i źrenice poglądowe.',font=font(21),fill=(65,87,103))
d.text((60,1230),'Sprawdzono pozycję referencyjną i mocowania. Pełny ruch mechanizmu wymaga przymiarki.',font=font(21),fill=(65,87,103))
canvas.save(OUT/'head-v5-cad.png')
print('Main V5 preview ready.',flush=True)

exploded=[]
for i,(p,c) in enumerate(zip(parts,colors)):
    q=p.copy()
    if i==1:q.apply_translation((0,0,105))
    if i==2:q.apply_translation((0,-50,0))
    exploded.append((q,c))
pcb=trimesh.creation.box((64,28,1.6));pcb.apply_translation((0,82,8.8))
exploded+=refs+[(adapter,(32,111,142)),(pcb,(28,145,113))]
sheet=Image.new('RGB',(1600,1180),(248,248,248));d=ImageDraw.Draw(sheet)
d.text((60,25),'V5 / części i dostęp do wnętrza',font=font(39,True),fill=(24,45,60))
d.text((60,85),'Nowy nośnik, korpus i maska. Płytka 64 × 28 mm pokazana jako obrys bez złączy.',font=font(22),fill=(65,87,103))
sheet.paste(render(exploded,1490,970,-54,20),(50,145))
sheet.save(OUT/'head-v5-exploded.png')
render([(parts[1],colors[1])],1200,900,45,22).save(OUT/'hood-v5-rear.png')
print('All V5 previews rendered.',flush=True)
