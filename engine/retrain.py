"""Deterministic local training. Each version is staged before publication."""
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np
from shapely import Point

from .assistance import pairs
from .face_data import canonical,digest
from .local_ai import CLASSES,REGISTRY,load_preview,probabilities
from .parts import Part,PartSet,curve
from tools.ai_data import active_events,corrections
from tools.ai_eval import split,fit,target,evaluate


def examples(index):
    """Three repeated beads on a component plus neighbouring independent shapes."""
    rng = np.random.default_rng(4520+index)
    parts = []
    for j in range(4):
        radius = rng.uniform(6,12)
        gap = rng.uniform(.1,1.9)
        for k in range(4):
            x = 20+k*(2*radius+gap)
            y = 45*j+20
            r = radius if k<3 else radius*rng.uniform(.5,1.)
            shape = curve(Point(x,y).buffer(r).exterior.coords)
            name = "bead" if k<3 or index%3==0 else "petal"
            parts.append(Part(len(parts)+1,shape,shape,type=name))
    result = PartSet(parts,[],[],[],dict(pitch=1))
    for (a,b),features in pairs(result):
        same = (a-1)//4==(b-1)//4 and a%4!=0 and b%4!=0
        yield features,int(same)


def pair_fit(extra):
    rows = [sample for i in range(30) for sample in examples(i)]+extra
    x = np.array([[1,*v] for v,_ in rows])
    y = np.array([label for _,label in rows])
    weights = np.zeros(x.shape[1])
    for _ in range(30):
        p = 1/(1+np.exp(-np.clip(x@weights,-40,40)))
        h = (x.T*(p*(1-p)))@x+.2*np.eye(x.shape[1])
        weights -= np.linalg.solve(h,x.T@(p-y)+.2*weights)
    test = [s for i in range(30,40) for s in examples(i)]
    truth = np.array([label for _,label in test],bool)
    scores = np.array([[1,*v] for v,_ in test])@weights
    pred = scores>=np.log(.93/.07)
    return weights.tolist(),dict(drawings=10,pairs=len(test),suggested=int(pred.sum()),
        precision=float(truth[pred].mean()) if pred.any() else None,
        recall=float(pred[truth].mean()))


def base_rows():
    payload = REGISTRY.with_name("base.json.gz").read_bytes()
    if digest(payload)!="185c1831e1f59870b617cf283b206a7117a7a2ef10c50dd518a8f0d5844eebe6":
        raise ValueError("Invalid base data")
    return json.loads(gzip.decompress(payload))


def score(model,rows):
    forest,spec = model
    x = [[row["descriptors"][k] for k in spec["inputs"]] for row in rows]
    return evaluate(rows,probabilities(forest,x,spec["temperature"]))


def version_model(path):
    return load_preview(path/"face.xml",path/"registry.yaml")


def train(project,root,progress=print):
    cv2.setNumThreads(1)
    progress("Reading project corrections")
    train_rows,val,test = split(base_rows())
    records = []
    pair_records = []
    for path in sorted((Path(project)/".filigree").glob("*/corrections.jsonl")):
        records.extend(r for r in corrections(path) if target(r))
        for event in active_events(path):
            pair_records.extend((event["image_sha256"],pair) for pair in event.get("pairs",[]))
    fixed = {r["image_sha256"] for r in val+test}
    records = [r for r in records if r["image_sha256"] not in fixed]
    # A drawing's partition must not change when other images are added.
    keys = {r["drawing_id"] for r in records} | {key for key,_ in pair_records}
    held = {key for key in keys if int(key[:8],16)%5==0}
    extra = [(pair["x"],pair["same"]) for key,pair in pair_records if key not in held|fixed]
    real = [r for r in records if r["drawing_id"] in held]
    training = train_rows+[r for r in records if r["drawing_id"] not in held]
    progress("Training face forest")
    baseline,base_names,base_temp,_ = fit(train_rows,val)
    base = (baseline,dict(inputs=base_names,temperature=base_temp))
    active = root/"active.txt"
    current = active.read_text().strip() if active.exists() else "base"
    if current not in ("base","forest"):
        base = version_model(root/current)
    forest,names,temp,median = fit(training,val)
    progress("Training pair classifier")
    weights,pair_stats = pair_fit(extra)
    training_hash = digest(canonical([training,extra]))
    progress("Evaluating held-out drawings")
    root.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp)/"version"
        stage.mkdir()
        file = stage/"face.xml"
        forest.save(str(file))
        blob = file.read_bytes()
        pair_blob = canonical(weights)
        (stage/"pairs.json").write_bytes(pair_blob)
        version = digest(canonical([training_hash,digest(blob),digest(pair_blob),sorted(held),current,real]))[:20]
        spec = dict(version=version,source="Local synthetic controls and project corrections",
                    licence="Private local use",sha256=digest(blob),bytes=len(blob),inputs=names,
                    temperature=temp,median=median,trained_classes=sorted({target(r) for r in training}),
                    training_hash=training_hash,outputs=list(CLASSES))
        candidate = (forest,spec)
        after,before = score(candidate,test),score(base,test)
        reference = score(base,real) if real else None
        proposed = score(candidate,real) if real else None
        adopt = False
        reason = "Insufficient held-out project drawings. Preview only."
        if real:
            old,new = reference["forest"],proposed["forest"]
            stable = all(v["recall"] is None or new["per_type"][k]["recall"]>=v["recall"]-.02
                         for k,v in old["per_type"].items())
            adopt = (proposed["drawings"]>=3 and stable and new["top1"]>old["top1"] and
                     proposed["ci95"][0]>0 and after["forest"]["top1"]>=before["forest"]["top1"])
            reason = "Improved on held-out drawings" if adopt else "Held-out improvement gate failed"
        metrics = dict(version=version,previous=current,training_hash=training_hash,
                       project_rows=len(records),pair_labels=len(extra),pairs=pair_stats,
                       synthetic_before=before,synthetic_after=after,project_before=reference,
                       project_after=proposed,adopt=adopt,reason=reason)
        (stage/"metrics.json").write_bytes(canonical(metrics))
        (stage/"registry.yaml").write_bytes(canonical(dict(models={"face-preview":spec,
            "pairs":dict(version=version,sha256=digest(pair_blob),bytes=len(pair_blob),
                         licence="Private local use",source="Local synthetic pairs and correction log",
                         inputs="pair descriptors",outputs="same-component probability")})))
        dest = root/version
        if not dest.exists():
            stage.rename(dest)
        if adopt and (active.read_text().strip() if active.exists() else "base")==current:
            marker = Path(tmp)/"active"
            marker.write_text(version)
            marker.replace(active)
    progress(reason+" Version "+version)
    return metrics
