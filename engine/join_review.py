"""Inspect the canonical geometry before flattening for display."""
import numpy as np
import shapely as sh

from .geometry import _tangent,arc_parameters
from .strokes import resolve,reverse,sample_loop


def endpoint(edge,end):
    s = edge["segments"][-1 if end else 0]
    if end:
        s = reverse([s])[0]
    p = np.asarray(s["points"])
    tangent = _tangent(s,0)
    k = 0.
    if s["type"]=="arc":
        _,radius,_,sweep = arc_parameters(p)
        k = np.sign(sweep)/radius
    if len(p)==4:
        v = p[1]-p[0]
        k = 2*(v[0]*(p[2]-p[1])[1]-v[1]*(p[2]-p[1])[0])/max(1e-12,3*np.linalg.norm(v)**3)
    return p[0],tangent,float(k)


def inspect(result):
    r = result.report
    edges = r["edges_fitted"]
    pitch = r["pitch"]
    issues = r["join_issues"]
    def flag(reason,point,**details):
        issues.append(dict(reason=reason,point_px=(point/pitch).tolist(),**details))

    paths = []
    for part in result.parts:
        refs = part.displayed.get("edge_ids",[])
        p = np.array(part.displayed["points"])
        if not refs or not np.array_equal(sample_loop(resolve(edges,refs)),p):
            flag("Shared geometry changed",p[0],part=part.id)
        seq = resolve(edges,refs)
        for prev,s in zip(seq[-1:]+seq[:-1],seq):
            if "points" in s and prev["points"][-1]!=s["points"][0]:
                flag("Open loop",p[0],part=part.id)
        paths.append(sh.LineString(np.vstack([p,p[0]])))
    ids = [p.id for p in result.parts]
    for i,detail in enumerate(result.open_curves):
        ids.append(-1-i)
        paths.append(sh.LineString(detail["points"]))
    tree = sh.STRtree(paths)
    overlaps = {frozenset(pair) for pair in result.overlap}
    r["node_contacts"] = []
    for i,path in enumerate(paths):
        for j in sorted(tree.query(path,predicate="crosses")):
            if j<=i:
                continue
            pair = [ids[i],ids[j]]
            pts = sh.get_coordinates(path.intersection(paths[j]))
            if j<len(result.parts):
                common = [np.array(n["point_px"])*pitch for n in r["nodes"]
                          if set(pair)<=set(owner for idx,_ in n["ends"] for owner in edges[idx-1]["owners"])]
                if common:
                    pts = pts[np.min(np.linalg.norm(pts[:,None]-common,axis=2),axis=1)>1e-8]
                    if not len(pts):
                        r["node_contacts"].append(pair)
                        continue
            point = pts[0]
            flag("Possible occlusion" if frozenset(pair) in overlaps else "Crossing",point,parts=pair)

    for node in r["nodes"]:
        ends = [endpoint(edges[i-1],side) for i,side in node["ends"]]
        point = np.array(node["point_px"])*pitch
        node["gap_mm"] = float(max(np.linalg.norm(p-point) for p,_,_ in ends))
        if node["gap_mm"]>0:
            flag("Junction gap",point)
        node["joins"] = []
        for i,(_,a,k) in enumerate(ends):
            for j,(_,b,h) in enumerate(ends[:i]):
                pair = [node["ends"][i],node["ends"][j]]
                aligned = pair in node["pairs"]
                angle = float(np.rad2deg(np.arccos(np.clip(-a@b,-1,1))))
                node["joins"].append(dict(pair=pair,g1_expected=aligned,angle_deg=angle,jump_per_mm=abs(k+h)))
                if aligned and angle>.01:
                    flag("G1 mismatch",point,pair=pair)
                if aligned and abs(k+h)>1:
                    flag("Curvature jump above 1/mm",point,pair=pair)
                strokes = [edges[idx-1]["segments"] for idx,_ in pair]
                lines = [sh.LineString(np.vstack([sample_loop(s),s[-1]["points"][-1]])) for s in strokes]
                overlap = lines[0].intersection(lines[1]).length if pair[0][0]!=pair[1][0] else 0.
                node["joins"][-1]["overlap_mm"] = overlap
                if overlap>0:
                    flag("Coincident distinct strokes",point,pair=pair)


def summary(result):
    issues = [i for i in result.report.get("join_issues",[]) if not i.get("resolved")]
    note = ""
    if result.report.get("mode")=="Complete components":
        count = sum(bool(p.displayed.get("component_fit")) for p in result.parts)
        pending = sum(p.suggestion for p in result.parts)
        note = (f"\n{count} inferred outlines included. {pending} previews excluded until accepted."
                f"\nDetail threshold {result.report['min_area']:.4g} mm².")
    if not issues:
        return note
    issues = sorted(issues,key=lambda i: i["reason"].startswith(("Curvature","Verification")))
    rows = [f"{x['reason']} at {x['point_px'][0]:.0f}, {x['point_px'][1]:.0f} px" for x in issues[:3]]
    return note+f"\n{len(issues)} checks to review\n"+"\n".join(rows)
