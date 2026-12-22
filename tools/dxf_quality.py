"""Offline planar CAD quality measurements. python -m tools.dxf_quality file.dxf ..."""
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import shapely as sh
from scipy.ndimage import gaussian_filter1d,uniform_filter1d
from scipy.spatial import cKDTree

from engine.smooth import curvature,stats
from tools.rhino_style import flips,THRESHOLDS


def load(path):
    counts = Counter()
    curves = []
    if path.suffix.lower()==".dxf":
        import ezdxf
        from ezdxf.path import make_path
        doc = ezdxf.readfile(path)
        scale = ezdxf.units.conversion_factor(doc.units,4) if doc.units else 1.
        for e in doc.modelspace():
            kind = e.dxftype()
            counts[kind] += 1
            if kind=="LWPOLYLINE" and not e.has_arc:
                p = np.array(e.get_points("xy"))
                if e.closed:
                    p = np.vstack([p,p[0]])
            elif kind=="SPLINE":
                cp = np.array(e.control_points)[:,:2] if len(e.control_points) else []
                if (len(cp)>=4 and e.dxf.degree==3 and
                    (len(cp)-1)%3==0 and np.array_equal(np.unique(e.knots,return_counts=True)[1],
                    [4]+[3]*((len(cp)-4)//3)+[4])):
                    # Evaluate identical shared spans in canonical order.
                    pieces = []
                    for i in range(0,len(cp)-1,3):
                        a = cp[i:i+4]
                        if np.allclose(a,np.linspace(a[0],a[-1],4),atol=1e-12,rtol=0):
                            # A degree-elevated LINE shares the exact facet endpoints.
                            pieces.append(a[:1])
                            continue
                        back = tuple(a[0])>tuple(a[-1])
                        if back:
                            a = a[::-1]
                        t = np.linspace(0,1,max(32,int(np.linalg.norm(np.diff(a,axis=0),axis=1).sum()*scale/.002)))
                        u = 1-t
                        basis = np.column_stack([u**3,3*u*u*t,3*u*t*t,t**3])
                        if len(e.weights):
                            w = np.array(e.weights[i:i+4])
                            basis *= w[::-1] if back else w
                            basis /= basis.sum(axis=1)[:,None]
                        v = basis@a
                        pieces.append((v[::-1] if back else v)[:-1])
                    p = np.vstack([*pieces,cp[-1]])
                else:
                    p = np.array([v.xyz[:2] for v in e.flattening(.000005/scale,segments=12)])
            elif kind=="LINE":
                p = np.array([e.dxf.start.xy,e.dxf.end.xy])[:,:2]
            elif kind in ("ARC","CIRCLE","ELLIPSE","LWPOLYLINE","POLYLINE"):
                p = np.array([v.xyz[:2] for v in make_path(e).flattening(.0001,segments=8)])
            else:
                continue
            n = len(e.control_points) if kind=="SPLINE" else len(e) if kind=="LWPOLYLINE" else 2 if kind=="LINE" else 9
            curves.append((p*scale,n))
    else:
        import rhino3dm as rh
        doc = rh.File3dm.Read(str(path))
        scale = {"Millimeters":1.,"Inches":25.4,"Centimeters":10.,"Meters":1000.,"Feet":304.8,"None":1.}[doc.Settings.ModelUnitSystem.name]
        for obj in doc.Objects:
            c = obj.Geometry
            if not obj.Attributes.Visible or not isinstance(c,rh.Curve):
                continue
            counts[type(c).__name__] += 1
            if isinstance(c,rh.PolylineCurve):
                p = [(c.Point(j).X,c.Point(j).Y) for j in range(c.PointCount)]
            else:
                p = []
                knots = c.SpanVector()
                for a,b in zip(knots,knots[1:]):
                    if b<=a:
                        continue
                    length = sum(c.PointAt(t).DistanceTo(c.PointAt((a+b)/2)) for t in (a,b))
                    for t in np.linspace(a,b,max(8,int(length*scale/.005)),endpoint=False):
                        v = c.PointAt(t)
                        p.append((v.X,v.Y))
                p.append((c.PointAtEnd.X,c.PointAtEnd.Y))
            curves.append((np.asarray(p)*scale,c.ToNurbsCurve().Points.Count))
    return counts,curves


def resample(p,n,loop):
    s = np.r_[0,np.cumsum(np.linalg.norm(np.diff(p,axis=0),axis=1))]
    t = np.linspace(0,s[-1],n,endpoint=not loop)
    return np.column_stack([np.interp(t,s,x) for x in p.T])


def analyse(path):
    counts,curves = load(path)
    loops,cloud,rough,lengths,segments,ends,lines,series = [],[],[],[],[],[],[],[]
    for p,n in curves:
        if len(p)<2:
            continue
        step = np.linalg.norm(np.diff(p,axis=0),axis=1)
        length = step.sum()
        if length<1e-8:
            continue
        loop = np.linalg.norm(p[0]-p[-1])<1e-7
        if loop:
            p[-1]=p[0]
            q = resample(p,600,True)
            k = curvature(uniform_filter1d(q,5,axis=0,mode="wrap"))
            loops.append([len(flips(k,t)) for t in THRESHOLDS])
            series.append((q,k))
        else:
            ends.extend([(len(lines),p[0]),(len(lines),p[-1])])
        lines.append(sh.LineString(p))
        lengths.append(length)
        segments.extend(step)
        q = resample(p,max(10,int(np.ceil(length/.01))),loop)
        cloud.append(q)
        rough.extend(np.linalg.norm(q-gaussian_filter1d(q,.1*len(q)/length,axis=0,
                                                        mode="wrap" if loop else "nearest"),axis=1))
    if not lines:
        raise ValueError("No supported nondegenerate planar curves")
    tree = sh.STRtree(lines)
    hits,total,crossings,overlaps = 0,0,[],[]
    for i,line in enumerate(lines):
        near = np.zeros(len(cloud[i]),bool)
        for j in sorted(tree.query(line,predicate="dwithin",distance=.02)):
            if i==j:
                continue
            near |= cKDTree(cloud[j]).query(cloud[i])[0]<=.02
            if j>i and line.intersects(lines[j]):
                intersection = line.intersection(lines[j])
                if line.crosses(lines[j]):
                    crossings.append([i,int(j)])
                if intersection.length>1e-8:
                    overlaps.append([i,int(j),intersection.length])
        hits += int(near.sum())
        total += len(near)
    gaps = []
    for i,pt in ends:
        d = min((lines[j].distance(sh.Point(pt)) for j in tree.query(sh.Point(pt),predicate="dwithin",distance=.1)
                 if j!=i),default=None)
        if d is not None:
            gaps.append(d)
    vertices = sum(n for _,n in curves)
    return dict(bytes=path.stat().st_size,entities=dict(counts),vertices=vertices,
                per10=10*vertices/sum(lengths),median_step_mm=float(np.median(segments)),
                open=len(lines)-len(loops),closed=len(loops),thresholds=THRESHOLDS,
                means=np.mean(loops,axis=0).tolist() if loops else [],
                medians=np.median(loops,axis=0).tolist() if loops else [],inflections=loops,
                roughness_mm=stats(rough),shared_percent=100*hits/total,crossing_pairs=crossings,
                near_endpoint_count=len(gaps),endpoint_gap_mm=stats(gaps),coincident_lengths_mm=overlaps),series


if __name__=="__main__":
    print(json.dumps({Path(f).name:analyse(Path(f))[0] for f in sys.argv[1:]},indent=2))
