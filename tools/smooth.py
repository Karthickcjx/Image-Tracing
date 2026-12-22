"""Offline shape study and inspectable exports. Run from repository root."""
from pathlib import Path
from copy import deepcopy

import numpy as np
import cv2
from engine.smooth import trace_parts,trace_border
from engine.part_export import export_parts
from tools.designer_review import source,PITCH

OUT = Path("build/smooth")
MODES = {"graph":"Designer graph","inner":"Inner edge","centre":"Centreline","outer":"Outer edge"}


def synthetic():
    image = np.full((440,720),255,np.uint8)
    rng = np.random.default_rng(410)
    t = np.linspace(0,2*np.pi,500)
    for x,y,a,b in [(110,118,85,85),(320,118,92,64),(542,118,102,72)]:
        path = np.column_stack([x+a*np.cos(t),y+b*np.sin(t)])
        for i,pt in enumerate(path):
            radius = 4+np.sin(11*t[i])+rng.normal(0,.28)
            cv2.circle(image,tuple(np.rint(pt).astype(int)),round(radius),0,-1,cv2.LINE_AA)
    cv2.rectangle(image,(65,245),(640,390),0,7,cv2.LINE_AA)
    cv2.line(image,(355,245),(355,390),0,7,cv2.LINE_AA)
    return np.clip(cv2.GaussianBlur(image,(5,5),.8)+rng.normal(0,6,image.shape),0,255).astype(np.uint8)


def generate(name,image):
    graph = trace_parts(image,PITCH)
    cache = {}
    for key,label in MODES.items():
        result = graph if key=="graph" else trace_border(image,PITCH,label,baseline=graph,cache=cache)
        data = deepcopy(result)
        if name=="tikka":
            # Whole curves crossing the crop stay intact, including their coordinates.
            keep = {p.id for p in data.parts if np.max(np.asarray(p.displayed["points"])[:,1])>=len(image)*PITCH/2}
            for p in data.parts:
                if p.id in keep:
                    while p.parent_id and p.parent_id not in keep:
                        keep.add(p.parent_id)
                        p = next(a for a in data.parts if a.id==p.parent_id)
            data.parts = [p for p in data.parts if p.id in keep]
            data.open_curves = [e for e in data.open_curves if e["part_id"] in keep or
                                (e["part_id"] is None and np.max(np.array(e["points"])[:,1])>=len(image)*PITCH/2)]
        print(name,key,len(data.parts),flush=True)
        path = OUT/f"{name}-{key}.3dm"
        auth = dict(method="Unscaled",acknowledged=True) if name=="tikka" else dict(method="Synthetic",mm_per_px=PITCH)
        export_parts(path,data,len(image)*PITCH,source=auth)


if __name__=="__main__":
    OUT.mkdir(parents=True,exist_ok=True)
    generate("synthetic",synthetic())
    generate("tikka",source())
