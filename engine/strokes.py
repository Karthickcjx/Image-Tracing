"""One canonical fit per centreline chain. Signed IDs are one-based."""
from collections import defaultdict
import math
import numpy as np
import shapely as sh
from scipy.interpolate import CubicSpline
from scipy.ndimage import gaussian_filter1d
from scipy.spatial import cKDTree

from .designer import trace_parts
from .geometry import sample_segment,arc_parameters,_directed,_tangent
from .parts import curve,hierarchy
from .smooth import cells,stats,unit,uniform,scaled

ANGLE = 30


def network(parts,pitch,details=()):
    links = defaultdict(set)
    owners = defaultdict(set)
    loops = {}
    for part in parts:
        q = list(map(tuple,np.asarray(part.displayed["points"])/pitch))
        loops[part.id] = q
        for x,y in zip(q,q[1:]+q[:1]):
            links[x].add(y)
            links[y].add(x)
            owners[tuple(sorted((x,y)))].add(part.id)
    nodes = {x for x,v in links.items() if len(v)!=2 or
             len({tuple(sorted(owners[tuple(sorted((x,y)))])) for y in v})>1}
    # Facet endpoints on a boundary are fixed junctions too. Only split at
    # existing graph vertices, never attract a nearby unrelated detail.
    tips = [pt for f in details for pt in (f["points"][0],f["points"][-1])]
    if tips and links:
        vertices = list(links)
        distances,indices = cKDTree(vertices).query(np.asarray(tips)/pitch)
        nodes.update(vertices[i] for i in indices[distances<1e-7])
    chains,keys,refs = [],{},{}
    for i,q in loops.items():
        cuts = [j for j,x in enumerate(q) if x in nodes]
        if not cuts:
            cuts = [q.index(min(q))]
        refs[i] = []
        for a,b in zip(cuts,cuts[1:]+[cuts[0]+len(q)]):
            path = tuple((q+q)[a:b+1])
            key = min(path,path[::-1])
            if key not in keys:
                keys[key] = len(chains)+1
                chains.append(dict(id=len(chains)+1,owners=[],junction=key[0] in nodes,raw_px=np.array(key)))
            idx = keys[key]
            refs[i].append(idx if path==key else -idx)
            chains[idx-1]["owners"].append(i)
    return chains,refs


def refine(chains,borders,dt,pad,width):
    from scipy.ndimage import map_coordinates
    pts = [q-pad+.5 for _,q,_ in borders]
    tree = cKDTree(np.vstack(pts)) if pts else None
    labels = np.repeat(np.arange(len(pts)),list(map(len,pts)))
    for edge in chains:
        q = edge["raw_px"]
        path = sh.LineString(q)
        q = sh.get_coordinates(sh.line_interpolate_point(path,np.linspace(0,path.length,max(2,int(path.length)+1))))
        q[[0,-1]] = edge["raw_px"][[0,-1]]
        edge["skeleton_px"] = q.tolist()
        w = 2*map_coordinates(dt,(q+pad-.5).T[::-1],order=1)
        w = np.where(w>0,w,width)
        edge["width_px"] = w.tolist()
        p = q.copy()
        if tree and len(q)>2:
            # Search both sides along the normal, requiring different white cells.
            t = unit(np.gradient(gaussian_filter1d(q,2,axis=0),axis=0))
            n = t[:,::-1]*[1,-1]
            dist = np.clip(w,width*.55,width*1.5)[:,None]/2
            a,b = [tree.query(q+sign*dist*n)[1] for sign in (-1,1)]
            l,r = tree.data[a]-q,tree.data[b]-q
            valid = ((labels[a]!=labels[b]) & ((l*n).sum(1)<-.3*dist[:,0]) &
                     ((r*n).sum(1)>.3*dist[:,0]) &
                     (np.linalg.norm(l,axis=1)<1.65*dist[:,0]) &
                     (np.linalg.norm(r,axis=1)<1.65*dist[:,0]))
            valid[[0,-1]] = False
            taper = np.clip(np.minimum(np.arange(len(q)),np.arange(len(q))[::-1])/width,0,1)
            p[valid] += n[valid]*(((l+r)*n).sum(1)*taper/2)[valid,None]
        diff = np.linalg.norm(p-q,axis=1)
        edge.update(estimate_px=p,midpoints=int((diff>1e-9).sum()),shift_px=stats(diff))


def straighten(chains,width,tol):
    # Recover sharp intersections from long straight interiors. All incident
    # chains use the same junction, including those without a straight fit.
    lines = defaultdict(list)
    for e in chains:
        q = e["estimate_px"]
        path = sh.LineString(q)
        if path.length<4*width or path.is_closed:
            continue
        vertices = np.asarray(path.simplify(width*.95).coords)
        cuts = cKDTree(q).query(vertices)[1]
        rows = []
        for a,b in zip(cuts,cuts[1:]):
            p = q[a:b+1]
            p = p[np.minimum(np.linalg.norm(p-p[0],axis=1),np.linalg.norm(p-p[-1],axis=1))>width]
            if len(p)<10:
                break
            center = p.mean(0)
            n = np.linalg.eigh(np.cov(p.T))[1][:,0]
            if np.std(p@n)>.15:
                break
            rows.append((n,n@center))
        else:
            if rows:
                e["supports"] = rows
                for idx in (0,-1):
                    lines[tuple(q[idx])].append(rows[idx])
    def intersection(rows,origin,radius=tol):
        normals,levels = zip(*rows)
        if np.linalg.matrix_rank(normals,tol=.25)==2:
            x = np.linalg.lstsq(normals,levels,rcond=None)[0]
            if np.linalg.norm(x-origin)<=radius:
                return x
        return origin
    for e in chains:
        p = e["estimate_px"]
        for i in (0,-1):
            if tuple(p[i]) in lines:
                p[i] = intersection(lines[tuple(p[i])],p[i])
        rows = e.pop("supports",[])
        if rows:
            vertices = np.asarray(sh.LineString(p).simplify(width*.95).coords)
            if len(vertices)==len(rows)+1:
                path = np.array([p[0],*[intersection(rows[j:j+2],x,width)
                                 for j,x in enumerate(vertices[1:-1])],p[-1]])
                if sh.hausdorff_distance(sh.LineString(p),sh.LineString(path))<=tol:
                    e["straight_px"] = path.tolist()


def pair(chains):
    incident = defaultdict(list)
    for e in chains:
        p = np.asarray(e.get('straight_px',e['estimate_px']))
        if not e["junction"]:
            continue
        for side,q in enumerate((p,p[::-1])):
            s = np.linalg.norm(q-q[0],axis=1)
            j = np.flatnonzero(s>=6)
            tangent = unit(q[j[0] if len(j) else s.argmax()]-q[0])
            incident[tuple(q[0])].append((e["id"],side,tangent))
    constraints,nodes = {},[]
    for point,ends in incident.items():
        pairs = []
        used = set()
        for dot,i,j in sorted((float(a[2]@b[2]),i,j) for i,a in enumerate(ends) for j,b in enumerate(ends[:i])):
            if dot>-math.cos(math.radians(ANGLE)) or i in used or j in used:
                continue
            a,b = ends[i],ends[j]
            direction = unit(a[2]-b[2])
            if "straight_px" in chains[a[0]-1]:
                direction = a[2]
            elif "straight_px" in chains[b[0]-1]:
                direction = -b[2]
            constraints[a[:2]] = direction
            constraints[b[:2]] = -direction
            pairs.append([list(a[:2]),list(b[:2])])
            used.update((i,j))
        nodes.append(dict(point_px=list(point),ends=[list(e[:2]) for e in ends],pairs=pairs))
    return constraints,nodes


def dense(segs,eps=.012):
    return np.vstack([*[sample_segment(s,eps)[:-1] for s in segs],segs[-1]["points"][-1]])


def energy(v,a,noise,count):
    k = (v[:,0]*a[:,1]-v[:,1]*a[:,0])/np.maximum(1e-10,np.linalg.norm(v,axis=1)**3)
    def changes(level):
        return np.count_nonzero(np.diff(np.sign(k[abs(k)>level])))
    # Sagitta k*h^2/2 on a 4 px half-window must exceed measured positional noise.
    strong = changes(noise/8)
    weak = changes(1e-10)-strong
    return 8*weak+2*strong+.2*count+10*np.mean(np.diff(k)**2)


def fit_span(q,tol,noise,start,end):
    # Interpolate a low-pass target with fixed endpoint derivatives. Insert
    # knots only on intervals where displacement exceeds the available budget.
    s = np.r_[0,np.linalg.norm(np.diff(q,axis=0),axis=1).cumsum()]
    ref = sh.LineString(q)
    chord = unit(q[-1]-q[0])
    if (all(v is None or v@chord>1-1e-10 for v in [start,end]) and
            np.max(sh.distance(sh.points(q),sh.LineString(q[[0,-1]])))<=tol and np.any(chord)):
        return [dict(type="line",points=q[[0,-1]].tolist())]
    if start is None and end is None and len(q)>5:
        arc = dict(type="arc",points=q[[0,len(q)//2,-1]].tolist())
        try:
            _,_,_,sweep = arc_parameters(arc["points"])
            if abs(sweep)<math.pi*.8 and sh.hausdorff_distance(ref,sh.LineString(dense([arc])))<tol*.6:
                return [arc]
        except ValueError:
            pass
    bc = tuple((1,v) if v is not None else (2,np.zeros(2)) for v in (start,end))
    best = None
    # First try a single cubic with least-squares handles.
    t = (s/s[-1])[:,None]
    u = 1-t
    A = np.hstack((3*u*u*t,3*u*t*t))
    residual = q-u**3*q[0]-t**3*q[-1]
    axes = []
    for i,direction in enumerate((start,end)):
        if direction is None:
            axes.extend(A[:,i,None]*v for v in np.eye(2))
        else:
            residual -= A[:,i,None]*q[0 if i==0 else -1]
            axes.append(A[:,i,None]*direction)
    if len(q)>=4:
        coeff = iter(np.linalg.lstsq(np.array(axes).reshape(len(axes),-1).T,residual.ravel(),rcond=None)[0])
        handles = [np.array([next(coeff),next(coeff)]) if v is None else
                   q[0 if i==0 else -1]+next(coeff)*v for i,v in enumerate((start,end))]
        # Relax toward the minimum bending-energy cubic; keep clamped directions.
        span = np.linalg.norm(q[-1]-q[0])/3
        target = np.array([q[0]+span*(chord if start is None else start),
                           q[-1]-span*(chord if end is None else end)])
        for weight in (0,.5,1):
            h = np.array(handles)*(1-weight)+target*weight
            if (start is not None and (h[0]-q[0])@start<=0) or (end is not None and (q[-1]-h[1])@end<=0):
                continue
            cp = np.array([q[0],*h,q[-1]])
            candidate = [dict(type="spline",points=cp.tolist())]
            line = sh.LineString(dense(candidate))
            if not line.is_simple or sh.hausdorff_distance(ref,line)>=tol:
                continue
            v = 3*np.hstack([u*u,2*t*u,t*t])@np.diff(cp,axis=0)
            a = 6*np.hstack([u,t])@np.diff(cp,n=2,axis=0)
            score = energy(v,a,noise,1)
            if best is None or score<best[0]:
                best = score,candidate
        if best and best[0]<2:
            return best[1]
    # A short clamped span can need tiny handles to stay in its corridor.
    if start is not None or end is not None:
        for ratio in (.33,.15,.04):
            d = ratio*np.linalg.norm(q[-1]-q[0])
            cp = np.array([q[0],q[0]+d*(chord if start is None else start),
                           q[-1]-d*(chord if end is None else end),q[-1]])
            candidate = [dict(type="spline",points=cp.tolist())]
            line = sh.LineString(dense(candidate))
            if line.is_simple and sh.hausdorff_distance(ref,line)<tol and best is None:
                return candidate
    for sigma in (16.,9.,5.,2.):
        pad = min(16,len(q)-1)
        ext = np.pad(q,((pad,pad),(0,0)),mode="reflect",reflect_type="odd")
        delta = gaussian_filter1d(ext,sigma,axis=0)[pad:-pad]-q
        goal = q+delta*np.minimum(1,.88*tol/np.maximum(1e-12,np.linalg.norm(delta,axis=1)))[:,None]
        goal[[0,-1]] = q[[0,-1]]
        knots = [0,len(q)-1]
        for _ in range(16):
            f = CubicSpline(s[knots],goal[knots],bc_type=bc)
            err = sh.distance(sh.points(q),sh.LineString(f(s)))
            misses = np.flatnonzero(err>.93*tol)
            if not len(misses):
                break
            bins = np.unique(np.searchsorted(knots,misses))
            knots = sorted(set(knots+[(knots[j-1]+knots[j])//2 for j in bins]))
        segs = []
        for a,b in zip(knots,knots[1:]):
            h = (s[b]-s[a])/3
            pts = np.array([goal[a],goal[a]+h*f(s[a],1),goal[b]-h*f(s[b],1),goal[b]])
            segs.append(dict(type="spline",points=pts.tolist()))
        xy = dense(segs)
        line = sh.LineString(xy)
        if not line.is_simple or sh.hausdorff_distance(ref,line)>tol:
            continue
        t = np.linspace(0,s[-1],max(8,int(s[-1])))
        v,a = f(t,1),f(t,2)
        score = energy(v,a,noise,len(segs))
        if best is None or score<best[0]:
            best = score,segs
    if best:
        return best[1]
    return None


def fit_edge(e,limits,tol,noise):
    from .smooth import fair
    raw = e["estimate_px"]
    a,b = (limits.get((e["id"],side)) for side in (0,1))
    if "straight_px" in e:
        p = np.asarray(e["straight_px"])
        spans = []
        for i,(x,y) in enumerate(zip(p,p[1:])):
            v = unit(y-x)
            u = a if i==0 and a is not None else v
            w = -b if i==len(p)-2 and b is not None else v
            if min(v@u,v@w)>1-1e-12:
                spans.append(dict(type="line",points=[x.tolist(),y.tolist()]))
            else:
                d = np.linalg.norm(y-x)/3
                spans.append(dict(type="spline",points=np.array([x,x+d*u,y-d*w,y]).tolist()))
        if sh.hausdorff_distance(sh.LineString(raw),sh.LineString(dense(spans)))<tol:
            return spans
    if not e["junction"] and np.array_equal(raw[0],raw[-1]):
        try:
            segs,_,_,_ = fair(uniform(raw[:-1]),tol*.8,noise)
            if len(segs)==1 and segs[0]["type"] in ("circle","ellipse"):
                return segs
        except (ValueError,ArithmeticError):
            pass
        if len(raw)>10:
            left,right = unit(raw[4]-raw[0]),unit(raw[-5]-raw[0])
            if left@right<-math.cos(math.radians(ANGLE)):
                a = unit(left-right)
                b = -a
    line = sh.LineString(raw)
    q = sh.get_coordinates(sh.line_interpolate_point(line,np.linspace(0,line.length,max(2,int(line.length)+1))))
    q[0],q[-1] = raw[0],raw[-1]
    corners = []
    if len(q)>10:
        v = unit(q[4:]-q[:-4])
        turns = 1-(v[4:]*v[:-4]).sum(1)
        for j in np.argsort(-turns):
            if turns[j]<.43:
                break
            if all(abs(j+4-k)>5 for k in corners):
                corners.append(int(j+4))
    cuts = [0,*sorted(corners),len(q)-1]
    result = []
    for start,end in zip(cuts,cuts[1:]):
        segs = fit_span(q[start:end+1],tol*.86,noise,a if start==0 else None,
                        -b if end==len(q)-1 and b is not None else None)
        if not segs:
            return None
        result.extend(segs)
    return result


def reverse(segs):
    return [dict(s,points=s["points"][::-1]) if "points" in s else dict(s,clockwise=not s["clockwise"])
            for s in reversed(segs)]


def resolve(edges,refs):
    pieces = []
    for idx in refs:
        seq = edges[abs(idx)-1]["segments"]
        pieces.extend(seq if idx>0 else reverse(seq))
    return pieces


def sample_loop(segs):
    def points(s):
        if "points" in s and tuple(s["points"][0])>tuple(s["points"][-1]):
            return sample_segment(reverse([s])[0],.0002)[::-1]
        return sample_segment(s,.0002)
    return np.vstack([points(s)[:-1] for s in segs])


def _reversals(points):
    # A cubic's signed curvature numerator is quadratic in its parameter.
    a,b,c = np.diff(points,axis=0)
    def cross(u,v):
        return u[0]*v[1]-u[1]*v[0]
    x,y,z = cross(a,b),cross(a,c),cross(b,c)
    signs = [x,z]
    if x-y+z:
        t = (2*x-y)/(2*(x-y+z))
        if 0<t<1:
            signs.insert(1,x*(1-t)**2+y*t*(1-t)+z*t**2)
    return np.count_nonzero(np.diff([np.sign(v) for v in signs if abs(v)>1e-9]))


def balance_joins(edges,nodes,pitch,tol,install,details,limits):
    """Rotate paired handles together towards equal signed end curvature."""
    facets = sh.STRtree([sh.LineString(f["points"]) for f in details])
    for node in nodes:
        for pair in node["pairs"]:
            (i,a),(j,b) = pair
            if i==j:
                continue
            left,right = edges[i-1],edges[j-1]
            x,y = left["segments"][-a],right["segments"][-b]
            if x["type"]!="spline" or y["type"]!="spline":
                continue
            p,q = (np.array(s["points"])[::1-2*k]/pitch for s,k in ((x,a),(y,b)))
            h,g = np.linalg.norm(p[1]-p[0]),np.linalg.norm(q[1]-q[0])
            if min(h,g)<.1 or not np.array_equal(p[0],q[0]):
                continue
            # At a cubic endpoint curvature is 2/3 cross(t, P2-P0)/h².
            t = unit(p[1]-p[0])
            axis = unit((p[2]-p[0])/h**2-(q[2]-q[0])/g**2)
            if abs(axis@t)<.01:
                continue
            delta = axis*np.sign(axis@t)-t
            step = min(1.,min(.22,tol/max(h,g))/max(np.linalg.norm(delta),1e-9))
            direction = unit(t+step*delta)
            # A nearly tangent third branch can cross between samples at a
            # cusp. Keep its original approach and let topology repair run.
            crowded = False
            for idx,side in node.get("ends",[]):
                if idx in (i,j):
                    continue
                other = edges[idx-1]["segments"][-side]
                v = _tangent(other,-side)
                if max(abs(t@v),abs(direction@v))>math.cos(math.radians(15)):
                    crowded = True
                    break
            if crowded or np.linalg.norm(direction-t)<1e-5:
                continue
            candidates = []
            for edge,k,v in ((left,a,h*direction),(right,b,-g*direction)):
                seq = scaled(edge["segments"],1/pitch)
                pts = seq[-k]["points"]
                before = _reversals(pts)
                pts[1-3*k] = (np.asarray(pts[-k])+v).tolist()
                xy = dense(seq,.01)
                raw = edge["estimate_px"]
                if (_reversals(pts)>before or not sh.LineString(xy).is_simple or
                        len(facets.query(sh.LineString(xy*pitch),predicate="crosses")) or
                        max(_directed(u,w,tol-.01)[2] for u,w in ((raw,xy),(xy,raw)))>tol-.01):
                    break
                candidates.append((edge,seq,k))
            if len(candidates)==2:
                # Topology repair can refit just one neighbour later. Reuse
                # the same derivative constraint on both sides of that join.
                limits[i,a],limits[j,b] = direction,-direction
                for edge,seq,k in candidates:
                    original = edge["segments"]
                    install(edge,seq)
                    original[-k]["points"][1-3*k] = edge["segments"][-k]["points"][1-3*k]
                    for seg in original:
                        seg["metrics"]["max_mm"] = edge["deviation_mm"]
                    edge["segments"] = original


def separate_tips(edges,refs,width,tol,pitch,fixed,install):
    """Give a freestanding loop clearance at a fused tip, never split a shared run."""
    lines = [sh.LineString(np.vstack([sample_loop(e["segments"]),
              sample_segment(e["segments"][-1],.0002)[-1]])/pitch) for e in edges]
    tree = sh.STRtree(lines)
    target = min(.38*width,.9*tol)
    changes = {}
    for part,ids in refs.items():
        if len(ids)!=1:
            continue
        i = abs(ids[0])-1
        e,line = edges[i],lines[i]
        if (len(e["owners"])!=1 or tuple(e["raw_px"][0]) in fixed or
                any(s["type"] not in ("spline","line") for s in e["segments"])):
            continue
        near = [j for j in tree.query(line,predicate="dwithin",distance=target) if j!=i]
        if not near or any(len(edges[j]["owners"])!=2 for j in near):
            continue
        wall = sh.union_all([lines[j] for j in near])
        # Only an isolated approach on one side of a longer boundary.
        if wall.length<line.length or (line.intersects(wall) and line.intersection(wall).geom_type!="Point"):
            continue
        contact = line.intersection(wall.buffer(target))
        if contact.length>.2*line.length or contact.length>3*width:
            continue
        if contact.is_empty or contact.length==0:
            continue
        tip = np.array(contact.centroid.coords[0])
        local = sh.get_coordinates(wall.intersection(contact.centroid.buffer(3*width)).segmentize(1))
        if len(local)<5:
            continue
        values,axes = np.linalg.eigh(np.cov(local.T))
        if values[0]>.03*values[1]:
            continue
        inward = axes[:,0]
        if (np.array(sh.Polygon(line).centroid.coords[0])-tip)@inward<0:
            inward = -inward
        depth = (sh.get_coordinates(line)-tip)@inward
        if depth.max()<3*width or depth.min()<-width:
            continue
        # Affine taper preserves tangent continuity, anchors the far side.
        gap = line.distance(wall)
        for step in (1.,.75,.5,.25):
            shift = step*(target-gap)
            def move(s):
                q = np.asarray(s["points"])
                scale = (depth.max()-(q-tip)@inward)/np.ptp(depth)
                return dict(type=s["type"],points=(q+shift*scale[:,None]*inward).tolist())
            seq = [move(s) for s in scaled(e["segments"],1/pitch)]
            xy = dense(seq,.01)
            new = sh.LineString(xy)
            if new.distance(wall)<=gap+.05 or not new.is_ring:
                continue
            if max(_directed(a,b,tol-.01)[2] for a,b in
                   ((e["estimate_px"],xy),(xy,e["estimate_px"])))>tol-.01:
                continue
            install(e,seq)
            changes[part] = dict(before_px=gap,after_px=new.distance(wall),shift_px=shift)
            break
    return changes


def trace_shared(image,pitch,mode="Balanced",adjust=100,verification=.045,baseline=None,stroke_limit=None,components=False,**options):
    from copy import deepcopy
    result = deepcopy(baseline) if baseline else trace_parts(image,pitch,**options)
    r = result.report
    if r["outline_position"]!="Centreline" or pitch!=r["pitch"] or not 50<=adjust<=150:
        raise ValueError("Shared fitting requires a centreline graph at the image scale and 50–150% smoothing.")
    borders,dt,pad,noise,count,_ = cells(image,pitch,r["min_area"],r["polarity"],r["threshold"])
    tol = max(noise or 0,{"Exact":.45,"Balanced":2.4,"Smooth":3.45}[mode]*adjust/100)
    if stroke_limit is not None:
        tol = max(noise or 0,min(tol,stroke_limit))
    edges,refs = network(result.parts,pitch,result.open_curves)
    refine(edges,borders,dt,pad,r["stroke_px"])
    straighten(edges,r['stroke_px'],min(tol,2.4))
    fixed = {tuple(np.asarray(pt)/pitch) for f in result.open_curves for pt in (f["points"][0],f["points"][-1])}
    for e in edges:
        for side in (0,-1):
            if tuple(e["raw_px"][side]) in fixed:
                e["estimate_px"][side] = e["raw_px"][side]
                e.pop("straight_px",None)
    limits,nodes = pair(edges)
    issues = []
    r.update(mode="Shared centreline",smoothness=mode,slider=adjust,edges_fitted=edges,
             nodes=nodes,pair_angle=ANGLE,join_issues=issues,
             tolerances=dict(noise_px=noise,noise_mm=None if noise is None else noise*pitch,straight_samples=count,smoothing_px=tol,
                smoothing_mm=tol*pitch,verification_mm=verification))
    def deviation(raw,xy,budget):
        limit = tol-budget
        upper = max(_directed(raw,xy,limit)[2],_directed(xy,raw,limit)[2])
        return float(upper+budget)
    def install(e,segs):
        raw = e["estimate_px"]
        if segs:
            xy = np.vstack([*[sample_segment(s,.01)[:-1] for s in segs],sample_segment(segs[-1],.01)[-1]])
            dev = deviation(raw,xy,.01)
            if dev>tol:
                segs = None
        if not segs:
            issues.append(dict(reason="Fit rejected, retained measured lines",point_px=raw[0].tolist(),edge=e["id"]))
            path = sh.LineString(raw)
            simple = path.simplify(min(.25,tol*.5))
            dev = deviation(raw,np.array(simple.coords),0)
            pts = np.array(simple.coords) if dev<=tol else raw
            if dev>tol:
                dev = 0.
            segs = [dict(type="line",points=[x.tolist(),y.tolist()]) for x,y in zip(pts,pts[1:])]
        e["segments"] = scaled(segs,pitch)
        e["deviation_mm"] = float(dev*pitch)
        e["verified"] = dev*pitch<=verification
        if not e["verified"] and verification/pitch>.01:
            xy = np.vstack([*[sample_segment(s,.01)[:-1] for s in segs],sample_segment(segs[-1],.01)[-1]])
            limit = verification/pitch-.01
            e["verified"] = bool(max(_directed(raw,xy,limit)[2],_directed(xy,raw,limit)[2])<=limit)
        if not e["verified"]:
            issues.append(dict(reason="Verification limit exceeded",point_px=raw[0].tolist(),edge=e["id"]))
        for s in e["segments"]:
            s["metrics"] = dict(passed=True,max_mm=e["deviation_mm"])
    for e in edges:
        install(e,fit_edge(e,limits,tol,noise or 0))
    if components:
        balance_joins(edges,nodes,pitch,tol,install,result.open_curves,limits)
    # A failed loop must invalidate the same edges for all of its neighbours.
    for _ in range(3*len(edges)+1):
        failed = set()
        for part in result.parts:
            seq = resolve(edges,refs[part.id])
            q = sample_loop(seq)
            # Two opposing arcs can both flatten into the same chord. Reject
            # that fit before constructing a LinearRing and retry locally.
            if len(q)<3:
                failed.update(map(abs,refs[part.id]))
                issues.append(dict(reason="Collapsed loop",part=part.id,point_px=(q[0]/pitch).tolist()))
                continue
            poly = sh.Polygon(q)
            if not poly.is_valid or poly.exterior.is_ccw!=sh.Polygon(part.displayed["points"]).exterior.is_ccw:
                affected = set(map(abs,refs[part.id]))
                location = q[0]
                reason = sh.is_valid_reason(poly)
                if "intersection[" in reason:
                    location = np.fromstring(reason.split("[")[-1].rstrip("]"),sep=" ")[:2]
                    # Repair only incident spans. Unrelated edges of a large face
                    # must not lose their fits when two local strokes collide.
                    local = set()
                    for idx in affected:
                        chain = edges[idx-1]["segments"]
                        line = sh.LineString(np.vstack([sample_loop(chain),sample_segment(chain[-1],.0002)[-1]]))
                        if line.distance(sh.Point(location))<1e-6:
                            local.add(idx)
                    affected = local or affected
                failed.update(affected)
                issues.append(dict(reason="Loop topology or orientation failed",part=part.id,
                                   edges=sorted(affected),point_px=(location/pitch).tolist()))
        if not failed:
            break
        # Tighten a loose fit before rejecting its measured midpoint evidence.
        # A neighbouring loop may also contain an already repaired edge.
        pending = [edges[i-1] for i in sorted(failed) if not edges[i-1].get("locked")]
        if not pending:
            raise ValueError("Unresolved crossing in the measured graph")
        for edge in pending:
            if tol>2.4 and not edge.get("tightened"):
                edge["tightened"] = True
                install(edge,fit_edge(edge,limits,2.4,noise or 0))
                continue
            if edge.get("fallback"):
                edge["locked"] = True
                raw = edge["raw_px"].copy()
                raw[[0,-1]] = edge["estimate_px"][[0,-1]]
                reduced = sh.LineString(raw).simplify(min(tol*.25,.25))
                pts = np.asarray(reduced.coords)
                install(edge,[dict(type="line",points=[x.tolist(),y.tolist()]) for x,y in zip(pts,pts[1:])])
                issues.append(dict(reason="Locked to simplified graph",edge=edge["id"],point_px=raw[0].tolist()))
                continue
            edge["fallback"] = True
            edge["rejected_midpoints"] = edge["estimate_px"].tolist()
            edge.pop("straight_px",None)
            edge["estimate_px"] = np.array(edge["skeleton_px"])
            edge["estimate_px"][[0,-1]] = np.array(edge["rejected_midpoints"])[[0,-1]]
            install(edge,fit_edge(edge,limits,min(tol,2.4)*.6,noise or 0))
    else:
        raise ValueError("Shared loops could not be rebuilt. Original graph remains available.")
    if components:
        r["tip_clearance"] = separate_tips(edges,refs,r["stroke_px"],tol,pitch,fixed,install)
        for part in result.parts:
            if part.id in r["tip_clearance"]:
                idx = abs(refs[part.id][0])
                for node in nodes:
                    node["ends"] = [end for end in node["ends"] if end[0]!=idx]
                    node["pairs"] = [pair for pair in node["pairs"] if all(end[0]!=idx for end in pair)]
                part.flags.append("Possible tip contact")
                part.review.append("TOPOLOGY")
        nodes[:] = [node for node in nodes if node["ends"]]
        issues[:] = [i for i in issues if i["reason"]!="Verification limit exceeded"]
        issues.extend(dict(reason="Verification limit exceeded",point_px=e["estimate_px"][0].tolist(),
                           edge=e["id"]) for e in edges if not e["verified"])
    for issue in issues:
        if "part" in issue:
            issue["resolved"] = True
    for part in result.parts:
        seq = resolve(edges,refs[part.id])
        loop = curve(sample_loop(seq))
        loop["edge_ids"] = refs[part.id]
        if part.suggestion:
            part.visible_outline = loop
        else:
            part.outline = part.visible_outline = loop
    # A short facet may be another representation of an existing shared
    # stroke. Reuse its fit only with matching endpoints and a two-way gate.
    for detail in result.open_curves:
        p = np.array(detail["points"])/pitch
        for e in edges:
            if len(e["owners"])<2:
                continue
            q = e["raw_px"]
            idx = e["id"]
            if np.array_equal(p[[0,-1]],q[[-1,0]]):
                idx = -idx
            elif not np.array_equal(p[[0,-1]],q[[0,-1]]):
                continue
            seq = resolve(edges,[idx])
            xy = np.vstack([sample_loop(seq),seq[-1]["points"][-1]])
            bound = deviation(p,xy/pitch,.0002/pitch)
            if bound<=tol:
                detail.update(edge_ids=[idx],original_points=detail["points"],points=xy.tolist(),
                              segments=seq,deviation_mm=bound*pitch)
                break
    for e in edges:
        e["final_shift_px"] = stats(np.linalg.norm(e["estimate_px"]-e["skeleton_px"],axis=1))
        for key in ("raw_px","estimate_px"):
            e[key] = e[key].tolist()
    hierarchy(result.parts)
    from .join_review import inspect
    inspect(result)
    return result
