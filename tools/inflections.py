"""Locate every significant reversal in the frozen e1fb584 export."""
from collections import Counter
import json
import numpy as np
import shapely as sh
from scipy.spatial import cKDTree

from tools.rhino_style import OUT,STEP,compare,inputs,flips
from tools.designer_review import source
from engine.smooth import unit


def locate():
    file = inputs()["current"]
    data = json.loads(file.with_suffix(".3dm.report.json").read_text())
    report = data["report"]
    degrees = Counter(e[k] for e in report["edges"] for k in ("start","end"))
    junctions = cKDTree([e["points"][idx] for e in report["edges"]
                         for idx,k in [(0,"start"),(-1,"end")] if degrees[e[k]]>=3])
    blobs = [sh.box(x,y,x+w,y+h) for b in report["blobs"] if b["kind"]=="wide stroke"
             for x,y,w,h in [b["bounds_px"]]]
    gaps = [sh.LineString(g["endpoints_px"]) for g in report["gaps"] if g["reason"]=="closed"]
    ids = {p["id"] for p in data["parts"]}
    local = {a["part"]:a["width_px"]["mean"] for a in report["cell_log"] if "width_px" in a}
    shifts = [dict(a,width_mm=local.get(a["part"],report["stroke_px"])*STEP,
                   global_fallback=a["part"] not in local) for a in report["shared_adjustments"] if a["part"] in ids]
    (OUT/"previous-shifts.json").write_text(json.dumps(shifts,indent=2))
    flagged = [r for r in shifts if r["offset_change_mm"]["maximum"]>.045]
    print("flagged",len(flagged),"over width",sum(r["offset_change_mm"]["maximum"]>r["width_mm"] for r in flagged))
    _,paths = compare(file)
    height = len(source())
    rows = []
    for i,(q,k,joins) in paths.items():
        p = q/STEP*[1,-1]+[0,height]
        v = unit(p-np.roll(p,4,0))
        corners = np.flatnonzero((v*np.roll(v,-4,0)).sum(1)<.7071)
        def near(indices,j,n):
            d = abs(indices-j)
            return bool(np.any(np.minimum(d,len(p)-d)<=n))
        for j in flips(k,.02):
            pt = sh.Point(p[j])
            tags = []
            if any(g.distance(pt)<=5 for g in gaps):
                tags.append("gap closure")
            if junctions.query(p[j])[0]<=8:
                tags.append("junction")
            if any(b.distance(pt)<=2 for b in blobs):
                tags.append("wide stroke")
            if near(corners,j,5):
                tags.append("corner")
            if near(joins,j,2):
                tags.append("fit join")
            if not tags:
                tags.append("smooth run")
            span = k[np.arange(j-5,j+6)%len(k)]
            rows.append(dict(part=i,index=int(j),point=p[j].tolist(),location=tags[0],
                             tags=tags,score=float(np.ptp(span))))
    print(Counter(r["location"] for r in rows))
    print(Counter(t for r in rows for t in r["tags"]))
    (OUT/"locations.json").write_text(json.dumps(sorted(rows,key=lambda r:-r["score"]),indent=2))


if __name__=="__main__":
    locate()
