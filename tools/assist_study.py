"""Local CPU prompt tests using known synthetic circles and Tikka face probes."""
from pathlib import Path
import json
import time
import cv2
import numpy as np
from shapely import Polygon
from engine.assistance import Prompts
from engine.designer import trace_parts
from engine.parts import Part,PartSet
from engine.retrain import pair_fit
from tools.designer_review import source

def measure(image,result,targets):
    start = time.perf_counter()
    sam = Prompts(image,result,Path("build/ai/click-cache"),Path("build/ai/sam"))
    setup = time.perf_counter()-start
    times,rows = [],[]
    for key,(x,y) in targets:
        sam.points = []
        t = time.perf_counter()
        first = sam.apply((x,y))
        times.append(1000*(time.perf_counter()-t))
        t = time.perf_counter()
        second = sam.apply((x+2,y+1))
        times.append(1000*(time.perf_counter()-t))
        rows.append(dict(key=key,first=first,second=second))
    return dict(encoder_or_cache_s=setup,decoder_ms_median=float(np.median(times)),
                decoder_ms_max=max(times),n=len(rows),one=sum(r["first"]==[r["key"]] for r in rows),
                two=sum(r["second"]==[r["key"]] for r in rows),cases=rows)

def run():
    image=np.full((440,560,3),255,np.uint8)
    centers=[(75+135*i,80+140*j) for i in range(4) for j in range(3)]
    for k,center in enumerate(centers):
        cv2.circle(image,center,28+k*2,(0,0,0),2+k%3)
    result=trace_parts(image,.03)
    targets=[(min(result.parts,key=lambda p:np.linalg.norm(np.array(p.centroid)/.03-c)).id,c) for c in centers]
    assert len(set(k for k,c in targets))==len(centers)
    synthetic=measure(image,result,targets)
    raw=json.loads(Path("build/parts/designer.json").read_bytes())
    raw["parts"]=[Part(**p) for p in raw["parts"]]
    data=PartSet(**raw)
    targets=[]
    for p in data.parts[::8]:
        poly=Polygon(p.visible_outline["points"])
        targets.append((p.id,np.array(poly.representative_point().coords[0])/.03))
    tikka=measure(cv2.cvtColor(source(),cv2.COLOR_GRAY2RGB),data,targets)
    study=dict(synthetic_circles=synthetic,tikka_self_referenced=tikka,synthetic_pairs=pair_fit([])[1])
    Path("docs/assist_study.json").write_text(json.dumps(study,indent=2))
    for key,stats in study.items():
        print(key,{k:v for k,v in stats.items() if k!="cases"})


if __name__=="__main__":
    run()
