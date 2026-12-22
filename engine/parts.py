"""Designer parts in source millimetres. Overlap is permitted between valid loops."""
from dataclasses import asdict, dataclass, field
from collections import Counter
import math

import cv2
import numpy as np
from scipy.spatial import cKDTree
from shapely import Polygon, LineString, STRtree, distance, points

from .geometry import sample_segment
from .preprocess import preprocess
from .regions import enclosed
from .trace import validate

TYPES = ("bead","teardrop","petal","scroll","band","stone_seat","stone","cap","pearl","wire","other")


@dataclass
class Part:
    id: int
    outline: dict
    visible_outline: dict
    name: str = ""
    type: str = "other"
    completed: bool = False
    completed_ranges: list = field(default_factory=list)
    inferred: list = field(default_factory=list)
    parent_id: int | None = None
    z_order: int = 0
    layer: str = "other"
    confidence: float = .35
    flags: list = field(default_factory=list)
    area_mm2: float = 0.
    centroid: list = field(default_factory=list)
    descriptors: dict = field(default_factory=dict)
    visible: bool = True
    rule_score: float | None = None
    review: list = field(default_factory=list)
    risks: dict = field(default_factory=dict)

    @property
    def suggestion(self):
        # No family passed the maximum-error gate at the first 10% level.
        return self.completed and "accepted" not in self.flags and (
            not self.outline.get("component_fit") or self.outline.get("review_only",False))

    @property
    def displayed(self):
        return self.visible_outline if self.suggestion else self.outline


@dataclass
class PartSet:
    parts: list[Part]
    open_curves: list
    adjacency: list
    overlap: list
    report: dict

    def data(self):
        return asdict(self)


def curve(xy):
    poly = Polygon(xy)
    loop = dict(points=[list(q) for q in list(poly.exterior.coords)[:-1]],closed=True,
                hole=False,circle=None)
    validate([loop])
    return loop


def close_gaps(mask,limit):
    if not math.isfinite(limit) or limit<0:
        raise ValueError("Invalid gap limit.")
    skeleton = cv2.ximgproc.thinning(mask)
    log = []
    if limit:
        counts = cv2.filter2D((skeleton>0).astype("uint8"),-1,np.ones((3,3),np.uint8))
        ends = np.argwhere((counts==2)&(skeleton>0))[:,::-1]
        pairs = cKDTree(ends).query_pairs(limit)
        used = set()
        for d,a,b in sorted((math.dist(ends[a],ends[b]),a,b) for a,b in pairs):
            if a in used or b in used or d>limit:
                continue
            cv2.line(skeleton,tuple(ends[a]),tuple(ends[b]),255,1)
            used.update([a,b])
            log.append(dict(endpoints_px=ends[[a,b]].tolist(),distance_px=d))
    return skeleton,log


def descriptors(poly):
    q = np.array(poly.minimum_rotated_rectangle.exterior.coords)
    lengths = np.linalg.norm(np.diff(q,axis=0),axis=1)
    p = np.array(poly.exterior.coords[:-1])
    center = np.array(poly.centroid.coords[0])
    axis = (q[1:]-q[:-1])[lengths.argmax()]/lengths.max()
    local = (p-center)@np.stack([axis,axis[::-1]*[-1,1]]).T
    mirror = Polygon(local*[1,-1])
    sym = Polygon(local).intersection(mirror).area/poly.area
    sample = np.array([poly.exterior.interpolate(t,normalized=True).coords[0]
                       for t in np.arange(64)/64])
    d = np.roll(sample,-1,0)-sample
    angles = np.arctan2(d[:,1],d[:,0])
    turn = np.abs(np.angle(np.exp(1j*(angles-np.roll(angles,1)))))
    return dict(area=poly.area,aspect=float(lengths.max()/lengths.min()),
        circularity=4*np.pi*poly.area/poly.length**2,convexity=poly.area/poly.convex_hull.area,
        symmetry=float(sym),peak_turn=float(turn.max()),turn_sum=float(turn.sum()),
        taper=float(abs(local[:,0].max()+local[:,0].min())/lengths.max()))


def classify(d):
    a,c,v,s,t = (d[k] for k in ("aspect","circularity","convexity","symmetry","taper"))
    if d.get("body"):
        return ("wire" if a>5 else "band"),.74
    if d.get("relative_size",0)>5 and a<1.55 and s>.73 and v>.88 and c>.65:
        return "pearl",.64
    if c>.85 and a<1.2:
        return ("pearl" if d.get("relative_size",0)>5 else "bead"),.9
    if a>5 and v>.86:
        return "wire",.72
    if a>3 and c<.62:
        return "band",.71
    if v<.65 and d["turn_sum"]>10:
        return "scroll",.65
    if v>.91 and s>.82 and 1.15<a<3:
        if t>.05:
            return "teardrop",.71
        return "petal",.68
    if d.get("parent_ratio",0)>.6 and v>.9:
        return "stone",.57
    return "other",.34


def hierarchy(parts):
    polys = [Polygon(p.outline["points"]) for p in parts]
    tree = STRtree(polys)
    for i,(p,poly) in enumerate(zip(parts,polys)):
        p.area_mm2 = poly.area
        p.centroid = list(poly.centroid.coords[0])
        parents = [j for j in tree.query(poly) if polys[j].area>poly.area and polys[j].covers(poly)]
        j = min(parents,key=lambda j:(polys[j].area,j),default=None)
        p.parent_id = parts[j].id if j is not None else None
        p.descriptors["parent_ratio"] = poly.area/polys[j].area if j is not None else 0.
    return polys


def candidates(prepared,gap_mm,min_area):
    mask,t = prepared.base_mask,prepared.transform
    pitch = t.mm_per_px
    skeleton,log = close_gaps(mask,gap_mm/pitch)
    for entry in log:
        entry["endpoints_px"] = (np.array(entry["endpoints_px"])-t.pad+.5).tolist()
        entry["distance_mm"] = entry["distance_px"]*pitch
    _,count = enclosed(skeleton)
    dt = cv2.distanceTransform(mask,cv2.DIST_L2,cv2.DIST_MASK_PRECISE)
    typical = float(np.median(dt[skeleton>0]))
    contours,hierarchy_ = cv2.findContours(skeleton,cv2.RETR_CCOMP,cv2.CHAIN_APPROX_NONE)
    cells = [c for c,h in zip(contours,hierarchy_[0]) if h[3]>=0] if contours else []
    # Grow only wide medial runs back to the source ink edges.
    wide = (skeleton>0)&(dt>=max(3,2*typical))
    body = np.zeros_like(mask)
    for y,x in np.argwhere(wide):
        cv2.circle(body,(int(x),int(y)),int(dt[y,x]),255,-1)
    bodies = cv2.findContours(body&mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_NONE)[0]
    if not cells and not bodies and typical>=3:
        bodies = cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_NONE)[0]
    parts = []
    rejected = 0
    for group,is_body in ((cells,False),(bodies,True)):
        for c in group:
            if len(c)<4 or cv2.contourArea(c)<max(min_area/pitch**2,typical**2*3):
                rejected += 1
                continue
            if is_body and (cv2.arcLength(c,True)<24*typical or cv2.contourArea(c)<40*typical**2):
                continue
            xy = (c[:,0].astype(float)-t.pad+.5)*pitch
            poly = Polygon(xy).buffer(0)
            if poly.geom_type!="Polygon" or poly.is_empty:
                rejected += 1
                continue
            poly = poly.simplify(.72*pitch)
            if not poly.is_valid or poly.area<min_area:
                rejected += 1
                continue
            loop = curve(poly.exterior.coords)
            part = Part(len(parts)+1,loop,loop,descriptors=dict(body=is_body))
            parts.append(part)
    report = dict(gaps=log,cells=count,filtered=rejected,stroke_px=2*typical,
                  bodies=sum(p.descriptors["body"] for p in parts),pitch=pitch,
                  gap_limit_mm=gap_mm,physical_error_mm=None)
    return parts,report,skeleton


def segment(image,pitch,gap_mm=0.,min_area=.01,polarity="auto",threshold=None,stage=5,calibrated=True,audit_open=True):
    prepared = preprocess(image,pitch,min_area_mm2=min_area,polarity=polarity,threshold=threshold,
                          max_upscale=1)
    parts,report,skeleton = candidates(prepared,gap_mm,min_area)
    report.update(min_area=min_area,threshold=threshold,polarity=polarity)
    if stage==1:
        parts = [p for p in parts if not p.descriptors["body"]]
    result = PartSet(parts,[],[],[],report)
    polys = hierarchy(parts)
    median = float(np.median([p.area_mm2 for p in parts])) if parts else 1.
    counts = Counter()
    for p,poly in zip(parts,polys):
        if stage>=3:
            p.descriptors.update(descriptors(poly),relative_size=p.area_mm2/median)
            p.type,p.confidence = classify(p.descriptors)
        p.layer = p.type
        counts[p.type] += 1
        p.name = f"{p.type}_{counts[p.type]:02}"
    if stage>=5:
        facets(result,skeleton,prepared)
        polys = hierarchy(parts)
        contextual_labels(parts,polys,pitch)
    if stage>=4:
        overlaps(result,polys,pitch)
        round_junctions(result,pitch)
        hierarchy(parts)
    if stage>=5 and audit_open and result.open_curves:
        from .open_detail import audit
        audit(result,prepared)
    if stage>=5 and calibrated:
        from .confidence import apply
        apply(result)
    for p in parts:
        if p.suggestion:
            p.flags.append("DO NOT TRUST · hidden range")
    return result

def round_junctions(result,pitch):
    from .trace import _circle
    from shapely import get_coordinates
    adjacent = {i for edge in result.adjacency for i in edge}
    for p in result.parts:
        if p.id not in adjacent or p.completed or p.type not in ("bead","pearl"):
            continue
        ring = Polygon(p.outline["points"]).exterior
        xy = get_coordinates(ring.segmentize(pitch/2))[:-1]
        center,radius,error = _circle(xy)
        residual = np.abs(np.linalg.norm(xy-center,axis=1)-radius)
        if (radius<8*pitch or np.percentile(residual,90)>pitch or
                error>(result.report["stroke_px"]+1)*pitch/2):
            continue
        seg = dict(type="circle",center=center.tolist(),radius=float(radius),clockwise=False)
        loop = curve(sample_segment(seg,pitch*.05))
        p.descriptors["circle_fit_max_mm"] = float(error)
        loop["measured"] = p.outline["points"]
        p.outline = p.visible_outline = loop


def interface(poly,other,pitch):
    """Sample the longest shared run and compare turning at its two junctions."""
    ring = poly.exterior
    n = max(12,round(ring.length/pitch))
    from shapely import line_interpolate_point, get_coordinates
    xy = get_coordinates(line_interpolate_point(ring,np.arange(n)/n,normalized=True))
    touching = distance(points(xy),other.exterior)<1.65*pitch
    starts = np.flatnonzero(touching & ~np.roll(touching,1))
    if not len(starts):
        return None
    size,i = max((int(np.argmin(np.roll(touching,-i))),int(i)) for i in starts)
    if size<6 or n-size<10:
        return None
    run = np.roll(xy,-i,0)
    w = min(7,(size-1)//2,(n-size)//2)
    scores = []
    for k in (0,size-1):
        a,b = run[k]-run[k-w],run[(k+w)%n]-run[k]
        scores.append(float(a@b/max(1e-12,np.linalg.norm(a)*np.linalg.norm(b))))
    return sum(scores)/2,run,size,scores


def complete(part,run,size,front,pitch):
    """Cubic Hermite bridge with tangent directions fixed by the two incoming chords."""
    if size>len(run)*.42:
        return False
    keep = run[size-1:].tolist()+[run[0].tolist()]
    # Use measured chords at each join, not single-pixel staircase tangents.
    w = min(6,len(keep)//5)
    keep = np.asarray([keep[0],*keep[w:-w],keep[-1]])
    a,b = keep[-1],keep[0]
    chord = np.linalg.norm(a-b)
    if chord<5*pitch:
        return False
    v = np.array([a-keep[-2],b-keep[1]])
    v /= np.maximum(np.linalg.norm(v,axis=1)[:,None],1e-12)
    if min(v[0]@(b-a),v[1]@(a-b))<.12*chord:
        return False
    length = chord*2/(3*(1+np.sqrt(max(0,(1-v[0]@v[1])/2))))
    seg = dict(type="spline",points=[a.tolist(),(a+v[0]*length).tolist(),
                                     (b+v[1]*length).tolist(),b.tolist()])
    inferred = sample_segment(seg,pitch*.08)
    if not front.buffer(2*pitch).covers(LineString(inferred)):
        return False
    poly = Polygon(np.vstack([keep,inferred[1:-1]]))
    old = Polygon(part.visible_outline["points"])
    if (not poly.is_valid or poly.area<=old.area or poly.area>old.area*2.25
            or old.difference(poly).area>.01*old.area):
        return False
    part.outline = curve(poly.exterior.coords)
    part.outline["bridge"] = seg
    part.inferred = inferred.tolist()
    part.completed_ranges = [[LineString(keep).length,poly.length]]
    part.completed = True
    part.flags.append("inferred")
    part.confidence *= .72
    return True


def overlaps(result,polys,pitch):
    tree = STRtree(polys)
    events = []
    for i,poly in enumerate(polys):
        for j in sorted(tree.query(poly,predicate="dwithin",distance=2*pitch)):
            if j<=i:
                continue
            a,b = result.parts[i],result.parts[j]
            if poly.exterior.distance(polys[j].exterior)>2*pitch:
                continue
            result.adjacency.append([a.id,b.id])
            left,right = interface(poly,polys[j],pitch),interface(polys[j],poly,pitch)
            if not left or not right:
                continue
            if left[0]>right[0]:
                left,right = right,left
                a,b = b,a
            if right[0]<.64 or right[0]-left[0]<.28 or min(right[3])<.24:
                for p in (a,b):
                    if "ambiguous junction" not in p.flags:
                        p.flags.append("ambiguous junction")
                        p.confidence *= .85
                continue
            events.append((right[0]-left[0],a,b,left))
    # Process strongest evidence first. A conflicting cycle cannot assign depth.
    import graphlib
    order = {p.id:set() for p in result.parts}
    for strength,a,b,entry in sorted(events,key=lambda e:-e[0]):
        order[b.id].add(a.id)
        try:
            list(graphlib.TopologicalSorter(order).static_order())
        except graphlib.CycleError:
            order[b.id].remove(a.id)
            a.flags.append("conflicting depth")
            continue
        result.overlap.append([a.id,b.id])
        if a.completed or not complete(a,entry[1],entry[2],Polygon(b.visible_outline["points"]),pitch):
            a.flags.append(f"unresolved behind {b.id}")
            a.confidence *= .7
    lookup = {p.id:p for p in result.parts}
    for k in graphlib.TopologicalSorter(order).static_order():
        lookup[k].z_order = max((lookup[j].z_order+1 for j in order[k]),default=0)


def contextual_labels(parts,polys,pitch):
    """Test for wraparound seats and clusters of small caps above a pearl."""
    tree = STRtree(polys)
    for p,poly in zip(parts,polys):
        if p.type not in ("stone","pearl"):
            continue
        near = [parts[i] for i in sorted(tree.query(poly,predicate="dwithin",distance=2*pitch))
                if parts[i]!=p and polys[i].exterior.distance(poly.exterior)<=2*pitch]
        if p.type=="stone":
            for q in near:
                if (q.descriptors["convexity"]<.7 and q.area_mm2>.2*p.area_mm2
                        and Polygon(q.outline["points"]).convex_hull.contains(poly.centroid)):
                    q.type = q.layer = "stone_seat"
                    q.name,q.confidence = f"stone_seat_{q.id:02}",.65
        else:
            caps = [q for q in near if q.area_mm2<.3*p.area_mm2
                    and q.centroid[1]<p.centroid[1] and q.type not in ("pearl","stone","stone_seat")]
            if len(caps)>=2:
                for q in caps:
                    q.type = q.layer = "cap"
                    q.name,q.confidence = f"cap_{q.id:02}",.61


def facets(result,skeleton,t):
    """Collect connected networks of finer straight strokes, bounded by heavier ink."""
    from .centreline import _adjacency, _paths
    from shapely import union_all
    xy = np.argwhere(skeleton>0)[:,::-1]
    adj = _adjacency(xy)
    paths = []
    width = result.report["stroke_px"]
    dt = cv2.distanceTransform(t.base_mask,cv2.DIST_L2,cv2.DIST_MASK_PRECISE)
    pitch = t.transform.mm_per_px
    for e in _paths(adj):
        coords = xy[e]
        if len(e)<width or e[0]==e[-1]:
            continue
        if (len(adj[e[0]])==len(adj[e[-1]])==1 and
                2*np.median(dt[coords[:,1],coords[:,0]])<6):
            axis = LineString((coords-t.transform.pad+.5)*pitch).simplify(pitch*.75)
            result.open_curves.append(dict(points=list(map(list,axis.coords)),closed=False,
                                           layer="centrelines",part_id=None))
            continue
        if width<4 or 2*np.median(dt[coords[:,1],coords[:,0]])>.68*width:
            continue
        q = (coords-t.transform.pad+.5)*pitch
        if LineString(q).hausdorff_distance(LineString([q[0],q[-1]]))>max(2.5*pitch,.09*math.dist(q[0],q[-1])):
            continue
        paths.append(LineString(q).simplify(1.2*pitch))
    if not paths:
        return
    tree = STRtree(paths)
    seen = set()
    for i in range(len(paths)):
        if i in seen:
            continue
        stack,group = [i],[]
        while stack:
            j = stack.pop()
            if j in seen:
                continue
            seen.add(j)
            group.append(paths[j])
            stack.extend(sorted(tree.query(paths[j],predicate="dwithin",distance=1.65*width*pitch)))
        if len(group)<3:
            continue
        network = union_all(group)
        hull = network.convex_hull
        if hull.area<(width*pitch)**2*4:
            continue
        members = []
        for p in result.parts:
            poly = Polygon(p.visible_outline["points"])
            if (poly.intersection(hull).area>.45*poly.area and
                    poly.exterior.distance(network)<2*pitch):
                members.append(p)
        if not members:
            continue
        # Union adjacent facet cells. A disconnected cluster is not one stone.
        shape = union_all([Polygon(p.visible_outline["points"]).buffer(1.1*pitch)
                           for p in members]).buffer(-1.1*pitch)
        if shape.geom_type!="Polygon" or shape.is_empty or shape.area/shape.convex_hull.area<.65:
            continue
        shape = Polygon(shape.exterior).simplify(.6*pitch)
        if any(not shape.buffer(width*pitch).covers(path) for path in group):
            continue
        owner = max(members,key=lambda p:p.area_mm2)
        loop = curve(shape.exterior.coords)
        stone = Part(owner.id,loop,loop,name=f"stone_{owner.id:02}",type="stone",layer="stone",
                     confidence=.75,descriptors=descriptors(shape),flags=["facet cluster"])
        ids = {p.id for p in members}
        result.parts[:] = [p for p in result.parts if p.id not in ids]+[stone]
        for path in group:
            q = list(map(list,path.coords))
            result.open_curves.append(dict(points=q,closed=False,layer="facets",part_id=stone.id,
                segments=[dict(type="line",points=[a,b]) for a,b in zip(q,q[1:])]))

