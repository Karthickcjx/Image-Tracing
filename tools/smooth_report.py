"""Report from round-tripped Parts exports, without a real-image truth assumption."""
import json
from pathlib import Path
from collections import defaultdict

import cv2
import numpy as np
import shapely as sh
from scipy.spatial import cKDTree
from scipy.ndimage import gaussian_filter1d

from engine.geometry import _tangent,arc_parameters
from engine.smooth import cells,closed,controls,curvature,measurements,shared,stats,uniform,unit
from engine.trace import trace
from tools.smooth import OUT,PITCH,MODES,synthetic,source


def joins(loop,q):
    segs = loop.get("fair_segments")
    if not segs:
        vectors = unit(q-np.roll(q,1,0))
        angles = np.degrees(np.arccos(np.clip((vectors*np.roll(vectors,-1,0)).sum(1),-1,1)))
        jumps = np.zeros(len(q))
    elif len(segs)==1:
        angles,jumps = np.zeros(1),np.zeros(1)
    else:
        def k(s,end):
            if s["type"]=="line":
                return 0
            if s["type"]=="arc":
                _,r,_,sweep = arc_parameters(s["points"])
                return np.sign(sweep)/r
            p = np.array(s["points"])
            v = 3*np.diff(p,axis=0)[end]
            a = 6*np.diff(p,n=2,axis=0)[end]
            return (v[0]*a[1]-v[1]*a[0])/max(1e-12,np.linalg.norm(v)**3)
        pairs = list(zip(segs[-1:]+segs[:-1],segs))
        angles = np.degrees(np.arccos(np.clip([_tangent(a,-1)@_tangent(b,0) for a,b in pairs],-1,1)))
        jumps = abs(np.array([k(a,-1)-k(b,0) for a,b in pairs]))
    return dict(max_angle_deg=float(max(angles)),g1_breaks=int(sum(angles>1)),
                g2_breaks=int(sum((angles>1)|(jumps>.01))),max_finite_jump=float(max(jumps)))


def duplicate(paths,ink,width):
    trees = {k:cKDTree(uniform(p)) for k,p in paths.items()}
    marked = set()
    for i,a in trees.items():
        for j,b in trees.items():
            if i<=j or np.any(a.mins>b.maxes+1.5*width) or np.any(b.mins>a.maxes+1.5*width):
                continue
            u,v = (a,b) if a.n<=b.n else (b,a)
            d,idx = v.query(u.data)
            x,y = ((u.data+v.data[idx])/2).astype(int).T
            mask = ink[y.clip(0,len(ink)-1),x.clip(0,ink.shape[1]-1)]
            if np.mean(mask & (d>=.5*width) & (d<=1.5*width))>=.65:
                marked.update((i,j))
    return sorted(marked)


def corners(paths):
    # Two nominal 290/285 by 145 px rectangles sharing the central side.
    vertices = np.array([[x+.5,y+.5] for x in (65,355,640) for y in (245,390)])
    candidates = []
    for path in paths:
        p = np.asarray(path)
        if p[:,1].mean()<210:
            continue
        q = uniform(p,.5)
        v = unit(q-np.roll(q,12,0))
        turn = (v*np.roll(v,-12,0)).sum(1)
        selected = q[(turn<.85)&(turn<=np.roll(turn,1))&(turn<=np.roll(turn,-1))]
        # Recover actual vertices when the strongest turn is on a sparse polyline.
        if len(selected):
            candidates.extend(p[cKDTree(p).query(selected)[1]])
    return stats(cKDTree(candidates).query(vertices)[0]*PITCH) if candidates else None


def common_edges(paths):
    owners = defaultdict(list)
    for i,p in paths.items():
        for a,b in zip(p,np.roll(p,-1,0)):
            owners[tuple(sorted((tuple(a),tuple(b))))].append(i)
    pairs = defaultdict(list)
    for (a,b),ids in owners.items():
        if len(ids)==2 and ids[0]!=ids[1]:
            pairs[tuple(ids)].extend(np.linspace(a,b,max(1,int(np.ceil(np.linalg.norm(np.subtract(b,a))))),endpoint=False))
    return {k:np.array(v) for k,v in pairs.items() if len(v)>=8}


def pair_residual(common,paths):
    values,rows = [],[]
    for (i,j),ref in common.items():
        if i not in paths or j not in paths:
            rows.append(dict(pair=[i,j],missing=True))
            continue
        def projection(q):
            line = sh.LineString(closed(q))
            return sh.get_coordinates(sh.line_interpolate_point(line,sh.line_locate_point(line,sh.points(ref))))
        gaps = np.linalg.norm(projection(paths[i])-projection(paths[j]),axis=1)*PITCH
        values.extend(gaps)
        rows.append(dict(pair=[i,j],gap_mm=stats(gaps),samples=len(gaps)))
    return dict(pairs=rows,gap_mm=stats(values),samples=len(values),above_target=int(sum(np.array(values)>.045)))


def study(name,image):
    real = name=="tikka"
    y0 = len(image)//2 if real else 0
    borders,_,pad,*_ = cells(image,PITCH,.01,"auto",None)
    ref = sh.MultiLineString([closed(q-pad+.5) for _,q,_ in borders])
    # Spatial indexing avoids an all-pairs distance matrix.
    tree = sh.STRtree([sh.LineString([a,b]) for x in ref.geoms for a,b in zip(x.coords,list(x.coords)[1:])])
    items,summary,spots = {},{},[]
    if not real:
        advanced = trace(image,PITCH,.04,mode="advanced",corners=True)
        summary["advanced_inner_corner_mm"] = corners([np.array(l["points"])/PITCH for l in advanced["loops"] if l["hole"]])
    for key in MODES:
        file = name+"-"+key+("_UNSCALED" if real else "")+".3dm"
        data = json.loads((OUT/(file+".report.json")).read_text())
        report = data["report"]
        width = report["stroke_px"]
        canvas = cv2.cvtColor(image,cv2.COLOR_GRAY2BGR)
        paths,rows,plots,distances = {},[],[],[]
        moves = {a["part"]:a["offset_change_mm"] for a in report.get("shared_adjustments",[])}
        log = {r["part"]:r for r in report.get("cell_log",[]) if "after" in r}
        for part in data["parts"]:
            i = part["id"]
            loop = part["visible_outline"] if part["completed"] and "accepted" not in part["flags"] else part["outline"]
            p = np.array(loop["points"])/PITCH
            paths[i] = p
            q = uniform(p)
            _,d = tree.query_nearest(sh.points(q),return_distance=True,all_matches=False)
            distances.extend(d)
            segs = loop.get("fair_segments")
            row = dict(id=i,points=controls(segs) if segs else len(p),before=log.get(i,{}).get("before",len(p)),
                       border_px=stats(d),border_mm=stats(d*PITCH),**measurements(p,PITCH),**joins(loop,p))
            row["shared_adjustment_mm"] = moves.get(i)
            rows.append(row)
            k = gaussian_filter1d(curvature(q),1.5,mode="wrap")
            if key=="graph":
                score = abs(k-np.roll(k,1))
                for j in np.argsort(-score)[:12]:
                    if q[j,1]>=y0:
                        spots.append((float(score[j]),i,q[j].tolist()))
            plots.append(dict(id=i,p=np.round(q,2).tolist(),k=np.round(k/PITCH,4).tolist()))
            color = (175,103,0) if segs or key=="graph" else (0,99,213)
            cv2.polylines(canvas,[np.rint(p).astype(np.int32)],True,color,2,cv2.LINE_AA)
        for edge in data["open_curves"]:
            cv2.polylines(canvas,[np.rint(np.array(edge["points"])/PITCH).astype(np.int32)],False,(160,65,126),1)
        cv2.imwrite(str(OUT/f"{name}-{key}.png"),canvas)
        if key=="graph":
            common = common_edges(paths)
        neighbours = shared(paths,width,PITCH,.045)
        neighbours["graph_shared"] = pair_residual(common,paths)
        duplicates = duplicate(paths,image<160,8 if real else width)
        summary[key] = dict(file=file,curves=len(rows),fitted=sum(bool(p["outline"].get("fair_segments")) for p in data["parts"]),
            seam_review=sum(moves[i]["maximum"]>.045 for i in moves.keys() & paths.keys()),
            seam_max=max((moves[i]["maximum"] for i in moves.keys() & paths.keys()),default=0),
            cp10=10*sum(r["points"] for r in rows)/sum(r["length_mm"] for r in rows),
            inflections=float(np.mean([r["inflections"] for r in rows])),
            peak=max(r["jump_per_mm"] for r in rows),mean_peak=float(np.mean([r["jump_per_mm"] for r in rows])),
            g1=sum(r["g1_breaks"] for r in rows),g2=sum(r["g2_breaks"] for r in rows),
            max_finite_jump=max(r["max_finite_jump"] for r in rows),
            border_mm=stats(np.array(distances)*PITCH),border_px=stats(distances),
            double_rate=len(duplicates)/len(rows),duplicates=duplicates,neighbours=neighbours,
            corners_mm=None if real else corners(paths.values()),tolerances=report.get("tolerances"),
            max_fit_mm=max([max(r["border_error_mm"]["maximum"],r["offset_error_mm"]["maximum"])
                            for i,r in log.items() if i in paths] or [0]),rows=rows)
        items[key] = plots
        print(name,key,{k:v for k,v in summary[key].items() if k not in ("rows","neighbours","duplicates","tolerances")},neighbours["gap_mm"])
    worst = []
    for score,i,pt in sorted(spots,reverse=True):
        if all(np.linalg.norm(np.subtract(pt,other[2]))>65 for other in worst):
            worst.append([score,i,pt])
        if len(worst)==10:
            break
    (OUT/f"{name}.json").write_text(json.dumps(summary,indent=2,allow_nan=False))
    return dict(summary=summary,plots=items,spots=worst,y0=y0)


def main():
    results = dict(tikka=study("tikka",source()),synthetic=study("synthetic",synthetic()))
    page = Path(__file__).with_name("smooth.html").read_text(encoding="utf8")
    (OUT/"index.html").write_text(page.replace("__RESULTS__",json.dumps(results,allow_nan=False)),encoding="utf8")


if __name__=="__main__":
    main()
