"""Review-only repairs for contacts between ink strokes in Components mode."""
import cv2
import numpy as np
import shapely as sh

from .geometry import _tangent
from .ink_contacts import _line,safe_contacts
from .parts import curve
from .smooth import unit
from .strokes import resolve,reverse,sample_loop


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


def _wall(edges,ids,width):
    # Estimate the long stroke from its shoulders. The centreline through
    # a fused patch bends towards the nearby motif.
    seq = resolve(edges,ids)
    a,b = np.array([seq[0]["points"][0],seq[-1]["points"][-1]])
    d = b-a
    direction = unit(d)
    changes = {}
    for idx in ids:
        s = resolve(edges,[idx])
        x,y = np.array([s[0]["points"][0],s[-1]["points"][-1]])
        def project(pt):
            if np.array_equal(pt,a) or np.array_equal(pt,b):
                return pt
            return a+d*((pt-a)@d)/(d@d)
        x,y = project(x),project(y)
        # Ease into the chord at both shoulders. A single long chord
        # transfers the kink to the next part at either end of the wall.
        reach = min(4*width,np.linalg.norm(y-x)/3)
        head,tail = [],[]
        if idx==ids[0]:
            z = x+reach*direction
            head = [_cubic(x,z,_tangent(s[0],0),direction)]
            x = z
        if idx==ids[-1]:
            z = y-reach*direction
            tail = [_cubic(z,y,direction,_tangent(s[-1],-1))]
            y = z
        fit = head+[dict(type="line",points=[x.tolist(),y.tolist()])]+tail
        changes[abs(idx)] = fit if idx>0 else reverse(fit)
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


def _preserves_joins(before,after,ids,changes):
    # Signed references orient the seam differently on its two owners.
    # Compare each incident turn, including the wraparound join.
    def alignment(edges,i,j):
        a = resolve(edges,[i])[-1]
        b = resolve(edges,[j])[0]
        return _tangent(a,-1)@_tangent(b,0)
    if len(ids)>1:
        for i,j in zip(ids,ids[1:]+ids[:1]):
            if abs(i) in changes or abs(j) in changes:
                if alignment(after,i,j)+1e-9<alignment(before,i,j):
                    return False
    return True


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
    def offer(key,kind,changes,contact,separated=()):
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
        for owner in owners:
            for loop in (parts[owner].visible_outline,parts[owner].outline):
                if not set(map(abs,loop.get("edge_ids",[]))).intersection(changes):
                    continue
                if not _preserves_joins(edges,trial,loop["edge_ids"],changes):
                    return
                q = sample_loop(resolve(trial,loop["edge_ids"]))
                old = sh.Polygon(loop["points"])
                if len(q)<3 or not sh.Polygon(q).is_valid or sh.Polygon(q).exterior.is_ccw!=old.exterior.is_ccw:
                    return
        if not safe_contacts(data,edges,trial,changes,separated):
            return
        proposals.append(dict(part=key,kind=kind,owners=owners,changes=changes,preview=preview,separated=separated,
                              contact_px=list(contact),peak_radius_px=peak,status="pending"))
        parts[key].flags.append("Merged ink")

    for raw,candidate in report.get("tip_clearance",{}).items():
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
        changes = _wall(edges,ids,width)
        seq = edges[i-1]["segments"]
        contact = sh.shortest_line(tip,wall).centroid
        k = min(range(len(seq)),key=lambda n:wall.distance(sh.Point(seq[n]["points"][0])))
        if contact.distance(sh.Point(seq[k]["points"][0]))>width:
            continue
        changes[i] = _round(seq,k,width)
        if not changes[i]:
            continue
        gap = min(_line(changes[i]).distance(_line(changes[j])) for j in nearby)
        if gap>tip.distance(wall):
            offer(key,"Straighten band at tip",changes,np.array(contact.coords[0])/pitch,[i,*nearby])
            if pending(data,key):
                candidate["proposed_px"] = gap/pitch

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
                # Size both handles from the span. Reusing the length of
                # the short hook concentrates the turn at the junction.
                offer(keys[0],"Smooth junction hook",{i:[_cubic(a,b,u,v)]},node["point_px"])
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
            offer(owners[0],"Separate pinched loops",dict(zip(ids,pair)),node["point_px"],ids)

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
    before_edges = list(edges)
    # The original junction diagnostics describe the measured graph.
    report["join_review_scope"] = "Before accepted ink repairs"
    for i,seq in changes.items():
        e = edges[i-1] = before_edges[i-1].copy()
        before = e["segments"]
        line = _line(seq)
        distance = line.hausdorff_distance(sh.LineString(np.asarray(e["estimate_px"])*report["pitch"]))
        for seg in seq:
            seg["metrics"] = dict(passed=True,inferred=True,max_mm=distance)
        e.update(segments=seq,original_segments=before,reviewed_repair=key,
                 deviation_mm=distance,verified=False)
    for owner in repair["owners"]:
        q = parts.get(owner)
        if q is None or not q.visible_outline.get("edge_ids") or not q.displayed.get("edge_ids"):
            raise ValueError("A neighbouring part changed. Trace again to refresh repairs.")
        for loop in (q.visible_outline,q.outline):
            if not _preserves_joins(before_edges,edges,loop.get("edge_ids",[]),changes):
                raise ValueError("Repair would sharpen a neighbouring join. Trace again to refresh repairs.")
        # Acceptance switches the displayed loop, not ownership of the visible
        # graph. Keep both representations editable in either decision order.
        ids = q.visible_outline["edge_ids"]
        seq = resolve(edges,ids)
        if any(s["points"][-1]!=t["points"][0] for s,t in zip(seq,seq[1:]+seq[:1])):
            raise ValueError("Repair would open a shared boundary.")
        points = sample_loop(seq)
        if len(points)<3 or not sh.Polygon(points).is_valid:
            raise ValueError("Repair would cross a shared boundary.")
        q.visible_outline = dict(curve(points),edge_ids=ids)
        if not q.completed:
            q.outline = q.visible_outline
        elif set(map(abs,q.outline.get("edge_ids",[]))).intersection(changes):
            hidden = resolve(edges,q.outline["edge_ids"])
            if any(s["points"][-1]!=t["points"][0] for s,t in zip(hidden,hidden[1:]+hidden[:1])):
                raise ValueError("Repair would open a hidden boundary.")
            xy = sample_loop(hidden)
            if len(xy)<3 or not sh.Polygon(xy).is_valid:
                raise ValueError("Repair conflicts with a hidden edge. Reject it first.")
            q.outline.update(curve(xy))
            ring = sh.Polygon(xy).exterior
            start,end = (ring.project(sh.Point(x)) for x in (q.inferred[0],q.inferred[-1]))
            q.completed_ranges = [[start,end]] if end>start else [[start,ring.length],[0.,end]]
    separated = repair.get("separated",list(changes) if repair["kind"]=="Separate pinched loops" else ())
    if not safe_contacts(data,before_edges,edges,changes,separated):
        raise ValueError("Repair would change another contact or intersect a stroke.")
