"""Self-referenced checks on measured jewellery geometry, in source pixels."""
from collections import defaultdict
from pathlib import Path
import json
import cv2
import numpy as np
from shapely import Polygon, Point, STRtree
from engine.preprocess import preprocess


def inspect(image, result, pitch):
    prep = preprocess(image, pitch, max_upscale=1,min_area_mm2=result.report.get("min_area",.01),
                      threshold=result.report.get("threshold"),polarity=result.report.get("polarity","auto"))
    pad = prep.transform.pad
    h,w = image.shape[:2]
    ink = prep.base_mask[pad:pad+h,pad:pad+w]
    drawn = np.zeros_like(ink)
    edge = cv2.subtract(ink,cv2.erode(ink,np.ones((3,3),np.uint8)))
    evidence = cv2.bitwise_or(edge,cv2.ximgproc.thinning(ink))
    distance = cv2.distanceTransform((evidence==0).astype("uint8"),cv2.DIST_L2,5)
    radius = max(1,int(np.ceil(result.report.get("stroke_px",2)/2)))
    tolerance = max(2,radius)
    flags = defaultdict(list)
    errors, polys = {}, {}
    def pixels(points):
        return np.rint(np.asarray(points)/pitch-.5).astype("int32")
    for p in result.parts:
        q = pixels(p.visible_outline["points"])
        if len(q)<3:
            flags[p.id].append("degenerate")
            continue
        poly = Polygon(np.asarray(p.visible_outline["points"])/pitch)
        if not p.visible_outline.get("closed"):
            flags[p.id].append("open loop")
        if poly.exterior.is_ccw:
            flags[p.id].append("counterclockwise outer loop in image coordinates")
        if not poly.is_valid:
            flags[p.id].append("self intersection")
            poly = poly.buffer(0)
        if poly.is_empty:
            continue
        polys[p.id] = poly
        if poly.area*pitch**2 < .01:
            flags[p.id].append("sliver")
        if p.descriptors.get("body") or p.type=="band":
            cv2.fillPoly(drawn,[q],255)
        cv2.polylines(drawn,[q],bool(p.visible_outline.get("closed")),255,1)
        x,y,width,height = cv2.boundingRect(q)
        x,y,X,Y = max(x,0),max(y,0),min(w,x+width),min(h,y+height)
        if x<X and y<Y:
            line = np.zeros((Y-y,X-x),np.uint8)
            cv2.polylines(line,[q-[x,y]],bool(p.visible_outline.get("closed")),1,1)
            error = float(distance[y:Y,x:X][line>0].max(initial=0))
        else:
            error = float(max(h,w))
        errors[p.id] = error
        if error>tolerance:
            flags[p.id].append("unsupported boundary")
        if poly.length**2>100*poly.area and len(q)>20:
            flags[p.id].append("possible merge")
    for edge in result.open_curves:
        cv2.polylines(drawn,[pixels(edge["points"])],False,255,1)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(2*radius+1,2*radius+1))
    missed = (ink>0)&(cv2.dilate(drawn,kernel)==0)
    ids = list(polys)
    tree = STRtree(list(polys.values()))
    parents = {p.id:p.parent_id for p in result.parts}
    for key,poly in polys.items():
        near = [ids[j] for j in tree.query(poly,predicate="dwithin",distance=2*radius) if ids[j]!=key]
        enclosing = [j for j in near if polys[j].area>poly.area and polys[j].covers(poly)]
        if parents[key]!=min(enclosing,key=lambda j:polys[j].area,default=None):
            flags[key].append("check nesting")
        for j in near:
            other = polys[j]
            if poly.intersection(other).area/poly.union(other).area>.93:
                flags[key].append("duplicate")
            elif poly.area<.08*other.area and poly.boundary.distance(other.boundary)<=2*radius:
                flags[key].append("possible split")
    count,labels,stats,centers = cv2.connectedComponentsWithStats((ink==0).astype("uint8"),connectivity=4)
    exterior = set(np.concatenate((labels[0],labels[-1],labels[:,0],labels[:,-1])))
    uncovered,doubled = [],[]
    for i in range(1,count):
        if i in exterior:
            continue
        x,y,width,height,_ = stats[i]
        cell = (labels[y:y+height,x:x+width]==i).astype("uint8")
        _,_,_,pos = cv2.minMaxLoc(cv2.distanceTransform(np.pad(cell,1),cv2.DIST_L2,5))
        probe = Point(x+pos[0]-.5,y+pos[1]-.5)
        owners = [ids[j] for j in tree.query(probe,predicate="intersects")]
        leaves = [k for k in owners if not any(polys[k].contains(polys[j]) and polys[k].area>polys[j].area for j in owners)]
        if not leaves:
            uncovered.append([i,*probe.coords[0]])
        elif len(leaves)>1:
            doubled.append([i,sorted(leaves)])
    yy,xx = np.nonzero(ink)
    symmetry = None
    if len(xx):
        left,right = int(xx.min()),int(xx.max())
        source = ink[:,left:right+1]>0
        overlap = (source&source[:,::-1]).sum()/max(1,(source|source[:,::-1]).sum())
        symmetry = dict(axis_px=(left+right+1)/2,ink_iou=float(overlap),evaluated=bool(overlap>=.65))
        if symmetry["evaluated"]:
            for key,poly in polys.items():
                x,y = poly.centroid.coords[0]
                reflected = Point(left+right+1-x,y)
                if not any(.5<polys[ids[j]].area/poly.area<2 for j in tree.query(reflected.buffer(2*radius))):
                    flags[key].append("missing mirror partner")
    ranked = sorted((dict(id=k,reasons=sorted(set(v)),max_px=errors.get(k)) for k,v in flags.items()),
                    key=lambda row:(-len(row["reasons"]),-(row["max_px"] or 0),row["id"]))
    return dict(reference="Source ink, measured loops only",tolerance_px=tolerance,
                unexplained_pct=100*float(missed.sum())/max(1,int((ink>0).sum())),
                uncovered=uncovered,doubled=doubled,mirror=symmetry,boundary_px=errors,
                inferred_parts=sum(p.completed for p in result.parts),review=ranked),missed


def write_report(image,result,pitch,directory):
    directory = Path(directory)
    directory.mkdir(exist_ok=True,parents=True)
    data,missed = inspect(image,result,pitch)
    overlay = cv2.cvtColor(image,cv2.COLOR_GRAY2BGR) if image.ndim==2 else cv2.cvtColor(image,cv2.COLOR_RGB2BGR)
    overlay[missed] = (0,0,255)
    cv2.imwrite(str(directory/"unexplained.png"),overlay)
    (directory/"checks.json").write_text(json.dumps(data,indent=2),encoding="utf8")
    return data


if __name__=="__main__":
    import argparse
    from engine.parts import segment
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image",type=Path)
    parser.add_argument("--pitch",type=float,required=True,help="Working grid pitch in mm/px")
    parser.add_argument("--out",type=Path,default=Path("build/parts"))
    args = parser.parse_args()
    drawing = cv2.imread(str(args.image),cv2.IMREAD_GRAYSCALE)
    if drawing is None:
        parser.error("Could not read the drawing")
    write_report(drawing,segment(drawing,args.pitch),args.pitch,args.out)
