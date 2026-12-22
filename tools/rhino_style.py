"""Identical planar, physical arc-length sampling for visible Rhino loops."""
from pathlib import Path
import json

import numpy as np
import rhino3dm as rh
import shapely as sh
from scipy.ndimage import gaussian_filter1d
from scipy.spatial import cKDTree

from engine.smooth import curvature,uniform,stats,closed

OUT = Path("build/fair")
STEP = .03
THRESHOLDS = (.01,.02,.05)


def flips(k,threshold):
    keep = np.flatnonzero(abs(k)>threshold)
    return keep[np.sign(k[keep])!=np.roll(np.sign(k[keep]),1)]


def xy(point):
    return point.X,point.Y


def evaluate(c):
    if isinstance(c,rh.PolylineCurve):
        p = np.array([xy(c.Point(i)) for i in range(c.PointCount-1)])
    else:
        pts = []
        knots = c.SpanVector()
        for a,b in zip(knots,knots[1:]):
            if b<=a:
                continue
            mid = np.array(xy(c.PointAt((a+b)/2)))
            length = sum(np.linalg.norm(mid-xy(c.PointAt(t))) for t in (a,b))
            pts.extend(xy(c.PointAt(t)) for t in np.linspace(a,b,max(6,int(length/.006)),endpoint=False))
        p = np.array(pts)
    q = uniform(p,STEP)
    k = gaussian_filter1d(curvature(q),1.5,mode="wrap")
    joins = [xy(s.PointAtStart) for s in c.Explode()] if isinstance(c,rh.PolyCurve) else (
        p if isinstance(c,rh.PolylineCurve) else [xy(c.PointAtStart)])
    tree = cKDTree(q)
    ids = tree.query(joins)[1]
    jump = abs(k[ids-1]-k[(ids+1)%len(k)])
    row = dict(length=sh.LineString(closed(p)).length,cp=c.ToNurbsCurve().Points.Count,
               jumps=stats(jump),counts=[len(flips(k,t)) for t in THRESHOLDS])
    return row,q,k,ids


def compare(file):
    doc = rh.File3dm.Read(str(file))
    rows,paths,lines = [],{},[]
    for obj in doc.Objects:
        c = obj.Geometry
        if not obj.Attributes.Visible or not isinstance(c,rh.Curve) or not c.IsClosed:
            continue
        row,q,k,joins = evaluate(c)
        key = json.loads(obj.Attributes.GetUserString("Filigree") or "{}").get("id",len(rows)+1)
        paths[key] = (q,k,joins)
        rows.append(dict(row,id=key))
        lines.append(sh.LineString(closed(q)))
    counts = np.array([r["counts"] for r in rows])
    tree = sh.STRtree(lines)
    gaps = [line.distance(lines[j]) for i,line in enumerate(lines)
            for j in tree.query(line,predicate="dwithin",distance=1.) if j>i]
    return dict(curves=len(rows),cp10=10*sum(r["cp"] for r in rows)/sum(r["length"] for r in rows),
                inflections=counts.mean(0).tolist(),median=np.median(counts,axis=0).tolist(),
                join_peak_per_loop=stats([r["jumps"]["maximum"] for r in rows]),
                neighbours=len(gaps),within05=sum(d<=.05 for d in gaps),gaps_mm=stats(gaps),
                gap_bins=np.histogram(gaps,[0,.05,.2,.4,1.001])[0].tolist(),rows=rows),paths


def inputs():
    return {"designer":Path.home()/"Downloads/South Trousseau File Tikka.3dm",
            "graph":OUT/"tikka-graph_UNSCALED.3dm","current":OUT/"tikka-centre_UNSCALED.3dm"}


if __name__=="__main__":
    for name,file in inputs().items():
        report,_ = compare(file)
        (OUT/(name+".json")).write_text(json.dumps(report,indent=2))
        print(name,{k:v for k,v in report.items() if k!="rows"})
