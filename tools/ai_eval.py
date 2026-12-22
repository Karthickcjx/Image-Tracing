"""Offline, drawing-disjoint OpenCV forest experiment."""
from collections import Counter
import json
from pathlib import Path
import cv2
import numpy as np
from engine.face_data import digest
from engine.local_ai import CLASSES,probabilities,REGISTRY


def target(row):
    label = row["labels"]
    return "space" if label["is_part"] is False else label["type"]


def split(rows):
    ids = sorted({r["drawing_id"] for r in rows})
    if len(ids)<5:
        raise ValueError("At least five synthetic drawings required")
    groups = [[r for r in rows if r["drawing_id"] in subset]
              for subset in (set(ids)-set(ids[::5])-set(ids[1::5]),ids[1::5],ids[::5])]
    seen = set()
    for group in groups:
        hashes = {row["image_sha256"] for row in group}
        if hashes & seen:
            raise ValueError("Image leakage across drawing splits")
        seen.update(hashes)
    return groups


def fit(train,val):
    names = sorted(train[0]["descriptors"])
    def inputs(rows):
        return np.array([[r["descriptors"][k] for k in names] for r in rows],np.float32)
    def labels(rows):
        return np.array([CLASSES.index(target(r)) for r in rows],np.int32)
    cv2.setRNGSeed(5249)
    forest = cv2.ml.RTrees_create()
    forest.setMaxDepth(8)
    forest.setMinSampleCount(3)
    forest.setTermCriteria((cv2.TERM_CRITERIA_MAX_ITER,96,0.))
    forest.train(inputs(train),cv2.ml.ROW_SAMPLE,labels(train))
    def loss(t):
        p = probabilities(forest,inputs(val),t)
        return -np.log(p[np.arange(len(val)),labels(val)].clip(1e-12)).mean()
    temperature = min([.6,.8,1.,1.25,1.5,2.,3.],key=loss)
    return forest,names,temperature,np.median(inputs(train),axis=0).tolist()


def metrics(truth,predicted,second):
    matrix = {k:Counter(b for a,b in zip(truth,predicted) if a==k) for k in CLASSES}
    per_type = {}
    for k in CLASSES:
        hits = matrix[k][k]
        per_type[k] = dict(precision=hits/predicted.count(k) if k in predicted else None,
                           recall=hits/truth.count(k) if k in truth else None)
    correct = [a==b for a,b in zip(truth,predicted)]
    physical = [i for i,k in enumerate(truth) if k!="space"]
    return dict(confusion=matrix,per_type=per_type,top1=sum(correct)/len(truth),
                top2=sum(a in (b,c) for a,b,c in zip(truth,predicted,second))/len(truth) if second else None,
                type_top1=sum(correct[i] for i in physical)/len(physical) if physical else None,
                part_space=sum((a=="space")== (b=="space") for a,b in zip(truth,predicted))/len(truth))


def evaluate(test,prob):
    truth = [target(r) for r in test]
    rules = [r["rule"] for r in test]
    best = np.argsort(-prob,axis=1,kind="stable")
    first,second = [[CLASSES[j] for j in col] for col in best[:,:2].T]
    correct = np.array(first)==truth
    scores = prob.max(axis=1)
    bins = []
    for i in range(10):
        mask = np.minimum((10*scores).astype(int),9)==i
        if mask.any():
            bins.append(dict(lower=i/10,count=int(mask.sum()),mean=float(scores[mask].mean()),
                             observed=float(correct[mask].mean())))
    ids = np.array([r["drawing_id"] for r in test])
    delta = correct.astype(float)-(np.array(rules)==truth)
    differences = [delta[ids==d].mean() for d in sorted(set(ids))]
    ci = np.random.default_rng(5249).choice(differences,(2000,len(differences))).mean(axis=1)
    return dict(drawings=len(differences),faces=len(test),rules=metrics(truth,rules,None),
                forest=metrics(truth,first,second),reliability=bins,
                drawing_mean_delta=float(np.mean(differences)),ci95=np.quantile(ci,[.025,.975]).tolist())


def leave_one_out(real,train,val):
    """Use synthetic controls for calibration when real drawings are scarce."""
    ids = sorted({r["drawing_id"] for r in real})
    if len(ids)<2:
        return None
    held,prob = [],[]
    for drawing in ids:
        fold = [r for r in real if r["drawing_id"]==drawing]
        other = [r for r in real if r["drawing_id"]!=drawing]
        hashes = {r["image_sha256"] for r in fold}
        if any(r["image_sha256"] in hashes for r in other+train+val):
            raise ValueError("Held-out drawing leaked into training or calibration")
        forest,names,temp,_ = fit(train+other,val)
        x = [[r["descriptors"][k] for k in names] for r in fold]
        prob.extend(probabilities(forest,x,temp))
        held.extend(fold)
    return evaluate(held,np.array(prob))


def run(folder):
    cv2.setNumThreads(1)
    payload = (folder/"faces.jsonl").read_bytes()
    rows = [json.loads(line) for line in payload.splitlines()]
    synth = [r for r in rows if r["label_source"]=="synthetic" and target(r)]
    real = [r for r in rows if r["label_source"] in ("hand_traced","editor_correction") and target(r)]
    train,val,test = split(synth)
    forest,names,temp,median = fit(train,val)
    def predict(dataset):
        x = [[r["descriptors"][k] for k in names] for r in dataset]
        return probabilities(forest,x,temp)
    report = dict(dataset_sha256=digest(payload),synthetic=evaluate(test,predict(test)),
        split_drawings=[sorted({r["drawing_id"] for r in g}) for g in (train,val,test)],
        real_drawings=len({r["drawing_id"] for r in real}),real_faces=len(real),
        real=leave_one_out(real,train,val),
        adoption="Inactive experimental preview. Real-drawing advantage has not been demonstrated.")
    path = folder/"face-preview.xml"
    forest.save(str(path))
    blob = path.read_bytes()
    spec = dict(version="1-"+digest(blob)[:12],source="Local synthetic compositions via tools.ai_data",
                licence="Locally generated experimental weights. No redistribution grant.",runtime="OpenCV Apache-2.0",
                sha256=digest(blob),bytes=len(blob),inputs=names,outputs=CLASSES,temperature=temp,
                trained_classes=sorted({target(r) for r in train}),
                median=median,intended_use="Optional local preview only. No coordinate output.",
                training_hash=digest(json.dumps(train,sort_keys=True).encode()))
    (folder/"evaluation.json").write_text(json.dumps(report,indent=2))
    (folder/"registry.yaml").write_text(json.dumps(dict(models={"face-preview":spec}),indent=2))
    print(report["synthetic"]["drawings"],report["synthetic"]["faces"],temp)
    print({k:report["synthetic"][k]["top1"] for k in ("rules","forest")})


if __name__=="__main__":
    import argparse
    cli = argparse.ArgumentParser()
    cli.add_argument("--folder",type=Path,default=Path("build/ai"))
    run(cli.parse_args().folder)
