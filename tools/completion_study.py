"""Score only inferred intervals versus exact hidden CAD, paired with a chord."""
from pathlib import Path
import json
from collections import defaultdict

import cv2
import numpy as np
import shapely as sh

from engine.parts import segment
from tools.synth_parts import occlusion,PITCH,LIMIT

LEVELS = (10,20,30,40,50,60)


def errors(pred,truth):
    def directed(a,b):
        d = []
        for line in sh.get_parts(a):
            pts = sh.line_interpolate_point(line,np.linspace(0,line.length,1+int(np.ceil(line.length/.0025))))
            d.extend(sh.distance(pts,b))
        return d
    vals = directed(pred,truth)+directed(truth,pred)
    return dict(mean_mm=float(np.mean(vals)),p95_mm=float(np.percentile(vals,95)),max_mm=float(max(vals)))


def angular(v,w):
    return float(np.degrees(np.arccos(np.clip(abs(v@w)/(np.linalg.norm(v)*np.linalg.norm(w)),0,1))))


def metrics(line,hidden,shape,area,tangents):
    result = errors(line,hidden)
    ring = shape.exterior
    result["tangent_deg"] = []
    for end,tangent in zip([line.coords[0],line.coords[-1]],tangents):
        s = ring.project(sh.Point(end))
        v = np.diff([ring.interpolate((s+offset)%ring.length).coords[0] for offset in (-.005,.005)],axis=0)[0]
        result["tangent_deg"].append(angular(tangent,v))
    result["area_abs_pct"] = 100*abs(area/shape.area-1)
    return result


def trial(level,index,out):
    im,shape,front,row = occlusion(level,index)
    stem = f"{level}-{index:02}"
    cv2.imwrite(str(out/(stem+".png")),im)
    (out/(stem+".json")).write_text(json.dumps(dict(back=list(shape.exterior.coords),
        front=list(front.exterior.coords),pitch=PITCH)),encoding="utf8")
    result = segment(im,PITCH)
    target = shape.difference(front)
    matches = []
    for p in result.parts:
        poly = sh.Polygon(p.visible_outline["points"])
        matches.append((poly.intersection(target).area/poly.union(target).area,p))
    iou,p = max(matches,key=lambda x:x[0]) if matches else (0,None)
    row.update(iou=iou,accepted=False,other_bridges=sum(v.completed for v in result.parts))
    if iou<.5 or not p.completed:
        row["reason"] = "unmatched" if iou<.5 else "no supported bridge"
        return row
    q = np.array(p.outline["bridge"]["points"])
    hidden = shape.boundary.intersection(front)
    arc = sh.LineString(p.inferred)
    chord = sh.LineString(q[[0,3]])
    full = sh.Polygon(p.outline["points"])
    ring = sh.LineString(full.exterior.coords)
    from shapely.ops import substring
    straight = sh.Polygon(substring(ring,0,p.completed_ranges[0][0]).coords)
    row.update(accepted=True,other_bridges=row["other_bridges"]-1,detected_type=p.type,
        g1=metrics(arc,hidden,shape,full.area,[q[1]-q[0],q[3]-q[2]]),
        chord=metrics(chord,hidden,shape,straight.area,[q[3]-q[0]]*2),
        chord_valid=bool(straight.is_valid))
    return row


def summary(rows):
    accepted = [r for r in rows if r["accepted"]]
    data = dict(n=len(rows),accepted=len(accepted),rejected_fraction=1-len(accepted)/len(rows),
        unmatched=sum(r["iou"]<.5 for r in rows),other_bridges=sum(r["other_bridges"] for r in rows))
    if accepted:
        for key in ("g1","chord"):
            data[key] = dict(mean_mm=float(np.mean([r[key]["mean_mm"] for r in accepted])),
                mean_p95_mm=float(np.mean([r[key]["p95_mm"] for r in accepted])),
                max_mm=max(r[key]["max_mm"] for r in accepted),
                mean_tangent_deg=float(np.mean([r[key]["tangent_deg"] for r in accepted])),
                mean_area_abs_pct=float(np.mean([r[key]["area_abs_pct"] for r in accepted])))
        data["worse"] = sum(r["g1"]["mean_mm"]>=r["chord"]["mean_mm"] for r in accepted)
    return data


def run():
    out = Path("build/parts/occlusion")
    out.mkdir(parents=True,exist_ok=True)
    rows = [trial(level,i,out) for level in LEVELS for i in range(48)]
    groups = {}
    for key in ("level","shape","corner","shape_level","detected_type"):
        table = defaultdict(list)
        for r in rows:
            name = f'{r["shape"]} {r["level"]}' if key=="shape_level" else str(r.get(key,"unmatched"))
            table[name].append(r)
        groups[key] = {k:summary(v) for k,v in sorted(table.items())}
    policy = {}
    for kind in groups["shape"]:
        cap = 0
        for level in LEVELS:
            s = groups["shape_level"][f"{kind} {level}"]
            if not s["accepted"] or s["g1"]["max_mm"]>LIMIT or s["g1"]["mean_mm"]>=s["chord"]["mean_mm"]:
                break
            cap = level
        policy[kind] = cap
    data = dict(reference="Inferred only vs synthetic hidden CAD",physical=None,
                policy_pct=policy,overall=summary(rows),groups=groups,rows=rows)
    Path("docs/completion_study.json").write_text(json.dumps(data,indent=2,allow_nan=False),encoding="utf8")
    print(data["overall"],policy)
    html = ['<meta charset="utf-8"><title>Inferred outlines</title><style>body{font:15px Segoe UI;color:#16363d;margin:3% auto;max-width:1150px}th,td{padding:6px;text-align:right}tr:nth-child(even){background:#eef4f3}table{width:100%}</style>',
        '<h1>Inferred ranges versus hidden synthetic CAD</h1><p>Only accepted bridges. Equal weight per trial. Each metric shows G1 / chord. P95 is the average of per-trial percentiles. No visible or physical error included.</p>']
    for key,group in groups.items():
        html.append(f'<h2>{key}</h2><table><tr><th>Group</th><th>Accepted</th><th>Mean mm</th><th>P95 mm</th><th>Max mm</th><th>Tangent °</th><th>Area %</th><th>G1 no better</th></tr>')
        for name,s in group.items():
            vals = [name,f'{s["accepted"]}/{s["n"]}']
            for m in ("mean_mm","mean_p95_mm","max_mm","mean_tangent_deg","mean_area_abs_pct"):
                vals.append(" / ".join(f"{s[k][m]:.4f}" for k in ("g1","chord")) if s["accepted"] else "—")
            vals.append(str(s.get("worse","—")))
            html.append("<tr>"+"".join(f"<td>{v}</td>" for v in vals)+"</tr>")
        html.append("</table>")
    (out.parent/"completion.html").write_text("".join(html),encoding="utf8")


if __name__=="__main__":
    run()
