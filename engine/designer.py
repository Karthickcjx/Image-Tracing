"""Parts from bounded faces of the subpixel stroke graph. Work in source pixels."""
from collections import Counter
import math

import cv2
import numpy as np
from shapely import LineString, Polygon, STRtree, union_all
from shapely.ops import polygonize, orient

from .centreline import graph
from .geometry import fit_contour, sample_segment
from .linefit import fit_graph
from .parts import Part, PartSet, classify, curve, descriptors, hierarchy, segment
from .preprocess import preprocess


def close_ends(edges, factor=2., angle=30.):
    if not 0 <= factor <= 20 or not 0 <= angle < 90:
        raise ValueError("Invalid endpoint limits.")
    degrees = Counter(e[k] for e in edges for k in ("start","end"))
    ends, lines = [], []
    for edge in edges:
        q = np.asarray(edge["points"])
        lines.append(LineString(np.vstack((q,q[0])) if edge["closed"] else q))
        for node,path in ((edge["start"],q),(edge["end"],q[::-1])):
            if degrees[node]==1:
                span = min(len(path)-1,max(2,round(edge["width"])))
                profile = edge.get("local_width_px",[edge["width"]])
                local = profile[:span+1] if node==edge["start"] else profile[-span-1:]
                ends.append((node,path[0],path[0]-path[span],float(np.median(local))))
    pairs = sorted((math.dist(a[1],b[1]),i,j) for i,a in enumerate(ends)
                   for j,b in enumerate(ends[:i]))
    log,used = [],set()
    tree = STRtree(lines)
    links = []
    for length,i,j in pairs:
        a,b = ends[i],ends[j]
        limit = factor*min(a[3],b[3])
        delta = b[1]-a[1]
        angles = [math.degrees(math.acos(np.clip(v@d/max(1e-12,length*np.linalg.norm(v)),-1,1)))
                  for v,d in ((a[2],delta),(b[2],-delta))]
        chord = LineString([a[1],b[1]])
        if not length or length>=limit:
            reason = "outside width limit"
        elif max(angles)>angle:
            reason = "incompatible tangents"
        elif i in used or j in used:
            reason = "endpoint already used"
        elif any(not chord.touches(lines[k]) for k in tree.query(chord,predicate="intersects")) or any(
                chord.intersects(link) for link in links):
            reason = "crossing or overlap"
        else:
            reason = "closed"
            links.append(chord)
            used.update((i,j))
        log.append(dict(endpoints_px=[a[1].tolist(),b[1].tolist()],length_px=length,
                        limit_px=limit,angles_deg=angles,reason=reason))
    return lines+links,log


def position_loop(poly,position,dt,pad):
    q = np.array(orient(poly,sign=-1).exterior.coords[:-1])
    if position=="Centreline":
        return q
    tangent = np.roll(q,-1,axis=0)-np.roll(q,1,axis=0)
    normal = tangent[:,::-1]*[1,-1]
    normal /= np.maximum(np.linalg.norm(normal,axis=1)[:,None],1e-8)
    x,y = (np.floor(q).astype(int)+pad).T
    widths = dt[y,x].clip(.5)
    offset = q+normal*widths[:,None]*(1 if position=="Inner edge" else -1)
    shell = Polygon(offset).buffer(0)
    if shell.geom_type!="Polygon" or shell.is_empty or shell.interiors:
        raise ValueError("Offset changes topology")
    return np.asarray(shell.exterior.coords[:-1])


def fit_loop(points,pitch):
    q = points*pitch
    try:
        segments = fit_contour(q,.65*pitch)
        samples = np.vstack([sample_segment(s,.08*pitch)[:-1] for s in segments])
        loop = curve(samples)
        loop["segments"] = segments
        return loop
    except (ValueError,ArithmeticError,RecursionError):
        loop = curve(q)
        loop["fallback"] = "Fit rejected; measured vertices preserved"
        return loop


def mirror_shoulder(part,pitch,neighbors):
    """Extend the two long sides to a rounded base using the exposed upper profile."""
    poly = Polygon(np.array(part.visible_outline["points"])/pitch)
    x,y,X,Y = poly.bounds
    w,h = X-x,Y-y
    if h<w or h<35 or poly.area/poly.convex_hull.area>.98:
        return "No clear basal occlusion"
    q = np.array(poly.exterior.segmentize(1).coords[:-1])
    cx = (x+X)/2
    top = q[q[:,1]<y+.05*h]
    if np.ptp(top[:,0])<.35*w:
        return "No flat shoulder"
    sides = []
    for sign in (-1,1):
        band = q[((q[:,0]-cx)*sign>.25*w)&(q[:,1]>y+.26*h)&(q[:,1]<y+.78*h)]
        if len(band)<20:
            return "Short side"
        slope,intercept = np.polyfit(band[:,1],band[:,0],1)
        if np.std(band[:,0]-slope*band[:,1])>2 or abs(slope)>.35:
            return "Unstable side"
        sides.append((slope,intercept))
    if abs(sides[0][0]+sides[1][0])>.08:
        return "Asymmetric sides"
    anchors = [int(np.argmin(np.linalg.norm(q-[m*(y+.80*h)+b,y+.80*h],axis=1))) for m,b in sides]
    i,j = sorted(anchors)
    keep = q[i:j+1]
    if keep[:,1].min()>y+.1*h:
        keep = np.vstack((q[j:],q[:i+1]))
    if keep[0,0]>keep[-1,0]:
        keep = keep[::-1]
    if len(keep)<24:
        return "Insufficient visible shoulder"
    keep = np.vstack((keep[0],keep[10:-10],keep[-1]))
    # Reflect the two exposed shoulders about the common axis. Use their
    # mean inset for the two lower corners, preserving each measured tangent.
    reflected = 2*cx-top[:,0].max()
    radius = min(np.clip((top[:,0].min()+reflected)/2-x,.08*w,.22*w),
                 .72*(Y-max(keep[0,1],keep[-1,1])))
    # Reserve a shallow crown for the base. Both halves meet horizontally
    # on the mirror axis and use the observed lowest extent as their limit.
    sag = min(.24*radius,.04*h)
    bottom = Y-sag
    corners = []
    for a,v,sign in ((keep[-1],keep[-1]-keep[-2],-1),(keep[0],keep[0]-keep[1],1)):
        if v[1]<=0 or abs(v[0]/v[1])>.4:
            return "Unstable tangent"
        v = v/v[1]
        reach = bottom-radius-a[1]
        if reach<=0:
            return "Insufficient side extension"
        end = a+v*reach
        target = end+[sign*radius,radius]
        controls = np.array([end,end+.5523*radius*v,target-[sign*.5523*radius,0],target])
        corners.append(sample_segment(dict(type="spline",points=controls),.05))
    base = []
    for corner in corners:
        a = corner[-1]
        dx = (cx-a[0])/3
        base.append(sample_segment(dict(type="spline",points=[
            a,a+[dx,0],[cx-dx,Y],[cx,Y]]),.05))
    hidden = np.vstack((keep[-1],corners[0],base[0][1:],base[1][-2:0:-1],
                        corners[1][::-1],keep[0]))
    candidate = Polygon(np.vstack((keep,hidden[1:-1])))
    if not candidate.is_valid or candidate.area<=poly.area or candidate.area>1.35*poly.area:
        return "Unsupported envelope"
    added = candidate.difference(poly)
    unsupported = added.difference(union_all(neighbors).buffer(3)).area/max(added.area,1e-9)
    if not neighbors or unsupported>.05:
        return f"Insufficient foreground support ({unsupported:.2%} outside)"
    turns = np.diff(hidden,axis=0)
    unit = turns/np.maximum(np.linalg.norm(turns,axis=1)[:,None],1e-9)
    curvature = np.linalg.norm(np.diff(unit,axis=0),axis=1)/np.maximum(1e-6,
        (np.linalg.norm(turns[:-1],axis=1)+np.linalg.norm(turns[1:],axis=1))/2)
    if curvature.max()>4/radius:
        return "Excess curvature"
    crossings = sum(LineString(hidden).crosses(q.exterior) for q in neighbors)
    part.outline = curve(np.array(candidate.exterior.coords)*pitch)
    part.inferred = (hidden*pitch).tolist()
    part.completed_ranges = [[LineString(keep).length*pitch,candidate.length*pitch]]
    part.completed = True
    part.flags.append("inferred")
    if crossings or unsupported>0:
        part.flags.append(f"Review only: proposal crosses {crossings} visible boundaries")
    part.review.append("COMPLETED")
    part.visible_outline["observed_run"] = (keep*pitch).tolist()
    return dict(method="symmetric shoulder and tangent sides",length_px=LineString(hidden).length,
                confidence="low, manual review",crossings=crossings,automatic=False,
                base_sag_px=float(sag),max_curvature_px=float(curvature.max()),outside_fraction=unsupported)


def inspect_blobs(prep,result,dt,width,pitch):
    """Look for wide foreground away from any emitted boundary."""
    pad = prep.transform.pad
    covered = np.zeros_like(prep.base_mask)
    for p in result.parts:
        q = np.floor(np.asarray(p.visible_outline["points"])/pitch).astype("int32")+pad
        cv2.polylines(covered,[q],True,255,1)
    for edge in result.open_curves:
        q = np.floor(np.asarray(edge["points"])/pitch).astype("int32")+pad
        cv2.polylines(covered,[q],False,255,1)
    distance = cv2.distanceTransform(255-covered,cv2.DIST_L2,5)
    residual = ((dt>0)&(distance>max(1.5,width*.7))).astype("uint8")
    count,labels,stats,_ = cv2.connectedComponentsWithStats(residual,connectivity=8)
    for i in range(1,count):
        x,y,w,h,area = map(int,stats[i])
        region = (labels[y:y+h,x:x+w]==i).astype("uint8")
        peak = float(dt[y:y+h,x:x+w][region>0].max())
        kind = "noise"
        if area>=width**2 and peak>=.65*width:
            kind = "wide stroke"
            if min(w,h)>2*width and area>.42*w*h and peak>1.4*width:
                kind = "solid"
        box = [x-pad,y-pad,w,h]
        row = dict(bounds_px=box,kind=kind,area_px=area,peak_width_px=2*peak)
        result.report["blobs"].append(row)
        if kind=="solid":
            contour = max(cv2.findContours(region,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0],
                          key=cv2.contourArea)
            if len(contour)<3:
                row.update(kind="noise",reason="Degenerate solid contour")
                continue
            poly = Polygon(contour[:,0]+[x-pad+.5,y-pad+.5]).buffer(0)
            if poly.is_empty or poly.geom_type!="Polygon":
                row.update(kind="wide stroke",reason="Ambiguous solid topology")
                continue
            if any(Polygon(p.visible_outline["points"]).covers(
                    Polygon(np.array(poly.exterior.coords)*pitch).centroid) for p in result.parts):
                row.update(kind="wide stroke",reason="Within an existing part")
                continue
            loop = curve(np.array(poly.exterior.coords)*pitch)
            key = len(result.parts)+1
            result.parts.append(Part(key,loop,loop,name=f"solid_{key}",type="band",layer="band",
                                     descriptors=dict(body=True),review=["BOUNDARY"],flags=["solid ink"]))
            row["part_id"] = key


def trace_parts(image,pitch,position="Centreline",factor=2.,angle=30.,min_area=.01,
                polarity="auto",threshold=None):
    if position not in ("Centreline","Inner edge","Outer edge"):
        raise ValueError("Unknown outline position")
    prep = preprocess(image,pitch,min_area_mm2=min_area,polarity=polarity,threshold=threshold,max_upscale=1)
    try:
        network = graph(prep,0)
    except ValueError as exc:
        if str(exc)!="No continuous skeleton edges.":
            raise
        network = dict(edges=[],report=dict(reason=str(exc)))
    edges = network["edges"]
    width = float(np.median([e["width"] for e in edges])) if edges else 2.
    dt = cv2.distanceTransform(prep.base_mask,cv2.DIST_L2,5)
    pad = prep.transform.pad
    for edge in edges:
        x,y = (np.floor(edge["points"]).astype(int)+pad).T
        edge["local_width_px"] = (2*dt[y,x]).tolist()
    lines,log = close_ends(edges,factor,angle)
    report = dict(mode="Designer",outline_position=position,pitch=pitch,stroke_px=width,
                  min_area=min_area,threshold=threshold,polarity=polarity,gaps=log,
                  edges=edges,actions=[],completions={},blobs=[],gap_factor=factor,angle_limit=angle)
    result = PartSet([],[],[],[],report)
    if not edges:
        inspect_blobs(prep,result,dt,width,pitch)
        hierarchy(result.parts)
        return result
    if position=="Centreline":
        try:
            fitted = fit_graph(network,1.,.55)
            proposed = [LineString(e["points"]+e["points"][:int(e["closed"])]) for e in fitted]
            proposed.extend(lines[len(edges):])
            if len(list(polygonize(proposed)))!=len(list(polygonize(lines))):
                raise ValueError("Fitting changed face count")
            lines = proposed
            for edge,fit in zip(edges,fitted):
                edge["fit_px"] = fit["segments"]
                if "fallback" in fit:
                    edge["fallback"] = fit["fallback"]
        except (ValueError,ArithmeticError,RecursionError) as exc:
            report["actions"].append(dict(reason=f"Measured graph retained: {exc}"))
    faces = []
    for i,face in enumerate(polygonize(lines)):
        if face.area*pitch**2<min_area or face.area<2:
            report["actions"].append(dict(raw_face=i,reason="Below face area threshold",area_px=face.area))
        else:
            faces.append(face)
    report["bounded_faces"] = len(faces)
    report["graph_summary"] = {k:v for k,v in network["report"].items() if k!="skeleton_pixels"}
    legacy = segment(image,pitch,min_area=min_area,polarity=polarity,threshold=threshold,calibrated=False)
    report["facet_audit"] = legacy.report.get("open_audit",[])
    owners = {}
    groups = {}
    for stone in legacy.parts:
        if stone.type!="stone":
            continue
        outline = Polygon(np.array(stone.visible_outline["points"])/pitch)
        members = [i for i,f in enumerate(faces) if outline.contains(f.representative_point())
                   and outline.intersection(f).area>.7*f.area and i not in owners]
        if len(members)<2:
            continue
        merged = union_all([faces[i] for i in members])
        if merged.geom_type!="Polygon":
            continue
        groups[members[0]] = (stone.id,merged)
        owners.update(dict.fromkeys(members,stone.id))
        report["actions"].append(dict(faces=members,stone=stone.id,reason="Connected facet network"))
    shared = Counter()
    for i,face in enumerate(faces):
        if i in owners and i not in groups:
            continue
        shell = groups[i][1] if i in groups else face
        coords = list(shell.exterior.coords)
        shared.update(tuple(sorted(pair)) for pair in zip(coords,coords[1:]))
    report["shared_intervals"] = sum(n>1 for n in shared.values())
    mapped = {}
    measured = []
    for i,face in enumerate(faces):
        if i in owners and i not in groups:
            continue
        key,face = groups.get(i,(None,face))
        try:
            pts = position_loop(face,position,dt,pad)
        except ValueError:
            report["actions"].append(dict(face=i,reason="Offset changes topology, retained centreline"))
            pts = position_loop(face,"Centreline",dt,pad)
        coords = list(face.exterior.coords)
        touches = any(shared[tuple(sorted(pair))]>1 for pair in zip(coords,coords[1:]))
        if touches and position=="Centreline":
            loop = curve(pts*pitch)
            loop["shared"] = True
        else:
            loop = fit_loop(pts,pitch)
        p = Part(len(result.parts)+1,loop,loop)
        if key is not None:
            mapped[key] = p.id
        measured.append(face)
        result.parts.append(p)
    for edge in legacy.open_curves:
        if edge["part_id"] in mapped:
            result.open_curves.append(dict(edge,part_id=mapped[edge["part_id"]]))
        else:
            report["actions"].append(dict(reason="Unassigned detail, review in source graph",points=edge["points"]))
    polys = hierarchy(result.parts)
    median = np.median([p.area for p in polys]) if polys else 1.
    references = [Polygon(p.visible_outline["points"]) for p in legacy.parts]
    tree = STRtree(references)
    matched = {}
    for p,poly in zip(result.parts,polys):
        p.descriptors.update(descriptors(poly),relative_size=float(poly.area/median))
        p.type,p.confidence = classify(p.descriptors)
        if p.id in mapped.values():
            p.type = "stone"
            other = [q for k,q in enumerate(measured,1) if k!=p.id
                     and q.intersects(measured[p.id-1].envelope) and q.centroid.y>measured[p.id-1].centroid.y]
            report["completions"][p.id] = mirror_shoulder(p,pitch,other)
        # Transfer contextual evidence only between strongly overlapping visible cells.
        for j in sorted(tree.query(poly)):
            ref = references[j]
            prior = legacy.parts[j]
            if prior.id in matched or min(ref.area,poly.area)<.85*max(ref.area,poly.area):
                continue
            if ref.intersection(poly).area<.85*ref.union(poly).area:
                continue
            matched[prior.id] = p.id
            p.z_order = prior.z_order
            if p.id not in mapped.values() and prior.type!=p.type:
                report["actions"].append(dict(part=p.id,previous=p.type,label=prior.type,
                    reason="Contextual region label with visible IoU above 0.85"))
                p.type,p.confidence = prior.type,prior.confidence
            if position=="Centreline" and "circle_fit_max_mm" in prior.descriptors:
                p.outline = p.visible_outline = prior.visible_outline
                report["actions"].append(dict(part=p.id,reason="Verified circle through junction"))
            break
        p.layer,p.name = p.type,f"{p.type}_{p.id:03}"
        if p.type=="other":
            p.review.append("TYPE")
    result.adjacency = [[matched[a],matched[b]] for a,b in legacy.adjacency if a in matched and b in matched]
    result.overlap = [[matched[a],matched[b]] for a,b in legacy.overlap if a in matched and b in matched]
    report["unmatched_region_ids"] = [p.id for p in legacy.parts if p.id not in matched]
    inspect_blobs(prep,result,dt,width,pitch)
    hierarchy(result.parts)
    return result
