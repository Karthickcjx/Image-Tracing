"""Provisional synthetic-only risk models. Never trained on a production drawing."""
from pathlib import Path
from functools import lru_cache
import json
import math

MODEL = Path(__file__).with_name("parts_risk_v1.json")
FEATURES = ["intercept","original_risk","unknown","completed","junction","compactness",
            "symmetry","convexity","log_aspect","taper","log_size","peak_turn","body"]
EVENTS = ("BOUNDARY","TYPE","TOPOLOGY")


def features(p):
    d = p.descriptors
    return [1.,1-p.confidence,float(p.type=="other"),float(p.completed),float(bool(p.flags)),
            d["circularity"],d["symmetry"],d["convexity"],math.log(d["aspect"]),
            d["taper"],math.log(max(.001,d.get("relative_size",1))),d["peak_turn"],float(d.get("body",0))]


@lru_cache(maxsize=1)
def model():
    data = json.loads(MODEL.read_text(encoding="utf8"))
    if data["features"]!=FEATURES:
        raise ValueError("Incompatible parts confidence model.")
    return data


def risks(x,data):
    return {key:1/(1+math.exp(-sum(a*b for a,b in zip(x,coef,strict=True))))
            for key,coef in data["weights"].items()}


def flags(scores,completed,threshold):
    reasons = ["COMPLETED"] if completed else []
    if scores["wrong"]>=threshold:
        highest = max(scores[k] for k in EVENTS)
        reasons.extend(k for k in EVENTS if scores[k]>=min(.5,highest))
    return reasons


def apply(result):
    data = model()
    for p in result.parts:
        x = features(p)
        p.rule_score = p.confidence
        p.risks = risks(x,data)
        p.review = flags(p.risks,p.completed,data["threshold"])
        p.confidence = 1-p.risks["wrong"]
    result.report["calibration_model"] = dict(version=data["version"],reference="Synthetic only",
                                            threshold=data["threshold"],training_hash=data["training_hash"])

