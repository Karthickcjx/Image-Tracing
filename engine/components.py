"""Opt-in completion of interrupted outlines. Keep measured loops for review."""
import math

import cv2
import numpy as np
import shapely as sh

from .geometry import _tangent,sample_segment
from .parts import curve,hierarchy
from .smooth import scaled,unit
from .strokes import fit_span,resolve,sample_loop,trace_shared


def _open(seq):
    return np.vstack([sample_loop(seq),seq[-1]["points"][-1]])


def _ellipse(run,width):
    # Fit from a long exposed arc only. Test radial support on equal arc steps.
    line = sh.LineString(run)
    if line.length<12*width:
        return
    q = sh.get_coordinates(sh.line_interpolate_point(line,np.linspace(0,line.length,160)))
    (x,y),(minor,major),angle = cv2.fitEllipse(q.astype("f"))
    if not np.isfinite([x,y,minor,major,angle]).all() or minor<6*width or minor<.55*major:
        return
    theta = np.deg2rad(angle+90)
    u = np.array([np.cos(theta),np.sin(theta)])
    local = (q-[x,y])@np.stack([u,u[::-1]*[-1,1]],axis=1)*2/[major,minor]
    angles = np.unwrap(np.arctan2(local[:,1],local[:,0]))
    sweep = angles[-1]-angles[0]
    if not math.pi<abs(sweep)<1.85*math.pi:
        return
    error = abs(np.linalg.norm(local,axis=1)-1)*major/2
    if np.percentile(error,95)>.55*width or error.max()>1.5*width:
        return
    seg = dict(type="ellipse",center=[x,y],major=(u*major/2).tolist(),
               ratio=minor/major,clockwise=bool(sweep<0))
    # Rotate the angular interval to the parameter origin used in CAD.
    s = np.sign(sweep)
    start = (angles[-1]*s)%(2*math.pi)
    t = np.linspace(start,start+2*math.pi-abs(sweep),90)
    xy = np.array([x,y])+np.outer(np.cos(t),u*major/2)+np.outer(np.sin(t)*s,u[::-1]*[-1,1]*minor/2)
    return [seg],xy


def _bridge(seq,width):
    a,b = np.asarray(seq[-1]["points"][-1]),np.asarray(seq[0]["points"][0])
    dist = np.linalg.norm(b-a)
    if dist<1.5*width:
        return
    left,right = _tangent(seq[-1],-1),_tangent(seq[0],0)
    direction = unit(b-a)
    if min(left@direction,right@direction)<.08:
        return
    h = dist*2/(3*(1+math.sqrt(max(0,(1+left@right)/2))))
    seg = dict(type="spline",points=np.array([a,a+h*left,b-h*right,b]).tolist())
    return [seg],sample_segment(seg,min(.0002,width*.01))


def _candidate(part,edges,polys,width,through,pitch):
    ids = part.visible_outline["edge_ids"]
    old = polys[part.id]
    if len(ids)<2 or old.area<8*width**2:
        return
    best = None
    for i in range(len(ids)):
        refs = ids[i:]+ids[:i]
        fronts = set()
        for j,idx in enumerate(refs[:-1],1):
            other = set(edges[abs(idx)-1]["owners"])-{part.id}
            if not other:
                break
            fronts.update(other)
            keep = refs[j:]
            seq = resolve(edges,keep)
            a,b = resolve(edges,[refs[0]])[0],resolve(edges,[idx])[-1]
            # A smoothly continuing boundary is evidence against occlusion.
            if max(_tangent(seq[-1],-1)@_tangent(a,0),_tangent(b,-1)@_tangent(seq[0],0))>.86:
                continue
            # A T-junction continues the front stroke beyond the back part.
            first,last = refs[0],refs[j-1]
            evidence = ((abs(first),int(first<0)) in through and
                        (abs(last),int(last>0)) in through)
            run = _open(seq)
            if sh.LineString(run).length<.48*old.length:
                continue
            # Estimate conics from the measured strokes. A subpixel bias in
            # the smoothed arc can magnify across the unobserved portion.
            measured = np.vstack([np.asarray(edges[abs(k)-1]["estimate_px"])[::1 if k>0 else -1]
                                  for k in keep])*pitch
            for method,fit in (("exposed ellipse",_ellipse(measured,width)),
                               ("tangent bridge",_bridge(seq,width) if evidence else None)):
                if not fit:
                    continue
                segs,hidden = fit
                ellipse = method=="exposed ellipse"
                kept = [] if ellipse else keep
                new = sh.Polygon(sample_loop(([] if ellipse else seq)+segs))
                if not new.is_valid or new.exterior.is_ccw!=old.exterior.is_ccw:
                    continue
                added = new.difference(old)
                if not .025*old.area<added.area<.85*old.area or old.difference(new).area>.025*old.area:
                    continue
                front = sh.union_all([polys[k] for k in sorted(fronts)])
                support = front.buffer(.7*width)
                # Refitting a conic also displaces the observed boundary by
                # fractions of a stroke. Test the genuinely hidden area only.
                extension = new.difference(old.buffer(.5*width)) if ellipse else added
                if (extension.is_empty or extension.difference(support).area>.05*extension.area
                        or not support.covers(sh.LineString(hidden))):
                    continue
                score = (ellipse,added.area/old.area)
                if best is None or score>best[0]:
                    best = score,method,kept,segs,hidden,sorted(fronts),evidence
    return best


def _shoulder(part,pitch,tol):
    # The existing shoulder estimator provides a sampled proposal, which
    # otherwise loses its curve representation when the user accepts it.
    hidden = np.asarray(part.inferred)
    q = np.asarray(part.outline["points"])
    k = np.linalg.norm(q-hidden[0],axis=1).argmin()
    if k<3 or not np.allclose([q[k],q[0]],hidden[[0,-1]],rtol=0,atol=1e-8):
        return
    visible = q[:k+1]
    u,v = unit(hidden[1]-hidden[0]),unit(hidden[-1]-hidden[-2])
    first = fit_span(visible/pitch,tol,0,v,u)
    second = fit_span(hidden/pitch,tol,0,u,v)
    if not first or not second:
        return
    segs = scaled(first+second,pitch)
    if sh.Polygon(sample_loop(segs)).is_valid:
        return None,"mirrored shoulder",[],segs,_open(segs[len(first):]),[],False


def complete_components(result):
    report = result.report
    edges = report["edges_fitted"]
    pitch = report["pitch"]
    width = report["stroke_px"]*pitch
    polys = {p.id:sh.Polygon(p.displayed["points"]) for p in result.parts}
    report["mode"] = "Complete components"
    through = {tuple(end) for n in report["nodes"] for pair in n["pairs"] for end in pair}
    automatic = {}
    for p in result.parts:
        proposal = (_shoulder(p,pitch,report["tolerances"]["smoothing_px"]) if p.suggestion
                    else _candidate(p,edges,polys,width,through,pitch))
        if not proposal:
            continue
        _,method,keep,segs,hidden,fronts,paired = proposal
        line = sh.LineString(hidden)
        crossed = sorted(k for k,q in polys.items() if k!=p.id and line.crosses(q.exterior))
        if not fronts:
            fronts = [k for k in crossed if line.intersection(polys[k]).length>width]
        reasons = []
        if len(fronts)!=1:
            reasons.append("uncertain foreground")
        if set(crossed)-set(fronts):
            reasons.append("crosses other outlines")
        if not paired:
            reasons.append("weak junction evidence")
        if any([p.id,k] not in result.overlap for k in fronts):
            reasons.append("unconfirmed stacking")
        if any(line.intersects(other) for other in automatic.values()):
            reasons.append("competing hidden edges")
        if not reasons:
            automatic[p.id] = line
        for s in segs:
            s["metrics"] = dict(passed=True,inferred=True)
        idx = len(edges)+1
        edges.append(dict(id=idx,owners=[p.id],segments=segs,inferred=True))
        refs = keep+[idx]
        loop = curve(sample_loop(resolve(edges,refs)))
        loop.update(edge_ids=refs,component_fit=method,review_only=bool(reasons),front_ids=fronts)
        p.outline = loop
        p.completed = True
        p.inferred = hidden.tolist()
        ring = sh.Polygon(loop["points"]).exterior
        start,end = (ring.project(sh.Point(x)) for x in hidden[[0,-1]])
        p.completed_ranges = [[start,end]] if end>start else [[start,ring.length],[0.,end]]
        p.flags = list(dict.fromkeys(p.flags+["inferred"]))
        p.review = list(dict.fromkeys(p.review+["COMPLETED"]))
        report["completions"][p.id] = dict(method=method,front_ids=fronts,automatic=not reasons,
            paired_junctions=paired,review_reasons=reasons,crossed_ids=crossed,
            confidence="inferred, review required",length_px=sh.LineString(hidden).length/pitch,
            crossings=len(crossed))
    hierarchy(result.parts)
    return result


def _open_strokes(result):
    """Retain long ink chains that bound no face, including cropped wire ends."""
    from scipy.spatial import cKDTree
    report = result.report
    edges = report["edges_fitted"]
    pitch = report["pitch"]
    width = report["stroke_px"]
    tol = report["tolerances"]["smoothing_px"]
    lines = [sh.Polygon(p.displayed["points"]).exterior for p in result.parts]
    lines += [sh.LineString(f["points"]) for f in result.open_curves]
    if not lines:
        return
    cloud = np.vstack([sh.get_coordinates(line.segmentize(pitch)) for line in lines])/pitch
    tree = cKDTree(cloud)
    for i,e in enumerate(report["edges"]):
        q = np.asarray(e["points"])
        if e["closed"] or len(q)<4 or sh.LineString(q).length<3*width:
            continue
        if np.mean(tree.query(q)[0]>max(width*.65,tol+.5))<.8:
            continue
        seq = fit_span(q,tol,report["tolerances"]["noise_px"] or 0,None,None)
        if not seq:
            continue
        seq = scaled(seq,pitch)
        points = _open(seq)
        if not sh.LineString(points).is_simple or np.array_equal(points[0],points[-1]):
            continue
        deviation = sh.hausdorff_distance(sh.LineString(q*pitch),sh.LineString(points))
        if deviation>pitch*tol:
            continue
        for s in seq:
            s["metrics"] = dict(passed=True,max_mm=deviation)
        idx = len(edges)+1
        edges.append(dict(id=idx,owners=[],segments=seq,source_chain=i,deviation_mm=float(deviation)))
        result.open_curves.append(dict(points=points.tolist(),edge_ids=[idx],part_id=None,closed=False,
            layer="centrelines",sources=[i],joins_mm=[],segments=seq,review=["OPEN"]))


def trace_components(image,pitch,mode="Balanced",adjust=100,min_area=.05,**options):
    from .preprocess import preprocess
    prep = preprocess(image,pitch,min_area_mm2=0,stroke_percentile=50,max_upscale=1,
                      polarity=options.get("polarity","auto"),threshold=options.get("threshold"))
    # Faint, antialiased hairlines can break into hundreds of isolated
    # specks at Otsu's threshold. Relax only automatic global thresholds
    # when the added pixels demonstrably reconnect those fragments.
    before = prep.report
    if before["method"]=="otsu" and before["stroke_px"]<=1.5:
        mask = prep.base_mask
        count,_,stats,_ = cv2.connectedComponentsWithStats(mask)
        if count>4 and np.mean(stats[1:,cv2.CC_STAT_AREA]<=3)>.5:
            threshold = round(.45*before["otsu"]+.55*before["background"])
            candidate = preprocess(image,pitch,min_area_mm2=0,stroke_percentile=50,max_upscale=1,
                                   polarity=before["polarity"],threshold=threshold)
            if (cv2.connectedComponents(candidate.base_mask)[0]<count/2 and
                    candidate.base_mask.sum()<2.5*mask.sum()):
                options.update(polarity=before["polarity"],threshold=threshold)
                prep = candidate
    # Use stroke-scale detail filtering before fitting, independently of the
    # curve displacement budget. A large part threshold can erase entire motifs.
    detail_area = 3*(prep.report["stroke_px"]*pitch)**2
    # Thin strokes cannot support the full multi-pixel displacement budget.
    limit = max(.5,.45*prep.report["stroke_px"])
    result = trace_shared(image,pitch,mode,adjust,min_area=min(min_area,detail_area),stroke_limit=limit,components=True,**options)
    result.report["stroke_limit_px"] = limit
    if before is not prep.report:
        result.report["reconnected_hairlines"] = dict(otsu=before["otsu"],threshold=threshold)
    result.report.update(requested_min_area=min_area,detail_area_cap_mm2=detail_area)
    _open_strokes(result)
    from .ink import proposals
    complete_components(result)
    proposals(result,prep)
    return result
