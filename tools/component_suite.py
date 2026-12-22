"""Repeatable coverage and detail checks across designs and noise levels."""
import json
from pathlib import Path
import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment
from shapely import Polygon
from engine.components import trace_components
from engine.smooth import curvature,uniform
from scipy.ndimage import uniform_filter1d
from tools.rhino_style import flips
from tools.synth_parts import compose,PITCH


def check(image,pitch,truth=None,prior=False):
    from engine.strokes import trace_shared
    data = (trace_shared if prior else trace_components)(image,pitch)
    canvas = np.zeros_like(image)
    loops = []
    turns = []
    for p in data.parts:
        # Use only visible evidence to avoid crediting guessed geometry.
        points = np.array(p.visible_outline["points"])
        loops.append(Polygon(points))
        q = uniform(points,loops[-1].length/600)
        turns.append(len(flips(curvature(uniform_filter1d(q,5,mode="wrap",axis=0)),.02)))
        cv2.polylines(canvas,[np.rint((points/pitch-.5)*256).astype("int32")],True,255,1,shift=8)
    for f in data.open_curves:
        points = np.array(f.get("original_points",f["points"]))
        cv2.polylines(canvas,[np.rint((points/pitch-.5)*256).astype("int32")],False,255,1,shift=8)
    mask = image<128
    skeleton = cv2.ximgproc.thinning(mask.astype("uint8")*255)>0
    dist = cv2.distanceTransform(np.uint8(~(mask&(canvas>0))),cv2.DIST_L2,5)
    row = dict(parts=len(loops),open=len(data.open_curves),inferred=sum(bool(p.outline.get("component_fit")) for p in data.parts),
               recall_pct=round(100*float(np.mean(dist[skeleton]<=data.report["stroke_px"]/2)),2),
               flips=round(float(np.mean(turns)),2) if turns else None)
    if truth:
        scores = np.array([[poly.intersection(t["visible"]).area/poly.union(t["visible"]).area
                            for poly in loops] for t in truth])
        pairs = [(i,j) for i,j in zip(*linear_sum_assignment(-scores)) if scores[i,j]>=.5]
        row.update(truth=len(truth),matched=len(pairs),false_positive=len(loops)-len(pairs))
        row["completion_iou"] = []
        for i,j in pairs:
            p = data.parts[j]
            if p.outline.get("component_fit"):
                def iou(poly):
                    return poly.intersection(truth[i]["full"]).area/poly.union(truth[i]["full"]).area
                row["completion_iou"].append([iou(loops[j]),iou(Polygon(p.displayed["points"]))])
    return row


def run(folder):
    rows = {}
    def evaluate(name,*args):
        try:
            rows[name] = check(*args)
        except (ValueError,ArithmeticError) as exc:
            rows[name] = dict(error=str(exc))
        print(name,rows[name],flush=True)
        path = Path("build/components/suite.json")
        path.parent.mkdir(exist_ok=True,parents=True)
        path.write_text(json.dumps(rows,indent=2,allow_nan=False))
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() in (".png",".jpg",".jpeg"):
            image = cv2.imread(str(path),0)
            evaluate(path.name,image,.03)
            evaluate("prior-"+path.name,image,.03,None,True)
    for i in (0,7,14,21,28,35):
        image,truth,_ = compose(i)
        evaluate(f"clean-{i}",image,PITCH,truth)
        noisy = cv2.GaussianBlur(image,(3,3),.7).astype(float)
        noisy += np.random.default_rng(33+i).normal(0,12,image.shape)
        evaluate(f"noise-{i}",np.clip(noisy,0,255).astype("uint8"),PITCH,truth)


if __name__=="__main__":
    import sys
    run(Path(sys.argv[1]))
