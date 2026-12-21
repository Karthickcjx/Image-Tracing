"""Phase and angle study on fixed physical tips and the heart regression."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import json

import cv2
import numpy as np
import shapely as sh

from engine.trace import trace
from tools.attribution import render, metrics
from tools.degrade import degrade
from tools.jewellery import outline
from tools.synth import save

SHAPES = ("12","30","60","90","120","150","cusp")
ROTATIONS = (0,19,43,72)
PITCHES = (.01,.04)
LIMIT = .035


def fixture(shape: str, rotation: int, phase: int, pitch: float) -> tuple:
    """A six-mm long tip with 3.5 mm arms, or a tapered semicubical cusp."""
    if shape=="cusp":
        t = np.linspace(0,1,1025)
        arm = np.column_stack((1.75*t**3,6*t**2))
        polygon = np.vstack((arm,arm[:0:-1]*[-1,1]))
    else:
        a = np.radians(int(shape)/2)
        x,y = 3.5*np.sin(a),3.5*np.cos(a)
        polygon = np.array([[0,0],[x,y],[x,6],[-x,6],[-x,y]])
    angle = np.deg2rad(rotation)
    rot = np.array([[np.cos(angle),np.sin(angle)],[-np.sin(angle),np.cos(angle)]])
    offset = np.array([phase/12,(phase*5%12)/12])
    truth = (polygon-[0,3])@rot+6+pitch*offset
    n = round(12/pitch)
    im = np.full((n*8,n*8),230,np.uint8)
    cv2.fillPoly(im,[np.rint(truth*8/pitch-.5).astype(np.int32)],35)
    gray = cv2.resize(im,(n,n),interpolation=cv2.INTER_AREA)
    return cv2.GaussianBlur(gray,(7,7),.65),truth,rot[1]


def measure(args: tuple) -> list[dict]:
    """Measure the designated tip independently from candidate selection."""
    cv2.setNumThreads(1)
    shape,rotation,pitch = args
    rows = []
    for phase in range(12):
        frame,truth,axis = fixture(shape,rotation,phase,pitch)
        row = dict(shape=shape,rotation=rotation,pitch=pitch,phase=phase)
        for key,opts in (("before",dict(corners=True)),("after",dict(stable_tips=True))):
            try:
                result = trace(frame,pitch,LIMIT,mode="advanced",**opts)
                loop, = result["loops"]
                path = outline(loop)
                error = sh.Point(truth[0]).distance(sh.LinearRing(path))
                row[key] = error
                if key=="after":
                    tips = loop["tips"]
                    nearest = min(tips,key=lambda t:np.linalg.norm(t["position_mm"]-truth[0]),default=None)
                    detected = nearest is not None and np.linalg.norm(nearest["position_mm"]-truth[0])<14*pitch
                    row.update(detected=bool(detected),flag=bool(detected and nearest["low_confidence"]),
                               shortening_mm=float(np.min((path-truth[0])@axis)))
                    if detected:
                        row.update(prediction_mm=nearest["prediction_mm"],review_mm=nearest["review_mm"],
                                   method=nearest["method"],angle=nearest["angle_deg"])
            except ValueError as exc:
                row[key+"_failure"] = str(exc)
        rows.append(row)
    return rows


def summarize(rows: list[dict]) -> dict:
    """Report phase spreads and warning rates with failures in the denominator."""
    records = []
    for key in dict.fromkeys((r["shape"],r["rotation"],r["pitch"]) for r in rows):
        selected = [r for r in rows if (r["shape"],r["rotation"],r["pitch"])==key]
        item = dict(shape=key[0],rotation=key[1],pitch=key[2],detected=sum(r.get("detected",False) for r in selected))
        for mode in ("before","after"):
            a = [r[mode] for r in selected if mode in r]
            item[mode] = dict(valid=len(a),max_mm=max(a) if a else None,
                              spread_mm=max(a)-min(a) if len(a)==12 else None)
        records.append(item)
    positives = [r for r in rows if r.get("after",np.inf)>LIMIT]
    negatives = [r for r in rows if r.get("after",np.inf)<=LIMIT]
    return dict(groups=records,positives=len(positives),negatives=len(negatives),
                hits=sum(r.get("flag",False) for r in positives),
                false_alarms=sum(r["flag"] for r in negatives))


def hearts() -> list[dict]:
    """Replay attribution phases and identical-seed capture ablations."""
    frames = [(str(seed),*render("heart",seed,.005),.005) for seed in (137,211,307)]
    folder = Path("build/synthetic")
    clean = cv2.imread(str(folder/"heart-0.png"),0)
    truth = [np.array(json.loads((folder/"heart.cad.json").read_text())["outer"])]
    for label,options in (("heart-1",{}),("no_warps",dict(perspective=0,radial=0))):
        gray = degrade(clean,.2,143,**options)[0]
        frames.append((label,gray,truth,.04))
    result = []
    for label,image,truth,pitch in frames:
        row = dict(name=label)
        for key,options in (("before",dict(corners=True)),("after",dict(stable_tips=True))):
            r = trace(image,pitch,LIMIT,mode="advanced",**options)
            loop, = r["loops"]
            row[key] = dict(**metrics([outline(loop)],truth),review=r.get("corner_review"),
                            alternatives=loop.get("tips",loop.get("corners",[])))
        result.append(row)
    return result


if __name__=="__main__":
    jobs = [(shape,a,p) for shape in SHAPES for a in ROTATIONS for p in PITCHES]
    with ProcessPoolExecutor(max_workers=6) as pool:
        rows = [row for batch in pool.map(measure,jobs) for row in batch]
    save(Path("docs/phase.json"),dict(reference="CAD vertex to D boundary in mm",rows=rows,
                                     hearts=hearts(),**summarize(rows)))
