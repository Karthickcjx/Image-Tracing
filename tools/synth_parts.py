"""Reproducible layered drawings. Analytic shapes sampled before rasterization."""
import json
from pathlib import Path
import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment
from shapely import Polygon, LineString, Point, affinity, get_coordinates, points, distance

PITCH = .01
LIMIT = .035


def templates():
    t = np.linspace(0,2*np.pi,512,endpoint=False)
    x,y = np.cos(t),np.sin(t)
    u = np.linspace(0,1,240)
    arc = np.linspace(0,1.65*np.pi,300)
    r = .15+.52*arc/arc[-1]
    return [
        ("bead",Polygon(np.c_[.55*x,.55*y])),
        ("petal",Polygon(np.c_[.4*x,.63*y])),
        ("teardrop",Polygon(np.c_[.41*x*(1+.68*y),.65*y])),
        ("petal",Polygon(np.c_[.39*x*abs(x),.7*y])),
        ("scroll",LineString(np.c_[r*np.cos(arc),r*np.sin(arc)]).buffer(.103,quad_segs=24)),
        ("band",LineString(np.c_[1.4*u-.7,.16*np.sin(u*np.pi)]).buffer(.112,quad_segs=24))]


def compose(index,heldout=False,*,variation=None):
    """Each design has a different rotation, back shape, exposure and pen."""
    rng = np.random.default_rng(98311+index)
    width = (2,3,5)[index%3]
    target = (0,.1,.2,.3,.45,.6)[index//6]
    specs = templates()
    if variation is not None:
        rng = np.random.default_rng(172703+variation)
        width = int(rng.integers(1,7))
        target = float(rng.uniform(.025,.60))
    if heldout:
        specs = [("bead",Point(0,0).buffer(.24,quad_segs=64)) for _ in range(6)]
    full = []
    for i,(_,p) in enumerate(specs):
        p = affinity.rotate(p,float(rng.uniform(-55,55)),origin=(0,0))
        if heldout:
            a = i*np.pi/3
            x,y = 3+1.1*np.cos(a),2+1.1*np.sin(a)
        else:
            x,y = 1.05+1.95*(i%3),1.02+1.96*(i//3)
        full.append(affinity.translate(p,x,y))
    back = index%6
    if not heldout:
        p = full[back]
        x,y = p.centroid.coords[0]
        lo,hi = 0.,1.6
        for _ in range(32):
            d = (lo+hi)/2
            cover = Point(x+d,y).buffer(.67,quad_segs=128)
            if p.intersection(cover).area>target*p.area:
                lo = d
            else:
                hi = d
        # Keep the seventh component clear of adjacent columns.
        shift = 2.1
        full[back] = affinity.translate(p,shift-x,4.92-y)
        full.append(Point(shift+hi,4.92).buffer(.67,quad_segs=128))
        specs.append(("bead",full[-1]))
        full.append(Point(shift+hi,4.92).buffer(.16,quad_segs=64))
        specs.append(("bead",full[-1]))
    image = np.full((600,600),255,np.uint8)
    truth = []
    for i,poly in enumerate(full):
        pts = np.rint((np.array(poly.exterior.coords)/PITCH-.5)*256).astype("int32")
        cv2.fillPoly(image,[pts],255,cv2.LINE_AA,8)
        cv2.polylines(image,[pts],True,0,width,cv2.LINE_AA,8)
        hidden = poly.boundary.intersection(full[6]) if i==back and not heldout else LineString()
        region = poly.difference(full[6]) if i==back and not heldout else poly
        truth.append(dict(type=specs[i][0],full=poly,visible=region,hidden=hidden,
                          parent=6 if i==7 else None))
    return image,truth,dict(index=index,pen_px=width,target=target,back=back,
        hidden_fraction=max(0.,1-truth[back]["visible"].area/full[back].area),heldout=heldout)


def samples(line):
    return points(get_coordinates(line.segmentize(.005)))


def maximum(line,other):
    return float(np.max(distance(samples(line),other)))


def score(result,truth,case):
    parts = result.parts
    candidates = [Polygon(p.visible_outline["points"]) for p in parts]
    iou = np.array([[t["visible"].intersection(p).area/t["visible"].union(p).area
                     for p in candidates] for t in truth])
    pairs = {int(i):int(j) for i,j in zip(*linear_sum_assignment(-iou)) if iou[i,j]>=.5}
    rows = []
    for i,t in enumerate(truth):
        row = dict(id=i,expected=t["type"],matched=i in pairs,hidden_mm=t["hidden"].length)
        rows.append(row)
        if i not in pairs:
            continue
        p = parts[pairs[i]]
        visible = t["full"].boundary.difference(truth[6]["full"]) if (
            not case["heldout"] and i==case["back"]) else t["full"].boundary
        # Clip both predicted and true runs by the same known foreground mask.
        pred = candidates[pairs[i]].boundary
        if t["hidden"].length:
            pred = pred.difference(truth[6]["full"].buffer(.012))
        parent = t["parent"]
        row.update(part=p.id,iou=float(iou[i,pairs[i]]),label=p.type,
                   correct_type=p.type==t["type"],nesting=(p.parent_id is None if parent is None
                   else parent in pairs and p.parent_id==parts[pairs[parent]].id),
                   visible_max_mm=max(maximum(visible,pred),maximum(pred,visible)) if not pred.is_empty else None)
        if p.completed:
            inferred = LineString(p.inferred)
            row["inferred_mm"] = inferred.length
            row["inferred_max_mm"] = (max(maximum(inferred,t["hidden"]),maximum(t["hidden"],inferred))
                                       if t["hidden"].length else None)
            row["false_completion"] = not bool(t["hidden"].length)
    case.update(truth=len(truth),found=len(parts),matched=len(pairs),parts=rows)
    if case["target"] and not case["heldout"]:
        case["z_correct"] = (case["back"] in pairs and 6 in pairs and
            [parts[pairs[case["back"]]].id,parts[pairs[6]].id] in result.overlap)
    return case


def summary(rows):
    matched = [p for r in rows for p in r["parts"] if p["matched"]]
    inferred = [p["inferred_max_mm"] for p in matched if p.get("inferred_max_mm") is not None]
    visible = [p["visible_max_mm"] for p in matched if p["visible_max_mm"] is not None]
    return dict(pieces=len(rows),matched=len(matched),truth=sum(r["truth"] for r in rows),
        found=sum(r["found"] for r in rows),recall=len(matched)/sum(r["truth"] for r in rows),
        precision=len(matched)/max(1,sum(r["found"] for r in rows)),
        visible_max_mm=max(visible,default=None),visible_pass=sum(v<=LIMIT for v in visible),
        inferred_count=len(inferred),inferred_max_mm=max(inferred,default=None),
        false_completions=sum(p.get("false_completion",False) for p in matched),
        correct_type=sum(p["correct_type"] for p in matched),nesting=sum(p["nesting"] for p in matched),
        z_correct=sum(r.get("z_correct",False) for r in rows),z_pairs=sum("z_correct" in r for r in rows))


def run():
    from engine.parts import segment
    out = Path("build/parts/synthetic")
    out.mkdir(parents=True,exist_ok=True)
    rows = []
    for n in range(37):
        image,truth,case = compose(n%36,n==36)
        cv2.imwrite(str(out/f"{n:02}.png"),image)
        (out/f"{n:02}.json").write_text(json.dumps([dict(type=t["type"],parent=t["parent"],
            outline=list(t["full"].exterior.coords)) for t in truth]),encoding="utf8")
        result = segment(image,PITCH)
        rows.append(score(result,truth,case))
    data = dict(reference="Synthetic design truth in mm",physical=None,tolerance_mm=LIMIT,
                low=summary(rows[:24]),high=summary(rows[24:36]),heldout=summary(rows[-1:]))
    data["stages"] = {}
    for stage in range(1,6):
        comparison = []
        if stage==5:
            comparison = rows
        else:
            for n in range(36):
                image,truth,case = compose(n)
                comparison.append(score(segment(image,PITCH,stage=stage),truth,case))
        data["stages"][stage] = dict(low=summary(comparison[:24]),high=summary(comparison[24:36]))
    print(data["low"],data["high"],data["heldout"])
    Path("docs/parts_synthetic.json").write_text(json.dumps(dict(data,rows=rows),indent=2,
                                               allow_nan=False),encoding="utf8")


if __name__=="__main__":
    run()

def occlusion(level,index):
    """Independent randomized case with an explicit CAD clipping corner on alternate trials."""
    from shapely import box
    rng = np.random.default_rng(861040+level*100+index)
    family = index%6
    kind,shape = templates()[family]
    name = ("circle","ellipse","teardrop","petal","scroll","band")[family]
    angle = float(rng.uniform(-180,180))
    shape = affinity.rotate(shape,angle,origin=(0,0))
    shape = affinity.scale(shape,float(rng.uniform(.85,1.1)),float(rng.uniform(.9,1.1)),origin=(0,0))
    if (index//6)%2:
        x = shape.bounds[2]-.07
        clipped = shape.intersection(box(-2,-2,x,2))
        if clipped.geom_type=="Polygon":
            shape = clipped
    shift = rng.uniform(-.08,.08,2)
    shape = affinity.translate(shape,1.6+shift[0],1.6+shift[1])
    radius = float(rng.uniform(.95,1.28))
    y = float(1.6+rng.uniform(-.1,.1))
    lo,hi = 1.5,4.
    for _ in range(40):
        x = (lo+hi)/2
        front = Point(x,y).buffer(radius,quad_segs=128)
        if shape.intersection(front).area/shape.area>level/100:
            lo = x
        else:
            hi = x
    hidden = shape.boundary.intersection(front)
    q = np.array(shape.exterior.coords[:-1])
    delta = np.roll(q,-1,axis=0)-q
    a = np.arctan2(delta[:,1],delta[:,0])
    corners = q[np.abs(np.angle(np.exp(1j*(a-np.roll(a,1)))))>np.deg2rad(20)]
    corner = any(front.contains(Point(p)) for p in corners)
    image = np.full((340,520),255,np.uint8)
    pen = int(rng.integers(1,7))
    for poly in (shape,front):
        coords = np.rint((np.array(poly.exterior.coords)/PITCH-.5)*256).astype("int32")
        cv2.fillPoly(image,[coords],255,cv2.LINE_AA,8)
        cv2.polylines(image,[coords],True,0,pen,cv2.LINE_AA,8)
    return image,shape,front,dict(level=level,index=index,shape=name,kind=kind,corner=corner,
        pen_px=pen,angle=angle,area_hidden_pct=100*shape.intersection(front).area/shape.area)

