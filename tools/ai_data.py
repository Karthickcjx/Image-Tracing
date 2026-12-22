"""Build deterministic local face datasets without sending images anywhere."""
import argparse
from collections import Counter
import json
from pathlib import Path

import cv2
import numpy as np
from shapely import Polygon

from engine.designer import trace_parts
from engine.face_data import canonical,digest,features,observation
from engine.parts import TYPES
from tools.groundtruth import run,compare,project
from tools.synth_parts import compose,PITCH


def labelled(image,result,refs,types,source,annotator,stamp):
    pitch = result.report["pitch"]
    pred = {p.id:Polygon(np.array(p.visible_outline["points"])/pitch) for p in result.parts}
    matches = compare(refs,pred,pitch)
    values = features(result)
    parts = {p.id:p for p in result.parts}
    for match in matches["matches"]:
        key = match["part"]
        label = types[match["reference"]]
        if label and label not in (*TYPES,"space"):
            raise ValueError(f"Unknown type {label}")
        yield observation(image,result,parts[key],values[key],source,annotator,stamp,
                          is_part=label!="space",type=None if label=="space" else label)


def hand(pair):
    pair = dict(pair)
    png = Path(pair.pop("png"))
    model = Path(pair.pop("model"))
    annotator = pair.pop("annotator")
    stamp = pair.pop("timestamp")
    data = run(model,png,**pair)
    if not data["eligible_for_hand_accuracy"]:
        raise ValueError("Registration failed or different drawing version")
    image = cv2.cvtColor(cv2.imread(str(png)),cv2.COLOR_BGR2RGB)
    result = trace_parts(image,data["segmentation_pitch"])
    window = Polygon(data["roi"])
    refs = {r["id"]:Polygon(project(r["points_mm"],data["registration"]))
            for r in data["curves"] if r["closed"]}
    refs = {i:p for i,p in refs.items() if window.covers(p.centroid)}
    yield from labelled(image,result,refs,{r["id"]:r["type"] for r in data["curves"]},
                        "hand_traced",annotator,stamp)


def synthetic(count):
    for i in range(count):
        image,truth,_ = compose(i%36,variation=i)
        # Insert a known enclosed void in the spare lower-right corner.
        # Its outer rim is a band and the inner contour encloses negative space.
        center = (490,495)
        radius = 43+i%16
        for size in (radius,radius-14):
            cv2.circle(image,center,size,0,2+i%3)
        from shapely import Point
        from shapely.affinity import scale
        refs = {k:scale(t["visible"],xfact=1/PITCH,yfact=1/PITCH,origin=(0,0)) for k,t in enumerate(truth)}
        labels = {k:t["type"] for k,t in enumerate(truth)}
        for k,size,name in ((8,radius,"band"),(9,radius-14,"space")):
            refs[k] = Point(490.5,495.5).buffer(size)
            labels[k] = name
        result = trace_parts(image,PITCH)
        yield from labelled(image,result,refs,labels,"synthetic","compose-v1",None)


def active_events(path):
    sessions = {}
    for index,line in enumerate(Path(path).read_bytes().splitlines()):
        record = json.loads(line)
        active,undone = sessions.setdefault(record["session"],([],[]))
        action = record["event"]["action"]
        if action=="undo":
            if active:
                undone.append(active.pop())
        elif action=="redo":
            if undone:
                active.append(undone.pop())
        else:
            active.append((index,record))
            undone.clear()
    for _,event in sorted(entry for active,_ in sessions.values() for entry in active):
        yield event


def corrections(path):
    latest = {}
    for event in active_events(path):
        for row in event["rows"]:
            key = row["geometry_sha256"]
            if row["labels"]["is_part"] is not None or key not in latest:
                if key in latest:
                    for field in ("group_id","z_order"):
                        row["labels"][field] = latest[key]["labels"].get(field)
                latest[key] = row
            if event["event"]["action"] in ("group","ungroup"):
                latest[key]["labels"]["group_id"] = row["labels"]["group_id"]
            if row["labels"]["z_order"] is not None:
                latest[key]["labels"]["z_order"] = row["labels"]["z_order"]
    yield from latest.values()


def build(rows,out):
    out = Path(out)
    out.mkdir(parents=True,exist_ok=True)
    rows = sorted(rows,key=canonical)
    payload = b"".join(canonical(row)+b"\n" for row in rows)
    counts = {}
    for source in ("hand_traced","editor_correction","synthetic","rule_default"):
        subset = [r for r in rows if r["label_source"]==source]
        counts[source] = dict(drawings=len({r["drawing_id"] for r in subset}),faces=len(subset),
            types=Counter(r["labels"]["type"] or ("space" if r["labels"]["is_part"] is False
                         else "unknown") for r in subset))
    report = dict(sha256=digest(payload),counts=counts,under_20_real_examples=[
        k for k in (*TYPES,"space") if sum(counts[s]["types"][k] for s in ("hand_traced","editor_correction"))<20])
    (out/"faces.jsonl").write_bytes(payload)
    (out/"dataset.json").write_bytes(canonical(report))
    return report


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pairs",type=Path)
    parser.add_argument("--project",type=Path)
    parser.add_argument("--synthetic",type=int,default=0)
    parser.add_argument("--out",type=Path,default=Path("build/ai"))
    args = parser.parse_args()
    data = list(synthetic(args.synthetic))
    if args.pairs:
        for pair in json.loads(args.pairs.read_text(encoding="utf8")):
            data.extend(hand(pair))
    if args.project:
        for path in sorted((args.project/".filigree").glob("*/corrections.jsonl")):
            data.extend(corrections(path))
    print(build(data,args.out))
