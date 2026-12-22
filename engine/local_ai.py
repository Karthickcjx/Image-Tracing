"""Read-only suggestions. Models receive descriptor arrays, never editable parts."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import cv2
import numpy as np
from .face_data import canonical,digest,features
from .parts import TYPES

CLASSES = (*TYPES,"space")
REGISTRY = Path(__file__).resolve().parents[1]/"models"/"registry.yaml"


def probabilities(forest,x,temperature):
    votes = forest.getVotes(np.asarray(x,np.float32),0)
    scores = np.zeros((len(x),len(CLASSES)))
    scores[:,votes[0].astype(int)] = votes[1:]+.5
    scaled = scores**(1/temperature)
    return scaled/scaled.sum(axis=1,keepdims=True)


def load_preview(path,registry=REGISTRY):
    spec = json.loads(Path(registry).read_bytes())["models"]["face-preview"]
    blob = Path(path).read_bytes()
    if digest(blob)!=spec["sha256"] or len(blob)!=spec["bytes"]:
        raise ValueError("Model hash mismatch. Rules remain active.")
    with TemporaryDirectory() as tmp:
        verified = Path(tmp)/"verified.xml"
        verified.write_bytes(blob)
        forest = cv2.ml.RTrees_load(str(verified))
    if forest.getVarCount()!=len(spec["inputs"]):
        raise ValueError("Incompatible descriptor schema.")
    return forest,spec


def suggest(result,model):
    forest,spec = model
    values = features(result)
    if not values:
        return {}
    names = spec["inputs"]
    x = np.asarray([[row[k] for k in names] for row in values.values()],np.float32)
    prob = probabilities(forest,x,spec["temperature"])
    # Per-face sensitivity to replacing one descriptor by its training median.
    perturbed = np.repeat(x,len(names),axis=0)
    idx = np.tile(np.arange(len(names)),len(x))
    perturbed[np.arange(len(idx)),idx] = np.tile(spec["median"],len(x))
    alternative = probabilities(forest,perturbed,spec["temperature"]).reshape(len(x),len(names),-1)
    out = {}
    parts = {p.id:p for p in result.parts}
    for i,(key,row) in enumerate(zip(values,prob)):
        part = parts[key]
        if part.type!="other" and part.type not in spec.get("trained_classes",CLASSES):
            continue
        if any(f.startswith("user:") for f in part.flags):
            continue
        best = np.argsort(-row,kind="stable")[:2]
        diff = row[best[0]]-alternative[i,:,best[0]]
        top = np.argsort(-np.abs(diff),kind="stable")[:3]
        margin = float(row[best[0]]-row[best[1]])
        out[key] = dict(source="ai",model="OpenCV RTrees",version=spec["version"],
            probability=float(row[best[0]]),part_probability=float(1-row[-1]),
            top2=[dict(label=CLASSES[j],probability=float(row[j])) for j in best],
            probabilities=dict(zip(CLASSES,row.tolist())),margin=margin,needs_type=margin<.15,
            contributions={names[j]:float(diff[j]) for j in top},
            geometry_sha256=digest(canonical(part.visible_outline["points"])))
    return out
