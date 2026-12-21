"""Additional unseen capture and shape probes with a CAD-referenced threshold."""
from pathlib import Path
import json

import cv2
import numpy as np

from engine import fiducial as fid
from tools.attribution import render, evaluate
from tools.corner_cases import _render
from tools.target_study import OUT, photograph, scene


def probes():
    """Reserve new seeds, tilt, partial occlusion, tip angles and glare position."""
    profile = json.loads((OUT/"profile.json").read_text())
    from tools.target_study import rig
    image,truth = render("band",1817,.04)
    tilted = photograph(scene(image),rig(),7.3,2.)
    for name in ("tilted","occluded"):
        frame = tilted.copy()
        if name=="occluded":
            frame[:190,:390] = 255
        fixed,t = fid.rectify(frame,profile)
        yield name,fixed,[p-fid.GUARD for p in truth],.04,t.plane["check_rms_mm"]
    for seed in (811,949):
        yield f"heart_{seed}",*render("heart",seed,.01),.01,None
    for angle in (13,24,38):
        x = 300*np.tan(np.deg2rad(angle/2))
        polygon = np.array([[0,0],[x,300],[-x,300]])+[250.39,62.76]
        yield f"spike_{angle}",_render(polygon),[polygon*.04],.04,None
    yield "coarse",*render("band",1453,.05),.05,None
    image,truth = render("prongs",879,.04)
    y,x = np.indices(image.shape)
    image = np.clip(image+214*np.exp(-((x-431)**2+(y-251)**2)/140),0,255)
    yield "corner_glare",image.astype(np.uint8),truth,.04,None


def run() -> dict:
    """Store stage references separately and count missing paths as failures."""
    results = {}
    for name,image,truth,pitch,check in probes():
        row = evaluate(image,truth,pitch)
        row.update(pitch=pitch,check_rms_mm=check,passed=bool("failure" not in row and row["D"]["max_mm"]<=.035))
        results[name] = row
        print(name,row["passed"],row.get("D",{}).get("max_mm"),flush=True)
    return results


def tip_check() -> dict:
    """Repeat the new capture probes with the optional tip estimator enabled."""
    from engine.trace import trace
    from tools.jewellery import outline
    from tools.attribution import metrics
    results = {}
    for name,image,truth,pitch,_ in probes():
        try:
            loops = trace(image,pitch,.035,mode="advanced",stable_tips=True)["loops"]
            if len(loops)!=len(truth):
                raise ValueError("Incorrect loop count")
            results[name] = metrics([outline(l) for l in loops],truth)
        except ValueError as exc:
            results[name] = dict(failure=str(exc))
    return results


if __name__=="__main__":
    Path("docs/tip_holdout.json").write_text(json.dumps(tip_check(),indent=2,allow_nan=False),encoding="utf8")
    Path("docs/heldout_metrology.json").write_text(json.dumps(run(),indent=2,allow_nan=False),encoding="utf8")
