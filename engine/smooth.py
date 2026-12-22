"""Measured cell borders. All fitting and offset calculations use native pixels."""
import cv2
import numpy as np
import shapely as sh
from scipy.interpolate import CubicSpline
from scipy.ndimage import gaussian_filter1d, median_filter, map_coordinates
from scipy.spatial import cKDTree

from .geometry import fit_contour, sample_segment, _prepare, _tls_anchors, _tangent
from .preprocess import preprocess
from .trace import _refine
from .parts import curve, hierarchy, descriptors, Part
from .designer import trace_parts


def closed(p):
    return np.vstack((p,p[0]))


def unit(v):
    return v/np.maximum(np.linalg.norm(v,axis=-1,keepdims=True),1e-10)


def uniform(p,step=1):
    q = closed(p)
    s = np.r_[0,np.linalg.norm(np.diff(q,axis=0),axis=1).cumsum()]
    t = np.linspace(0,s[-1],max(8,int(np.ceil(s[-1]/step))),endpoint=False)
    return np.column_stack([np.interp(t,s,x) for x in q.T])


def stats(d):
    return dict(mean=float(np.mean(d)),p95=float(np.percentile(d,95)),maximum=float(np.max(d))) if len(d) else None


def errors(a,b):
    def directed(x,y):
        return sh.distance(sh.points(x),sh.LineString(closed(y)))
    return np.r_[directed(a,b),directed(b,a)]


def cells(image,pitch,area,polarity,threshold):
    prep = preprocess(image,pitch,min_area_mm2=area,polarity=polarity,threshold=threshold,max_upscale=1)
    gray = prep.grayscale if prep.report["polarity"]=="dark" else 255-prep.grayscale
    gray = cv2.GaussianBlur(gray,(5,5),.8).astype(np.float32)
    dt = cv2.distanceTransform(prep.base_mask,cv2.DIST_L2,5)
    contours,_ = cv2.findContours(prep.base_mask,cv2.RETR_LIST,cv2.CHAIN_APPROX_NONE)
    borders,scatter,log = [],[],[]
    for i,c in enumerate(contours):
        a = cv2.contourArea(c,oriented=True)
        if a<=0:
            continue
        if len(c)<6 or a*pitch**2<area:
            log.append(dict(cell=i,reason="Below area or six-sample support",area_px=a))
            continue
        q,quality = _refine(gray,c[:,0].astype(float))
        p = uniform(q)
        # Local chord residual on low-turn runs. Exclude endpoints near corners.
        if len(p)>18:
            v = unit(p-np.roll(p,6,0))
            straight = (v*np.roll(v,-6,0)).sum(1)>.995
            residual = ((p-gaussian_filter1d(p,2,axis=0,mode="wrap"))*v[:,::-1]*[1,-1]).sum(1)
            scatter.extend(residual[straight])
        borders.append((i,p,float(quality.mean())))
    noise = float(1.4826*np.median(np.abs(scatter-np.median(scatter)))) if scatter else None
    return borders,dt,prep.transform.pad,noise,len(scatter),log


def widths(p,dt,nominal):
    t = unit(np.roll(p,-3,0)-np.roll(p,3,0))
    n = t[:,::-1]*[1,-1]
    s = np.arange(.25,max(4,nominal*1.8),.25)
    xy = p[:,None,:]+n[:,None,:]*s[None,:,None]
    profile = map_coordinates(dt,xy[:,:,::-1].transpose(2,0,1),order=1)
    peak = profile.argmax(1)
    radius = profile.max(1)
    # DT centres lie between pixels on even strokes. Interpolate both flanks.
    w = 2*radius-1+(profile>=radius[:,None]-.08).sum(1)*.25
    bad = ((w<.5*nominal)|(w>1.55*nominal)|(peak==len(s)-1)|
           (abs(s[peak]-w/2)>max(1.25,.35*nominal))|(profile[:,-1]>1.5))
    good = np.flatnonzero(~bad)
    if len(good):
        indices = np.r_[good-len(p),good,good+len(p)]
        b = np.flatnonzero(bad)
        j = np.searchsorted(indices,b)
        w[b] = w[np.where(b-indices[j-1]<=indices[j]-b,indices[j-1],indices[j])%len(p)]
    else:
        w[:] = nominal
    return gaussian_filter1d(median_filter(w,5,mode="wrap"),max(2,nominal),mode="wrap"),np.flatnonzero(bad).tolist()


def sample(segs):
    return np.vstack([sample_segment(s,.025)[:-1] for s in segs])


def controls(segs):
    return sum({"circle":9,"ellipse":9,"arc":3,"line":2,"spline":4}[s["type"]] for s in segs)


def cubic_runs(p,corners,stride,sigma,budget=None):
    # Periodic or natural C2 interpolation, with no derivative constraint across a real corner.
    result = []
    anchors = corners or [0]
    for a,b in zip(anchors,anchors[1:]+[anchors[0]+len(p)]):
        span = p[np.arange(a,b+1)%len(p)]
        if corners and len(span)>2:
            # Odd reflection avoids pulling the tangent toward the endpoint.
            pad = min(len(span)-1,int(4*sigma))
            extended = np.pad(span,((pad,pad),(0,0)),mode="reflect",reflect_type="odd")
            smooth = gaussian_filter1d(extended,sigma,axis=0)[pad:-pad]
            smooth[[0,-1]] = span[[0,-1]]
        elif not corners:
            smooth = closed(gaussian_filter1d(p,sigma,axis=0,mode="wrap"))
        else:
            smooth = span
        count = max(1 if corners else 4,int(np.ceil((b-a)/stride)))
        k = np.unique(np.round(np.linspace(0,b-a,count+1)).astype(int))
        if budget is not None:
            move = smooth-span
            smooth = span+move*np.minimum(1,budget*.55/np.maximum(np.linalg.norm(move,axis=1),1e-10))[:,None]
            for _ in range(9):
                spline = CubicSpline(k,smooth[k],bc_type="natural" if corners else "periodic")
                err = np.linalg.norm(spline(np.arange(len(span)))-span,axis=1)
                misses = np.flatnonzero(err>budget*.82)
                if not len(misses):
                    break
                bins = np.searchsorted(k,misses)
                k = np.unique(np.r_[k,(k[bins-1]+k[bins])//2])
        if len(k)==2:
            result.append(dict(type="line",points=span[[0,-1]].tolist()))
            continue
        f = CubicSpline(k,smooth[k],bc_type="natural" if corners else "periodic")
        for x,y in zip(k,k[1:]):
            d = (y-x)/3
            result.append(dict(type="spline",points=np.array([smooth[x],smooth[x]+d*f(x,1),
                          smooth[y]-d*f(y,1),smooth[y]]).tolist()))
    return result


def curvature(p):
    v = p-np.roll(p,1,0)
    u = unit(v)
    t = np.roll(u,-1,0)
    return np.arctan2(u[:,0]*t[:,1]-u[:,1]*t[:,0],(u*t).sum(1))/max(sh.LineString(closed(p)).length/len(p),1e-8)


def variation(segs,noise):
    # Estimate curvature noise from the sagitta of a four-pixel half-chord.
    points = np.vstack([sample_segment(s,.0005)[:-1] for s in segs])
    k = gaussian_filter1d(curvature(uniform(points)),1.5,mode="wrap")
    threshold = 2*noise/4**2
    signs = np.sign(k[abs(k)>threshold])
    strong = int(np.count_nonzero(signs!=np.roll(signs,1)))
    raw = np.sign(k[abs(k)>threshold/6])
    weak = max(0,int(np.count_nonzero(raw!=np.roll(raw,1)))-strong)
    energy = float(np.mean(np.diff(np.r_[k,k[0]])**2))
    return strong,weak,energy


def fair(p,tol,noise=None):
    base = fit_contour(p,tol,smoothing=.55,g2=True)
    _,corners = _prepare(p,.5,.35,tol)
    if len(p)>24:
        v = unit(p-np.roll(p,5,0))
        score = 1-(v*np.roll(v,-5,0)).sum(1)
        for k in np.argsort(-score):
            if score[k]<.49:
                break
            if all(min(abs(k-i),len(p)-abs(k-i))>7 for i in corners):
                corners.append(int(k))
        corners.sort()
    anchors = p.copy()
    _tls_anchors(anchors,corners,tol)
    best = None
    def consider(segs):
        # Non-corner joins must share a tangent. Corner-specific spline runs
        # already have C2 interior knots, including their periodic seam.
        if noise is not None and len(segs)>1 and segs is base:
            for a,b in zip(segs[-1:]+segs[:-1],segs):
                if _tangent(a,-1)@_tangent(b,0)<1-1e-8:
                    if not corners or np.min(np.linalg.norm(anchors[corners]-b["points"][0],axis=1))>tol:
                        return
        nonlocal best
        xy = sample(segs)
        if len(xy)<3 or not sh.Polygon(xy).is_valid:
            return
        d = errors(p,xy)
        if d.max()>tol:
            return
        k = curvature(uniform(xy))
        energy = float(np.mean((k-np.roll(k,1))**2))
        score = controls(segs)*(1+min(1,energy*20))+float(d.mean())*.1
        if noise is not None:
            strong,weak,energy = variation(segs,noise)
            score = 3*strong+9*weak+80*energy+.02*controls(segs)+float(d.mean())
        if best is None or score<best[0]:
            best = score,segs,d,energy
    if len(corners)>=3:
        # Suppress edge roll-off at acute tips using the supported central
        # portion of each straight run. Verify the intersections against all samples.
        lines = []
        for a,b in zip(corners,corners[1:]+[corners[0]+len(p)]):
            span = p[np.arange(a+3,b-2)%len(p)]
            if len(span)<5:
                break
            c = span.mean(0)
            normal = np.linalg.svd(span-c,full_matrices=False)[2][-1]
            if abs((span-c)@normal).max()>tol*.7:
                break
            lines.append((normal,c@normal))
        if len(lines)==len(corners):
            try:
                pts = [np.linalg.solve(*map(np.array,zip(lines[i-1],lines[i]))) for i in range(len(lines))]
                for blend in (0,.10,.25):
                    trial = (1-blend)*np.array(pts)+blend*p[corners]
                    consider([dict(type="line",points=[trial[i-1].tolist(),pt.tolist()]) for i,pt in enumerate(trial)])
            except np.linalg.LinAlgError:
                pass
    consider(base)
    if not (best and (len(best[1])==1 or all(s["type"]=="line" for s in best[1]))):
        for stride in (1000,48,28,16,9,5):
            for sigma in ((4.,2.5,1.) if noise is not None else (2.5,1.0)):
                consider(cubic_runs(anchors,corners,stride,sigma))
            if best and (best[0]<4*len(p)/stride if noise is None else best[0]<1.0):
                break
    if noise is not None and (best is None or best[0]>6):
        # Keep sparse spans on clean sweeps and refine only the intervals
        # where uniform knots would needlessly force a dense fit everywhere.
        for sigma in (6.,3.):
            consider(cubic_runs(p,corners,48,sigma,tol))
    if best is None and noise is not None:
        for stride in (4,2,1):
            consider(cubic_runs(p,corners,stride,.55))
            if best:
                break
    if best is None:
        raise ValueError("No valid fair curve within budget")
    return best[1],best[2],controls(base),best[3]


def fair_retained(part,pitch,tol,noise):
    """Fair a retained graph loop only against its measured path, never a failed offset."""
    raw = np.asarray(part.displayed["points"])/pitch
    p = uniform(raw)
    _,corners = _prepare(p,.5,.35,tol)
    best = None
    for sigma in (5.,3.,1.5):
        segs = cubic_runs(p,corners,42,sigma,tol)
        q = sample(segs)
        if not sh.Polygon(q).is_valid:
            continue
        d = errors(raw,q)
        if d.max()>tol:
            continue
        strong,weak,energy = variation(segs,noise)
        score = strong+3*weak+energy*40+.01*controls(segs)
        if best is None or score<best[0]:
            best = score,segs,q,d
    if best is None:
        return None
    _,segs,q,d = best
    loop = curve(q*pitch)
    loop["fair_segments"] = scaled(segs,pitch)
    for seg in loop["fair_segments"]:
        seg["metrics"] = dict(passed=True,reference="retained graph",loop_max_mm=float(d.max()*pitch))
    part.outline = part.visible_outline = loop
    return dict(part=part.id,reference="retained graph",deviation_mm=stats(d*pitch))


def offset(segs,p,w,factor,events):
    # Evaluate the continuous normal field of the fitted border by arc length.
    # Split at hard joins, intersect the two translated tangents at each miter.
    from .geometry import arc_parameters
    tree = cKDTree(p)
    runs = []
    for seg in segs:
        kind = seg["type"]
        length = sh.LineString(sample_segment(seg,.025)).length
        t = np.linspace(0,1,max(3,int(length*2)+1))[:,None]
        u = 1-t
        if kind in ("line","spline"):
            q = np.asarray(seg["points"])
            if kind=="line":
                xy = u*q[0]+t*q[1]
                tangent = np.broadcast_to(q[1]-q[0],xy.shape)
            else:
                xy = np.hstack([u**3,3*u*u*t,3*u*t*t,t**3])@q
                tangent = np.hstack([u*u,2*u*t,t*t])@np.diff(q,axis=0)
        else:
            if kind=="arc":
                center,r,start,sweep = arc_parameters(seg["points"])
                major = np.array([r,0])
            else:
                center = seg["center"]
                major = np.array(seg["major"] if kind=="ellipse" else [seg["radius"],0])
                start,sweep = 0,(-1 if seg["clockwise"] else 1)*2*np.pi
            minor = major[::-1]*[-1,1]*seg.get("ratio",1)
            a = start+t*sweep
            xy = center+np.cos(a)*major+np.sin(a)*minor
            tangent = sweep*(-np.sin(a)*major+np.cos(a)*minor)
        normal = unit(tangent)[:,::-1]*[1,-1]
        d = w[tree.query(xy)[1]]*factor
        runs.append(xy+normal*d[:,None])
    if len(runs)>1:
        for i,right in enumerate(runs):
            left = runs[i-1]
            u,v = unit(left[-1]-left[-2]),unit(right[1]-right[0])
            A = np.column_stack((u,-v))
            if abs(np.linalg.det(A))<1e-5:
                continue
            m,n = np.linalg.solve(A,right[0]-left[-1])
            if max(abs(m),abs(n))>4*w.max():
                events.append(dict(join=i,action="Miter limited to bevel"))
                continue
            joint = left[-1]+m*u
            if m<0 or n>0:
                events.append(dict(join=i,action="Concave intersection trimmed"))
            left[-1] = right[0] = joint
    q = np.vstack(runs)
    poly = sh.Polygon(q)
    if not poly.is_valid:
        healed = poly.buffer(0)
        events.append(dict(action="Self-intersection clip",reason=sh.is_valid_reason(poly)))
        if healed.geom_type=="MultiPolygon":
            sections = sorted(healed.geoms,key=lambda g:-g.area)
            events.append(dict(action="Offset cusp islands",areas_px=[g.area for g in sections[1:]]))
            if sum(g.area for g in sections[1:])>max(1,.005*poly.area):
                raise ValueError("Significant disconnected offset")
            healed = sections[0]
        if healed.interiors:
            events.append(dict(action="Offset cusp holes",areas_px=[sh.Polygon(g).area for g in healed.interiors]))
            if sh.Polygon(healed.exterior).area-healed.area<=max(1,.005*poly.area):
                healed = sh.Polygon(healed.exterior)
        if healed.interiors or healed.is_empty or abs(healed.area-poly.area)>.03*poly.area:
            raise ValueError("Clip would change topology or area")
        q = np.asarray(sh.orient_polygons(healed).exterior.coords)
    return uniform(q)


def scaled(segs,pitch):
    out = []
    for s in segs:
        r = {k:s[k] for k in ("type","clockwise","ratio") if k in s}
        for k in ("center","points","major","radius"):
            if k in s:
                r[k] = (np.asarray(s[k])*pitch).tolist()
        out.append(r)
    return out


def measurements(p,pitch):
    q = uniform(p,1)
    k = curvature(q)
    # Common 1 px sampling and 1.5 px analysis scale on every variant.
    k = gaussian_filter1d(k,1.5,mode="wrap")
    signs = np.sign(k[abs(k)>.003])
    return dict(length_mm=sh.LineString(closed(p)).length*pitch,
                inflections=int(np.sum(signs!=np.roll(signs,1))),
                jump_per_mm=float(abs(k-np.roll(k,1)).max()/pitch),
                turn_deg=float(np.degrees(abs(k).max())))


def shared(paths,width,pitch,limit):
    lines = [sh.LineString(closed(q)) for q in paths.values()]
    keys = list(paths)
    tree = sh.STRtree(lines)
    rows,all_d = [],[]
    for i,line in enumerate(lines):
        q = uniform(np.array(line.coords)[:-1])
        for j in sorted(tree.query(line,predicate="dwithin",distance=width*1.6)):
            if i>=j:
                continue
            d = sh.distance(sh.points(q),lines[j])
            near = d<=width*1.6
            # Require a sustained near-parallel interval, not a corner contact.
            keep = near & (abs(np.roll(d,2)-np.roll(d,-2))<.75)
            if keep.sum()<max(6,2*width):
                continue
            values = d[keep]*pitch
            all_d.extend(values)
            rows.append(dict(pair=[keys[i],keys[j]],samples=len(values),gap_mm=stats(values)))
    return dict(candidates=rows,gap_mm=stats(all_d),samples=len(all_d),
                above_target=int(np.sum(np.asarray(all_d)>limit)))


def trace_border(image,pitch,position="Centreline",factor=2.,angle=30.,min_area=.01,
                 polarity="auto",threshold=None,smoothness="Balanced",verification=.045,
                 baseline=None,cache=None,snap=False):
    if smoothness=="Exact":
        return trace_parts(image,pitch,position,factor,angle,min_area,polarity,threshold)
    from copy import deepcopy
    from .parts import classify
    if position not in ("Centreline","Inner edge","Outer edge") or smoothness not in ("Balanced","Smooth"):
        raise ValueError("Unknown border settings")
    result = deepcopy(baseline) if baseline else trace_parts(image,pitch,"Centreline",factor,angle,min_area,polarity,threshold)
    report = result.report
    width = max(1.,report["stroke_px"])
    borders,dt,pad,noise,count,log = cells(image,pitch,min_area,polarity,threshold)
    tol = max(noise or 0,1.5 if smoothness=="Balanced" else 2.0,(noise or 0)*(3 if smoothness=="Balanced" else 5))
    mult = {"Centreline":.5,"Inner edge":0,"Outer edge":1}[position]
    report.update(mode="Inner border",outline_position=position,smoothness=smoothness,
                  tolerances=dict(noise_px=noise,noise_mm=None if noise is None else noise*pitch,
                    straight_samples=count,smoothing_px=tol,smoothing_mm=tol*pitch,
                    verification_mm=verification,verification_px=verification/pitch),
                  cell_log=log,reference="Raster self-reference only. Physical accuracy unknown.")
    old = [sh.Polygon(np.array(p.displayed["points"])/pitch) for p in result.parts]
    tree = sh.STRtree(old)
    used = set()
    for i,p,quality in borders:
        record = dict(cell=i,events=[],edge_quality=quality)
        log.append(record)
        raw = p-pad+.5
        poly = sh.Polygon(raw)
        if not poly.is_valid:
            record.update(reason="Invalid refined contour. Original graph retained.")
            continue
        hits = [(poly.intersection(old[j]).area/poly.union(old[j]).area,int(j)) for j in tree.query(poly)]
        score,j = max(hits,default=(0,-1))
        if score>.12:
            part = result.parts[j]
            if j in used or part.completed:
                record.update(reason="Grouped or completed graph face retained",part=part.id)
                continue
            used.add(j)
        else:
            part = Part(len(result.parts)+1,curve(raw*pitch),{})
            part.visible_outline = part.outline
            part.name = f"cell_{i}"
            part.review.append("TYPE")
            result.parts.append(part)
            record["events"].append("Additional enclosed cell")
        record.update(part=part.id,match_iou=score)
        try:
            if cache is not None and i in cache:
                segs,d,before,energy,w,bad = cache[i]
            else:
                segs,d,before,energy = fair(raw,tol,noise)
                w,bad = widths(p,dt,width)
                if cache is not None:
                    cache[i] = segs,d,before,energy,w,bad
            record.update(unreliable_indices=bad,min_width_px=float(w.min()),width_px=stats(w),width_fallback="global" if len(bad)==len(p) else "nearest",
                          border_error_px=stats(d),border_error_mm=stats(d*pitch),before=before,energy=energy)
            target = offset(segs,raw,w,mult,record["events"]) if mult else raw
            if mult:
                segs,deviation,_,energy = fair(target,tol,noise)
            else:
                deviation = d
            xy = sample(segs)
            loop = curve(xy*pitch)
            loop["fair_segments"] = scaled(segs,pitch)
            for seg in loop["fair_segments"]:
                seg["metrics"] = dict(passed=bool(deviation.max()<=tol),loop_max_mm=float(deviation.max()*pitch))
            part.outline = part.visible_outline = loop
            if noise is not None:
                strong,weak,_ = variation(segs,noise)
                record.update(significant=strong,unresolved_weak=weak,curvature_threshold_mm=noise/(8*pitch))
            record.update(after=controls(segs),offset_error_px=stats(deviation),offset_error_mm=stats(deviation*pitch),
                          final_energy=energy,border_distance_mm=stats(errors(raw,xy)*pitch))
            if max(deviation.max(),d.max())*pitch>verification:
                part.review.append("BORDER")
        except (ValueError,ArithmeticError,RecursionError,sh.errors.GEOSException) as exc:
            record.update(reason=f"Retained source geometry: {exc}")
            part.review.append("BORDER")
    report["retained_graph_ids"] = [result.parts[j].id for j in range(len(old)) if j not in used]
    if position=="Centreline" and noise is not None:
        report["retained_fits"] = []
        for part in result.parts:
            if not part.completed and not part.displayed.get("fair_segments") and len(part.displayed["points"])>=12:
                fit = fair_retained(part,pitch,tol,noise)
                if fit:
                    report["retained_fits"].append(fit)
    report["snap_requested"] = bool(snap)
    if position=="Centreline" and snap:
        from .shared_border import constrain
        original = {part.id:np.array(poly.exterior.coords[:-1]) for part,poly in zip(result.parts,old)}
        constrain(result.parts,original,pitch,tol,verification,report)
    polys = hierarchy(result.parts)
    for part,poly in zip(result.parts,polys):
        part.descriptors.update(descriptors(poly))
        if part.name.startswith("cell_"):
            part.type,part.confidence = classify(part.descriptors)
            part.layer = part.type
    paths = {part.id:np.array(part.displayed["points"])/pitch for part in result.parts}
    report["neighbours"] = shared(paths,width,pitch,verification)
    report["curve_metrics"] = [dict(part=k,**measurements(q,pitch)) for k,q in paths.items()]
    return result
