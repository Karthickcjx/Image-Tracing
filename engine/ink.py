"""Review-only repairs for contacts between ink strokes in Components mode."""
import cv2
import numpy as np
import shapely as sh

from .geometry import _tangent,sample_segment
from .parts import curve
from .smooth import unit
from .strokes import resolve,reverse,sample_loop


def _line(seq):
    return sh.LineString(np.vstack([sample_loop(seq),sample_segment(seq[-1],.0002)[-1]]))


def _cubic(a,b,u,v):
    d = np.linalg.norm(b-a)/3
    return dict(type="spline",points=np.array([a,a+d*u,b-d*v,b]).tolist())


def _round(seq,index,reach):
    # Trim both sides of a pinched vertex. Keep the two exposed tangents.
    seq = seq[index:]+seq[:index]
    if any(s["type"] not in ("line","spline") for s in seq):
        return
    def cut(chain,remaining):
        for i,s in enumerate(chain):
            length = _line([s]).length
            if length>remaining+1e-10:
                t = remaining/length
                pts = np.array(s["points"])
                tail = [pts[-1]]
                while len(pts)>1:
                    pts = pts[:-1]*(1-t)+pts[1:]*t
                    tail.append(pts[-1])
                return [dict(type=s["type"],points=np.array(tail[::-1]).tolist())]+chain[i+1:]
            remaining -= length
            if remaining<=1e-10:
                return chain[i+1:]
    kept = cut(seq,reach)
    if not kept:
        return
    kept = cut(reverse(kept),reach)
    if not kept:
        return
    kept = reverse(kept)
    a,b = np.array([kept[-1]["points"][-1],kept[0]["points"][0]])
    return kept+[_cubic(a,b,_tangent(kept[-1],-1),_tangent(kept[0],0))]


def _wall(edges,ids):
    # Estimate the long stroke from its shoulders. The centreline through
    # a fused patch bends towards the nearby motif.
    seq = resolve(edges,ids)
    a,b = np.array([seq[0]["points"][0],seq[-1]["points"][-1]])
    d = b-a
    changes = {}
    for idx in ids:
        s = resolve(edges,[idx])
        x,y = np.array([s[0]["points"][0],s[-1]["points"][-1]])
        def project(pt):
            if np.array_equal(pt,a) or np.array_equal(pt,b):
                return pt
            return a+d*((pt-a)@d)/(d@d)
        changes[abs(idx)] = [dict(type="line",points=[project(z).tolist() for z in
                             ((x,y) if idx>0 else (y,x))])]
    return changes


def _band(edges,ids):
    # Interpolate through the contact nodes, preserving the common seam.
    seq = [resolve(edges,[i]) for i in ids]
    points = np.array([s[0]["points"][0] for s in seq]+[seq[-1][-1]["points"][-1]])
    chords = unit(np.diff(points,axis=0))
    if not np.all(np.linalg.norm(chords,axis=1)) or np.min((chords[1:]*chords[:-1]).sum(1))<.8:
        return
    tangents = [_tangent(seq[0][0],0),*unit(chords[:-1]+chords[1:]),_tangent(seq[-1][-1],-1)]
    changes = {}
    for k,idx in enumerate(ids):
        seg = [_cubic(points[k],points[k+1],tangents[k],tangents[k+1])]
        changes[abs(idx)] = seg if idx>0 else reverse(seg)
    return changes


def proposals(data,prep):
    report = data.report
    edges = report["edges_fitted"]
    pitch = report["pitch"]
    width = report["stroke_px"]*pitch
    refs = {p.id:p.visible_outline["edge_ids"] for p in data.parts}
    paths = {e["id"]:_line(e["segments"]) for e in edges if e["owners"] and not e.get("inferred")}
    protected = {abs(i) for f in data.open_curves for i in f.get("edge_ids",[])}
    proposals = report["ink_repairs"] = []
    parts = {p.id:p for p in data.parts}

    # A fitted kink alone is insufficient. Require evidence of thickened
    # foreground within half a stroke of the suspected contact.
    radius = report["stroke_px"]/2
    dt = cv2.distanceTransform(prep.base_mask,cv2.DIST_L2,5)
    def offer(key,kind,changes,contact):
        x,y = np.floor(contact).astype(int)+prep.report["pad"]
        reach = max(1,round(radius))
        patch = dt[max(0,y-reach):y+reach+1,max(0,x-reach):x+reach+1]
        peak = float(patch.max(initial=0))
        if peak<1.2*radius or not (0<=y<dt.shape[0] and 0<=x<dt.shape[1]) or dt[y,x]==0:
            return
        if not changes or protected.intersection(changes) or any(
                key==t["part"] or set(changes)&set(t["changes"]) for t in proposals):
            return
        owners = sorted({owner for i in changes for owner in edges[i-1]["owners"]})
        if parts[key].completed or any(parts[i].completed and not parts[i].suggestion for i in owners):
            return
        trial = list(edges)
        preview = []
        for i,seq in changes.items():
            if not seq:
                return
            line = _line(seq)
            if not line.is_simple or line.hausdorff_distance(paths[i])>width:
                return
            trial[i-1] = dict(edges[i-1],segments=seq)
            preview.append(sh.get_coordinates(line).tolist())
        if _collides(trial,changes,data.open_curves):
            return
        for owner in owners:
            for loop in (parts[owner].visible_outline,parts[owner].outline):
                if not set(map(abs,loop.get("edge_ids",[]))).intersection(changes):
                    continue
                q = sample_loop(resolve(trial,loop["edge_ids"]))
                old = sh.Polygon(loop["points"])
                if len(q)<3 or not sh.Polygon(q).is_valid or sh.Polygon(q).exterior.is_ccw!=old.exterior.is_ccw:
                    return
        proposals.append(dict(part=key,kind=kind,owners=owners,changes=changes,preview=preview,
                              contact_px=list(contact),peak_radius_px=peak,status="pending"))
        parts[key].flags.append("Merged ink")

    for raw in report.get("tip_clearance",{}):
        key = int(raw)
        i = abs(refs[key][0])
        tip = paths[i]
        nearby = [j for j,line in paths.items() if len(edges[j-1]["owners"])==2 and
                  tip.distance(line)<width*.6]
        if not 1<=len(nearby)<=2:
            continue
        ids = [j for j in refs[edges[nearby[0]-1]["owners"][0]] if abs(j) in nearby]
        if len(ids)!=len(nearby) or len(set(map(abs,ids)))!=len(ids):
            continue
        if len(ids)==2:
            if resolve(edges,[ids[0]])[-1]["points"][-1]!=resolve(edges,[ids[1]])[0]["points"][0]:
                ids.reverse()
            if resolve(edges,[ids[0]])[-1]["points"][-1]!=resolve(edges,[ids[1]])[0]["points"][0]:
                continue
        wall = _line(resolve(edges,ids))
        chord = sh.LineString([wall.coords[0],wall.coords[-1]])
        if wall.is_closed or wall.length<8*width or wall.hausdorff_distance(chord)>.55*width:
            continue
        changes = _wall(edges,ids)
        seq = edges[i-1]["segments"]
        k = min(range(len(seq)),key=lambda n:wall.distance(sh.Point(seq[n]["points"][0])))
        rounded = _round(seq,k,width)
        if rounded and min(_line(rounded).distance(_line(s)) for s in changes.values())>tip.distance(wall):
            changes[i] = rounded
        if min(_line(changes.get(i,seq)).distance(_line(changes[j])) for j in nearby)>tip.distance(wall):
            offer(key,"Straighten band at tip",changes,np.array(sh.shortest_line(tip,wall).centroid.coords[0])/pitch)

    for node in report["nodes"]:
        if len(node["ends"])>=4:
            # A short hook within one stroke of a crowded junction can
            # result from pairing a different branch at the terminal pixel.
            for i,side in node["ends"]:
                edge = edges[i-1]
                seq = edge["segments"]
                owners = edge["owners"]
                if len(seq)!=2 or len(owners)!=2 or paths[i].length<2*width:
                    continue
                short = _line([seq[-side]]).length
                if short>width or _tangent(seq[0],-1)@_tangent(seq[1],0)>.3:
                    continue
                keys = [k for k in owners if not parts[k].completed and "Merged ink" not in parts[k].flags]
                if not keys:
                    continue
                a,b = np.array([seq[0]["points"][0],seq[1]["points"][-1]])
                u,v = _tangent(seq[0],0),_tangent(seq[1],-1)
                fit = _cubic(a,b,u,v)
                fit["points"][1-3*side] = ((b-v*short) if side else (a+u*short)).tolist()
                offer(keys[0],"Smooth junction hook",{i:[fit]},node["point_px"])
        ids = sorted({i for i,_ in node["ends"]})
        if len(ids)!=2 or len(node["ends"])!=4 or any(i not in paths for i in ids) or not all(paths[i].is_ring for i in ids):
            continue
        owners = [edges[i-1]["owners"][0] for i in ids]
        if any(len(refs[k])!=1 for k in owners):
            continue
        if any(4*np.pi*sh.Polygon(paths[i]).area/paths[i].length**2<.78 for i in ids):
            continue
        pair = [_round(edges[i-1]["segments"],0,1.4*width) for i in ids]
        if all(pair) and .1*width<_line(pair[0]).distance(_line(pair[1]))<1.25*width:
            offer(owners[0],"Separate pinched loops",dict(zip(ids,pair)),node["point_px"])

    for key,ids in refs.items():
        if len(ids)!=2 or abs(ids[0])==abs(ids[1]):
            continue
        short,long = sorted(map(abs,ids),key=lambda i:paths[i].length)
        if paths[short].length>2.5*width or paths[long].length<6*paths[short].length:
            continue
        for owner in edges[short-1]["owners"]:
            run = refs[owner]
            if len(run)<4:
                continue
            j = list(map(abs,run)).index(short)
            trio = [run[j-1],run[j],run[(j+1)%len(run)]]
            if min(paths[abs(k)].length for k in trio[::2])<2*width:
                continue
            changes = _band(edges,trio)
            if changes and max(paths[k].hausdorff_distance(_line(s)) for k,s in changes.items())>.1*width:
                offer(key,"Smooth shared band",changes,np.array(paths[short].centroid.coords[0])/pitch)


def _collides(edges,changes,details):
    paths = [_line(e["segments"]) for e in edges]
    paths.extend(sh.LineString(f["points"]) for f in details)
    tree = sh.STRtree(paths)
    for i in changes:
        line = paths[i-1]
        for j in tree.query(line,predicate="intersects"):
            if j==i-1:
                continue
            other = paths[j]
            if line.crosses(other) or line.intersection(other).length>0:
                return True
    return False


def pending(data,key):
    return next((t for t in data.report.get("ink_repairs",[])
                 if t["part"]==key and t["status"]=="pending"),None)


def decide(data,key,apply):
    """Called on a History copy. Reject stale proposals after manual edits."""
    repair = pending(data,key)
    if repair is None:
        raise ValueError("No pending ink repair.")
    parts = {q.id:q for q in data.parts}
    part = parts[key]
    part.flags = [f for f in part.flags if f!="Merged ink"]
    repair["status"] = "applied" if apply else "kept original"
    if not apply:
        return
    report = data.report
    edges = report["edges_fitted"]
    changes = {int(i):seq for i,seq in repair["changes"].items()}
    # The original junction diagnostics describe the measured graph.
    report["join_review_scope"] = "Before accepted ink repairs"
    for i,seq in changes.items():
        e = edges[i-1]
        before = e["segments"]
        line = _line(seq)
        distance = line.hausdorff_distance(sh.LineString(np.asarray(e["estimate_px"])*report["pitch"]))
        for seg in seq:
            seg["metrics"] = dict(passed=True,inferred=True,max_mm=distance)
        e.update(segments=seq,original_segments=before,reviewed_repair=key,
                 deviation_mm=distance,verified=False)
    for owner in repair["owners"]:
        q = parts.get(owner)
        if q is None or not q.displayed.get("edge_ids") or (q.completed and not q.suggestion):
            raise ValueError("A neighbouring part changed. Trace again to refresh repairs.")
        ids = q.displayed["edge_ids"]
        seq = resolve(edges,ids)
        if any(s["points"][-1]!=t["points"][0] for s,t in zip(seq,seq[1:]+seq[:1])):
            raise ValueError("Repair would open a shared boundary.")
        points = sample_loop(seq)
        if len(points)<3 or not sh.Polygon(points).is_valid:
            raise ValueError("Repair would cross a shared boundary.")
        q.visible_outline = dict(curve(points),edge_ids=ids)
        if not q.suggestion:
            q.outline = q.visible_outline
        elif set(map(abs,q.outline.get("edge_ids",[]))).intersection(changes):
            xy = sample_loop(resolve(edges,q.outline["edge_ids"]))
            if not sh.Polygon(xy).is_valid:
                raise ValueError("Repair conflicts with a hidden edge. Reject it first.")
            q.outline.update(curve(xy))
            ring = sh.Polygon(xy).exterior
            start,end = (ring.project(sh.Point(x)) for x in (q.inferred[0],q.inferred[-1]))
            q.completed_ranges = [[start,end]] if end>start else [[start,ring.length],[0.,end]]
    if _collides(edges,changes,data.open_curves):
        raise ValueError("Repair would intersect another stroke.")
