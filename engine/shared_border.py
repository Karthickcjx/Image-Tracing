"""Optional symmetric snapping of compatible whole spans, with no graph fallback."""
from collections import defaultdict
from copy import deepcopy

import numpy as np

from .geometry import _tangent
from .parts import curve
from .smooth import errors,sample,scaled,stats


def _replace(segments,index,points):
    trial = deepcopy(segments)
    trial[index]["points"] = points.tolist()
    for offset,end in ((-1,-1),(1,0)):
        neighbour = trial[(index+offset)%len(trial)]
        if neighbour["type"] not in ("line","spline"):
            raise ValueError("Protected arc")
        q = np.array(neighbour["points"])
        delta = points[0 if offset==-1 else -1]-q[end]
        q[end] += delta
        if neighbour["type"]=="spline":
            h = 1 if end==0 else -2
            q[h] += delta
            opposite = -1 if end==0 else 0
            if _tangent(segments[(index+offset)%len(trial)],end)@_tangent(segments[index],opposite)>1-1e-8:
                length = np.linalg.norm(q[h]-q[end])
                q[h] = q[end]+offset*length*_tangent(trial[index],opposite)
        neighbour["points"] = q.tolist()
    for j,a in enumerate(trial):
        def aligned(seq):
            return _tangent(seq[j-1],-1)@_tangent(seq[j],0)>1-1e-8
        if aligned(segments) and not aligned(trial):
            raise ValueError("Would break tangent continuity")
    return trial


def constrain(parts,original,pitch,tol,limit,report):
    from .smooth import controls
    owners = defaultdict(list)
    for i,q in original.items():
        for a,b in zip(q,np.roll(q,-1,0)):
            owners[tuple(sorted((tuple(a),tuple(b))))].append(i)
    pairs = {tuple(sorted(v)) for v in owners.values() if len(v)==2 and v[0]!=v[1]}
    rows = {r["part"]:r for r in report.get("cell_log",[]) if "offset_error_px" in r}
    lookup = {p.id:p for p in parts}
    edges = {}
    for i in sorted(original):
        loop = lookup[i].displayed
        if lookup[i].completed or (report.get("cell_log") and i not in rows):
            continue
        if loop.get("fair_segments"):
            edges[i] = scaled(loop["fair_segments"],1/pitch)
        elif not report.get("cell_log"):
            pts = np.asarray(loop["points"])/pitch
            edges[i] = [dict(type="line",points=[a.tolist(),b.tolist()]) for a,b in zip(pts,np.roll(pts,-1,0))]
    seams = report["shared_seams"] = []
    changes = report["shared_adjustments"] = []
    skipped = report["unsnapped"] = []
    locked = set()
    for pair in sorted(pairs):
        i,j = pair
        reason = "No compatible whole span"
        choices = []
        if i in edges and j in edges and not locked.intersection(pair):
            for a,left in enumerate(edges[i]):
                if left["type"] not in ("line","spline"):
                    continue
                for b,right in enumerate(edges[j]):
                    if left["type"]!=right["type"]:
                        continue
                    x,y = np.array(left["points"]),np.array(right["points"])[::-1]
                    gap = np.linalg.norm(x-y,axis=1).max()
                    if gap<1e-9:
                        continue
                    w = min(rows[k]["min_width_px"] if k in rows else report.get("stroke_px",8.) for k in pair)
                    if gap<=min(w*.25,2*tol,2*limit/pitch):
                        choices.append((gap,a,b,(x+y)/2))
        for gap,a,b,mid in sorted(choices,key=lambda item:item[:3]):
            staged = []
            try:
                for k,idx,pts in ((i,a,mid),(j,b,mid[::-1])):
                    # Convex hull bound for Bezier displacement, including
                    # endpoint edits and translated adjacent tangent handles.
                    spent = rows[k]["offset_error_px"]["maximum"] if k in rows else 0
                    if gap/2+spent>min(tol,limit/pitch):
                        raise ValueError("Insufficient remaining offset tolerance")
                    segs = _replace(edges[k],idx,pts)
                    motion = max(np.linalg.norm(np.array(x["points"])-y["points"],axis=1).max()
                                 for x,y in zip(segs,edges[k]))
                    if motion+spent>min(tol,limit/pitch):
                        raise ValueError("Tangent adjustment exceeds budget")
                    xy = sample(segs)
                    loop = curve(xy*pitch)
                    d = errors(xy,np.asarray(lookup[k].displayed["points"])/pitch)
                    if d.max()+spent>min(tol,limit/pitch):
                        raise ValueError("Sampled displacement exceeds budget")
                    loop["fair_segments"] = scaled(segs,pitch)
                    for s in loop["fair_segments"]:
                        s["metrics"] = dict(passed=True,loop_max_mm=float((spent+max(d.max(),motion))*pitch))
                    staged.append((k,loop,dict(part=k,offset_change_mm=stats(d*pitch),controls=controls(segs))))
            except ValueError as exc:
                reason = str(exc)
                continue
            for k,loop,record in staged:
                lookup[k].outline = lookup[k].visible_outline = loop
                changes.append(record)
            locked.update(pair)
            seams.append(dict(owners=list(pair),mean_points_px=mid.tolist(),max_motion_mm=float(gap*pitch/2)))
            break
        else:
            skipped.append(dict(pair=list(pair),reason=reason))
            for k in pair:
                if "SHARED" not in lookup[k].review:
                    lookup[k].review.append("SHARED")
