"""Fit and reuse graph-backed shared seams. A connected patch is committed atomically."""
from collections import defaultdict
import numpy as np
import shapely as sh
from scipy.ndimage import gaussian_filter1d
from scipy.interpolate import CubicSpline

from .parts import curve
from .smooth import sample,scaled,unit,closed,errors,stats,controls


def linework(q):
    return [dict(type="line",points=[a.tolist(),b.tolist()]) for a,b in zip(q,q[1:])]


def fit_run(p,tol):
    """Natural cubics with fixed junctions. Subdivide at the largest missed sample."""
    ref = sh.LineString(p)
    s = np.r_[0,np.cumsum(np.linalg.norm(np.diff(p,axis=0),axis=1))]
    if len(p)<=2 or np.any(np.diff(s)<1e-9):
        return linework(p)
    knots = [0,len(p)-1]
    for _ in range(min(40,len(p)-2)):
        if len(knots)==2:
            proposed = linework(p[knots])
        else:
            f = CubicSpline(s[knots],p[knots],bc_type="natural")
            proposed = []
            for a,b in zip(knots,knots[1:]):
                h = (s[b]-s[a])/3
                pts = [p[a],p[a]+h*f(s[a],1),p[b]-h*f(s[b],1),p[b]]
                proposed.append(dict(type="spline",points=np.array(pts).tolist()))
        xy = np.vstack([sample(proposed),p[-1]])
        line = sh.LineString(xy)
        d = sh.distance(sh.points(p),line)
        reverse = sh.distance(sh.points(xy),ref)
        if max(max(d),max(reverse))<=tol and line.is_simple and line.length>0:
            return proposed
        d[knots] = -1
        if max(d)<1e-8:
            break
        knots.append(int(np.argmax(d)))
        knots.sort()
    reduced = ref.simplify(tol,preserve_topology=True)
    return linework(np.array(reduced.coords))


def constrain(parts,original,pitch,tol,limit,report):
    tol = min(tol,.48*limit/pitch)
    owners = defaultdict(list)
    def edge(a,b):
        return tuple(sorted((tuple(a),tuple(b))))
    for i,q in original.items():
        for a,b in zip(q,np.roll(q,-1,0)):
            owners[edge(a,b)].append(i)
    lookup = {part.id:part for part in parts}
    candidates = {i:np.array(lookup[i].displayed["points"])/pitch for i in original}
    lines = {i:sh.LineString(closed(p)) for i,p in candidates.items()}
    def projection(i,q):
        return sh.get_coordinates(sh.line_interpolate_point(lines[i],sh.line_locate_point(lines[i],sh.points(q))))
    neighbours = defaultdict(set)
    pairs = defaultdict(list)
    for (a,b),ids in owners.items():
        if len(ids)==2:
            i,j = ids
            neighbours[i].add(j)
            neighbours[j].add(i)
            pairs[i,j].append(a)
    runs = {}
    protected = set()
    log = report["shared_seams"] = []
    applied = set()
    report["shared_adjustments"] = []
    remaining = set(neighbours)
    while remaining:
        stack = [min(remaining)]
        group = set()
        while stack:
            i = stack.pop()
            if i not in group:
                group.add(i)
                stack.extend(neighbours[i]-group)
        remaining -= group
        if all(np.linalg.norm(projection(i,q)-projection(j,q),axis=1).max()*pitch<=limit
               for (i,j),q in pairs.items() if i in group):
            continue
        staged = {}
        retry = False
        for i in sorted(group):
            q = original[i]
            ids = [tuple(owners[edge(a,b)]) for a,b in zip(q,np.roll(q,-1,0))]
            cuts = [k for k,tag in enumerate(ids) if tag!=ids[k-1]]
            if not cuts or lookup[i].completed:
                staged[i] = None
                continue
            segs = []
            for start,stop in zip(cuts,cuts[1:]+[cuts[0]+len(q)]):
                run = q[np.arange(start,stop+1)%len(q)]
                tag = ids[start]
                reverse = tuple(run[0])>tuple(run[-1])
                if reverse:
                    run = run[::-1]
                key = (tag,run.tobytes())
                if key in protected or any(lookup[j].completed for j in tag):
                    runs[key] = linework(np.array(sh.LineString(run).simplify(min(.03,tol)).coords))
                if key not in runs:
                    # A projection near a different branch is unsafe. Bound movement
                    # in the graph-normal direction and lock junction endpoints.
                    tangent = unit(np.gradient(run,axis=0))
                    normal = tangent[:,::-1]*[1,-1]
                    shift = np.mean([((projection(j,run)-run)*normal).sum(1) for j in tag],axis=0)
                    shift = gaussian_filter1d(np.clip(shift,-tol*.4,tol*.4),1.5)
                    shift[[0,-1]] = 0
                    fitted = fit_run(run+normal*shift[:,None],tol*.55)
                    runs[key] = fitted

                pieces = runs[key]
                if reverse:
                    pieces = [dict(s,points=s["points"][::-1]) for s in reversed(pieces)]
                segs.extend(pieces)
            xy = sample(segs)
            graph_error = errors(q,xy).max() if len(xy)>=3 else np.inf
            if graph_error>tol or not sh.Polygon(xy).is_valid:
                # A failed loop locks only its incident runs to measured vertices.
                previous = len(protected)
                protected.update(k for k in runs if i in k[0])
                retry |= len(protected)>previous
                report["actions"].append(dict(part=i,reason="Seam fit failed topology or deviation check. Locked incident runs."))
                continue
            loop = curve(xy*pitch)
            movement = errors(candidates[i],xy)*pitch
            loop["fair_segments"] = scaled(segs,pitch)
            for seg in loop["fair_segments"]:
                seg["metrics"] = dict(passed=True,reference="shared graph",loop_max_mm=float(graph_error*pitch))
            staged[i] = (loop,stats(movement))
        if retry:
            remaining.update(group)
            continue
        if len(staged)!=len(group):
            report["actions"].append(dict(reason="Rejected shared patch",ids=sorted(group)))
            continue
        applied.update(group)
        for i,entry in staged.items():
            if entry is None:
                continue
            loop,movement = entry
            part = lookup[i]
            part.outline = part.visible_outline = loop
            report["shared_adjustments"].append(dict(part=i,offset_change_mm=movement,
                controls=controls(loop["fair_segments"])))
            if movement["maximum"]>limit:
                part.review.append("SHARED")

    for (tag,raw),segments in runs.items():
        if len(tag)>1 and set(tag)<=applied:
            log.append(dict(owners=list(tag),segments_px=segments,locked=(tag,raw) in protected))
