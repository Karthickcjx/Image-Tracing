"""Generate per-prediction truth, fit transparent probabilities and report untouched splits."""
import hashlib
import json
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from scipy.stats import rankdata
from shapely import Polygon

from engine import confidence as risk
from engine.parts import segment
from tools.synth_parts import compose, score, LIMIT, PITCH
from tools.groundtruth import compare


def dataset():
    rows = []
    for n in range(109):
        image,truth,case = compose(n%36,n==108,variation=n if 36<=n<108 else None)
        result = segment(image,PITCH,calibrated=False)
        refs = {k:t["visible"] for k,t in enumerate(truth)}
        pred = {p.id:Polygon(p.visible_outline["points"]) for p in result.parts}
        match = compare(refs,pred,PITCH)
        errors = {r["part"]:r for r in score(result,truth,case)["parts"] if r["matched"]}
        merged = {r["id"] for r in match["merged"]}
        split = {j for r in match["split"] for j in r["covers"]}
        group = "original" if n<36 else "varied" if n<108 else "prior_holdout"
        # Fixed whole-drawing partition. Test cases never set coefficients or threshold.
        fold = ("test" if n==108 or n%5==0 else "validation" if n%5==1 else "train")
        for p in result.parts:
            item = errors.get(p.id,{})
            err = item.get("visible_max_mm")
            y = dict(BOUNDARY=err is not None and err>LIMIT,TYPE=item.get("correct_type")==False,
                     TOPOLOGY=not item or p.id in merged or p.id in split)
            rows.append(dict(piece=n,part=p.id,source=group,fold=fold,x=risk.features(p),rule=p.confidence,
                visible_mm=err,expected=item.get("expected"),label=p.type,merged=p.id in merged,
                split=p.id in split,matched=bool(item),completed=p.completed,wrong=any(y.values()),**y))
    return rows


def fit(rows):
    train = [r for r in rows if r["fold"]=="train"]
    x = np.array([r["x"] for r in train])
    weights = {}
    for event in (*risk.EVENTS,"wrong"):
        y = np.array([r[event] for r in train],float)
        def objective(b):
            z = x@b
            penalty = b.copy()
            penalty[0] = 0
            return (np.logaddexp(0,z)-y*z).sum()+.25*(penalty@penalty),x.T@(expit(z)-y)+.5*penalty
        sol = minimize(objective,np.zeros(x.shape[1]),jac=True,method="L-BFGS-B")
        if not sol.success:
            raise ValueError(sol.message)
        weights[event] = sol.x.round(10).tolist()
    data = dict(version="synthetic-1",features=risk.FEATURES,weights=weights,
        training_hash=hashlib.sha256(json.dumps(train,sort_keys=True).encode()).hexdigest())
    val = [r for r in rows if r["fold"]=="validation"]
    probs = [risk.risks(r["x"],data)["wrong"] for r in val]
    data["threshold"] = min(t for t in [*probs,1.] if
        sum(r["completed"] or p>=t for r,p in zip(val,probs))<=.30*len(val))
    return data


def evaluate(rows,old=False):
    y = np.array([r["wrong"] for r in rows],bool)
    score = np.array([1-r["rule"] if old else r["risk"]["wrong"] for r in rows])
    flagged = np.array([r["rule"]<.55 if old else bool(r["review"]) for r in rows])
    n,m = int(y.sum()),int((~y).sum())
    bins = []
    for k in range(10):
        mask = np.minimum((10*(1-score)).astype(int),9)==k
        if mask.any():
            bins.append(dict(bin=k,count=int(mask.sum()),confidence=float((1-score[mask]).mean()),
                             failure=float(y[mask].mean())))
    return dict(count=len(rows),wrong=n,flagged=int(flagged.sum()),caught=int(y[flagged].sum()),
        auroc=float((rankdata(score)[y].sum()-n*(n+1)/2)/(n*m)) if n*m else None,
        recall=float(flagged[y].mean()) if n else None,precision=float(y[flagged].mean()) if flagged.any() else None,
        fraction=float(flagged.mean()),bins=bins)


def run():
    rows = dataset()
    data = fit(rows)
    risk.MODEL.write_text(json.dumps(data,indent=2,allow_nan=False),encoding="utf8")
    risk.model.cache_clear()
    for r in rows:
        r["risk"] = risk.risks(r["x"],data)
        r["review"] = risk.flags(r["risk"],r["completed"],data["threshold"])
    groups = {"train":lambda r:r["fold"]=="train","validation":lambda r:r["fold"]=="validation",
              "test":lambda r:r["fold"]=="test","original":lambda r:r["source"]=="original",
              "varied":lambda r:r["source"]=="varied","prior_holdout":lambda r:r["source"]=="prior_holdout"}
    summary = {}
    for name,accept in groups.items():
        subset = list(filter(accept,rows))
        summary[name] = {k:evaluate(subset,k=="before") for k in ("before","after")}
    im = cv2.imread(str(next((Path.home()/"Downloads").glob("*66f0c33319cfb4b8.png"))),0)
    parts = segment(im,.03).parts
    old = [p for p in parts if p.rule_score<.55]
    tikka = dict(count=len(parts),before=len(old),after=sum(bool(p.review) for p in parts),
        reasons_before=Counter(tag for p in old for tag in
          (["base "+p.type]+list(set_types(p.flags)))),reasons_after=Counter(f for p in parts for f in p.review),
        recall=None,reference="Unlabelled drawing. Real accuracy pending.")
    print(tikka)
    report = dict(reference="Synthetic CAD only",model=data,tikka=tikka,summary=summary,rows=rows)
    Path("docs/parts_confidence.json").write_text(json.dumps(report,allow_nan=False),encoding="utf8")
    html = ['<meta charset="utf-8"><title>Parts confidence</title><style>body{font:16px Segoe UI;margin:3% auto;max-width:1050px;color:#173640}svg{max-width:100%}td,th{padding:7px;text-align:right}tr:nth-child(even){background:#edf4f5}</style>',
        '<h1>Parts confidence · synthetic truth</h1><p>Whole drawings held out. No exact-image hand trace. Physical error unknown.</p>',
        f'<p>Tikka review queue {len(old)} → {tikka["after"]} of {len(parts)}. Recall unknown.</p>',
        '<table><tr><th>Set</th><th>Score</th><th>Flagged</th><th>Caught / wrong</th><th>Precision</th><th>Recall</th><th>AUROC</th></tr>']
    for name,group in summary.items():
        for key,d in group.items():
            print(name,key,{k:v for k,v in d.items() if k!="bins"})
            vals = [name,key,f'{d["flagged"]}/{d["count"]}',f'{d["caught"]}/{d["wrong"]}']
            vals.extend("—" if d[k] is None else f'{d[k]:.3f}' for k in ("precision","recall","auroc"))
            html.append('<tr>'+''.join(f'<td>{v}</td>' for v in vals)+'</tr>')
    html.append('</table><h2>Observed failure versus confidence</h2><p>Orange original · teal calibrated · diagonal ideal. Hover for bin size.</p>')
    for name in ("train","validation","test"):
        html.append(f'<svg width="335" height="320"><text x="50" y="18">{name}</text><path d="M50 30V280H300 M50 30L300 280" fill="none" stroke="#90a8a9"/><text x="8" y="40">100%</text><text x="38" y="302">0</text><text x="257" y="302">100%</text>')
        for key,color in (("before","#c46521"),("after","#007065")):
            for b in summary[name][key]["bins"]:
                html.append(f'<circle cx="{50+250*b["confidence"]}" cy="{280-250*b["failure"]}" r="5" fill="{color}"><title>n={b["count"]}, failure {b["failure"]:.2%}</title></circle>')
        html.append('</svg>')
    Path("build/parts").mkdir(parents=True,exist_ok=True)
    Path("build/parts/confidence.html").write_text("".join(html),encoding="utf8")


def set_types(flags):
    return sorted({s.split(" behind")[0] for s in flags if not s.startswith("DO NOT TRUST")})


if __name__=="__main__":
    run()
