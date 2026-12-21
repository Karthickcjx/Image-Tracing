"""Read-only Rhino region comparison. All matching takes place in PNG edge coordinates."""
import argparse
import base64
import csv
import html
import json
from pathlib import Path

import cv2
import numpy as np
import rhino3dm as rh
import shapely as sh
from scipy.optimize import linear_sum_assignment

from engine.parts import TYPES, segment

UNITS = {"Millimeters":1., "Centimeters":10., "Meters":1000., "Inches":25.4, "Feet":304.8}


def sample(curve,scale):
    if curve.IsPolyline():
        pts = list(curve.TryGetPolyline()[1])
    else:
        pts = []
        for j in range(curve.SpanCount):
            span = curve.SpanDomain(j)
            pts.extend(curve.PointAt(v) for v in np.linspace(span.T0,span.T1,96,endpoint=False))
        pts.append(curve.PointAtEnd)
    return [[p.X*scale,p.Y*scale] for p in pts]


def read_model(path,layers=(),labels=None,objects=()):
    model = rh.File3dm.Read(str(path))
    if not model:
        raise ValueError("Could not read Rhino document.")
    factor = UNITS.get(model.Settings.ModelUnitSystem.name)
    if factor is None:
        raise ValueError("Unsupported Rhino units. Use mm, cm, m, inches or feet.")
    rows,shapes = [],{}
    names = {l.FullPath for l in model.Layers}
    if set(layers)-names:
        raise ValueError(f"Unknown trace layer. Available paths: {sorted(names)}")
    manual = {}
    if labels:
        with Path(labels).open(encoding="utf-8-sig",newline="") as stream:
            for row in csv.DictReader(stream):
                key = int(row["part_id"])
                if key in manual:
                    raise ValueError(f"Duplicate label for {key}")
                manual[key] = row["type"].strip()
    for i,obj in enumerate(model.Objects):
        c = obj.Geometry
        if not isinstance(c,rh.Curve) or (objects and i not in objects):
            continue
        layer = model.Layers[obj.Attributes.LayerIndex]
        if layers and layer.FullPath not in layers:
            continue
        xy = sample(c,factor)
        label = layer.Name.lower().replace(" ","_")
        geom = sh.Polygon(xy) if c.IsClosed else sh.LineString(xy)
        if geom.is_empty or not geom.is_valid or geom.length==0:
            raise ValueError(f"Invalid XY curve {i}. Repair the trace or select other layers.")
        if c.IsClosed:
            shapes[i] = geom
        rows.append(dict(id=i,layer=layer.FullPath,closed=c.IsClosed,points_mm=xy,
                         type=manual.get(i,label if label in TYPES else None),
                         area_mm2=geom.area if c.IsClosed else None,length_mm=geom.length,
                         centroid_mm=list(geom.centroid.coords[0]),parent_id=None))
    if set(objects)-{x["id"] for x in rows}:
        raise ValueError("Requested objects missing from selected curve layers.")
    if not shapes:
        raise ValueError("No closed reference curves on selected layers.")
    if set(manual)-{x["id"] for x in rows}:
        raise ValueError("Label CSV refers to unknown or excluded curves.")
    for row in rows:
        if row["closed"]:
            p = shapes[row["id"]]
            row["parent_id"] = min((j for j,q in shapes.items() if q.area>p.area and q.covers(p)),
                                   key=lambda j:(shapes[j].area,j),default=None)
    return model,factor,rows


def plane_pairs(model,scale,image_name,size):
    """Use a uniquely identified, full-frame XY picture with ordinary UV orientation."""
    planes = []
    for i,obj in enumerate(model.Objects):
        g = obj.Geometry
        if isinstance(g,rh.Brep) and len(g.Faces)==1 and len(g.Vertices)==4:
            face = g.Faces[0]
        elif isinstance(g,rh.Surface):
            face = g
        else:
            continue
        attrs = obj.Attributes
        name = attrs.Name or ""
        if 0<=attrs.MaterialIndex<len(model.Materials):
            tex = model.Materials[attrs.MaterialIndex].GetBitmapTexture()
            if tex and tex.FileName:
                name = tex.FileName
        if name.replace(chr(92),"/").split("/")[-1].casefold()!=image_name.casefold():
            continue
        u,v = face.Domain(0),face.Domain(1)
        corners = [face.PointAt(x,y) for x,y in ((u.T0,v.T1),(u.T1,v.T1),(u.T1,v.T0),(u.T0,v.T0))]
        if np.ptp([p.Z for p in corners])>1e-6:
            raise ValueError("Tilted picture plane requires manual controls.")
        w,h = size
        pairs = [[p.X*scale,p.Y*scale,x,y] for p,(x,y) in
                 zip(corners,[(0,0),(w,0),(w,h),(0,h)])]
        planes.append((i,pairs))
    if len(planes)!=1:
        raise ValueError("No unique picture plane matching this PNG. Supply 3 or 4 --pair X Y U V controls.")
    return planes[0]


def register(pairs,method="manual"):
    a = np.asarray(pairs,float)
    if a.shape not in ((3,4),(4,4)) or not np.isfinite(a).all():
        raise ValueError("Use 3 or 4 finite control pairs.")
    if any(len(np.unique(z,axis=0))!=len(a) for z in (a[:,:2],a[:,2:])):
        raise ValueError("Use distinct landmarks on both sides.")
    source = a[:,0]-1j*a[:,1]
    dest = a[:,2]+1j*a[:,3]
    ratio = (dest[1]-dest[0])/(source[1]-source[0])
    offset = dest[0]-ratio*source[0]
    mm = float(1/abs(ratio))
    error = np.abs(source*ratio+offset-dest)
    worst = float(max(error[2:]))
    return dict(method=method,mm_per_px=mm,rotation_degrees=float(np.angle(ratio,deg=True)),
        matrix=[[ratio.real,ratio.imag,offset.real],[ratio.imag,-ratio.real,offset.imag]],
        controls=[dict(pair=p.tolist(),role="fit" if i<2 else "check",px=float(e),mm=float(e*mm))
                  for i,(p,e) in enumerate(zip(a,error))],
        check_max_px=worst,check_max_mm=worst*mm,
        status="registration unreliable" if worst>1 else "registration checks passed")


def project(xy,reg):
    return np.c_[xy,np.ones(len(xy))]@np.array(reg["matrix"]).T


def stats(errors,pitch):
    px = dict(mean=float(np.mean(errors)),p95=float(np.percentile(errors,95)),maximum=float(max(errors)))
    return dict(px=px,mm={k:v*pitch for k,v in px.items()})


def boundary(a,b,pitch):
    """Uniform arc-length sampling on each line component against continuous segments."""
    def one(src,dst):
        values = []
        for line in sh.get_parts(src):
            if line.length>0:
                n = max(2,int(np.ceil(line.length/.25))+1)
                values.extend(sh.distance(sh.line_interpolate_point(line,np.linspace(0,line.length,n)),dst))
        return values
    if a.is_empty or b.is_empty or not a.length or not b.length:
        return None
    ab,ba = one(a,b),one(b,a)
    return dict(trace_to_parts=stats(ab,pitch),parts_to_trace=stats(ba,pitch),
                pooled=stats(ab+ba,pitch))


def compare(ref,pred,pitch,labels=None,types=None,exclusions=None):
    """Prioritize eligible pair count, then total IoU. Sorted IDs give stable tie order."""
    ri,pi = sorted(ref),sorted(pred)
    overlap = np.zeros((len(ri),len(pi)))
    for i,r in enumerate(ri):
        for j,p in enumerate(pi):
            overlap[i,j] = ref[r].intersection(pred[p]).area
    ra = np.array([ref[k].area for k in ri])[:,None]
    pa = np.array([pred[k].area for k in pi])[None,:]
    iou = overlap/(ra+pa-overlap)
    quality = np.where(iou>=.50,1+min(len(ri),len(pi))+iou,0)
    matches = []
    for i,j in zip(*linear_sum_assignment(-quality)):
        if not quality[i,j]:
            continue
        r,p = ri[i],pi[j]
        a,b = ref[r].boundary,pred[p].boundary
        if exclusions and r in exclusions:
            a,b = a.difference(exclusions[r]),b.difference(exclusions[r])
        label = (labels or {}).get(r)
        predicted = (types or {}).get(p)
        matches.append(dict(reference=r,part=p,iou=float(iou[i,j]),expected=label,predicted=predicted,
                            correct=label==predicted if label else None,visible=boundary(a,b,pitch)))
    # A candidate covers a majority of two different non-nested objects.
    def multiples(ids,polys,others,coverage):
        result = []
        for k,key in enumerate(others):
            hits = [ids[i] for i in np.flatnonzero(coverage[:,k]>=.5)]
            distinct = [a for a in hits if any(a!=b and not polys[a].covers(polys[b])
                        and not polys[b].covers(polys[a]) for b in hits)]
            if distinct:
                result.append(dict(id=key,covers=distinct))
        return result
    scored = [m["correct"] for m in matches if m["correct"] is not None]
    return dict(reference_count=len(ri),part_count=len(pi),matches=matches,
                recall=len(matches)/len(ri) if ri else None,precision=len(matches)/len(pi) if pi else None,
                unmatched_reference=sorted(set(ri)-{m["reference"] for m in matches}),
                unmatched_parts=sorted(set(pi)-{m["part"] for m in matches}),
                merged=multiples(ri,ref,pi,overlap/ra),split=multiples(pi,pred,ri,(overlap/pa).T),
                classification=dict(scored=len(scored),correct=sum(scored),accuracy=sum(scored)/len(scored))
                    if scored else "Skipped. No matched reference labels supplied.")


def run(path,image_path,*,layers=(),objects=(),pairs=None,roi=None,labels=None,
        behind=(),cross_version=False,source_pitch=None,synthetic=False):
    image = cv2.imread(str(image_path),cv2.IMREAD_GRAYSCALE)
    if image is None:
        raise ValueError("Cannot read input image.")
    h,w = image.shape
    model,factor,rows = read_model(path,layers,labels,objects)
    method = "manual"
    if not pairs:
        index,pairs = plane_pairs(model,factor,image_path.name,(w,h))
        method = f"UV corners of picture plane {index}"
    reg = register(pairs,method)
    pitch = reg["mm_per_px"]
    window = sh.Polygon(roi) if roi is not None else sh.box(0,0,w,h)
    if not window.is_valid or window.area<=0:
        raise ValueError("Invalid region polygon.")
    region = [r for r in rows if r["closed"]]
    refs = {r["id"]:sh.Polygon(project(r["points_mm"],reg)) for r in region}
    refs = {i:p for i,p in refs.items() if window.covers(p.centroid)}
    if not refs:
        raise ValueError("No registered closed curves centred inside this region.")
    result = segment(image,source_pitch or pitch)
    pred = {p.id:sh.Polygon(np.array(p.visible_outline["points"])/(source_pitch or pitch))
            for p in result.parts}
    pred = {i:p for i,p in pred.items() if window.covers(p.centroid)}
    exclusions = {}
    for back,front in behind:
        if back==front or back not in refs or front not in refs:
            raise ValueError("Each --behind pair must identify distinct closed reference curves in the ROI.")
        exclusions[back] = exclusions.get(back,sh.Polygon()).union(refs[front])
    result_data = compare(refs,pred,pitch,{r["id"]:r["type"] for r in rows},
                          {p.id:p.type for p in result.parts},exclusions)
    cross_version = cross_version or path.stem.replace("_"," ").lower()=="south trousseau file tikka"
    eligible = not cross_version and not synthetic and reg["check_max_px"]<=1
    reference = ("Cross-version diagnostic only. No hand-traced accuracy for this PNG." if cross_version
                 else "Synthetic control" if synthetic else "Hand-traced region")
    data = dict(reference=reference,registration=reg,eligible_for_hand_accuracy=eligible,
                physical_error_mm=None,source=path.name,image=image_path.name,
                image_size=[w,h],roi=list(window.exterior.coords),behind=behind,
                segmentation_pitch=source_pitch or pitch,curves=rows,
                predictions=[dict(id=i,points_px=list(p.exterior.coords)) for i,p in pred.items()],
                distance_reference="Observed cell vs registered trace in pixels and reference-plane mm. "
                "No completion bridges. Closed trace assumed visible except declared occlusions.",
                **result_data)
    return data


def page(data,image_path):
    reg = data["registration"]
    coords = lambda q:" ".join(f"{x:.4f},{y:.4f}" for x,y in q)
    x,y,X,Y = sh.Polygon(data["roi"]).bounds
    w,h = data["image_size"]
    bg = base64.b64encode(image_path.read_bytes()).decode()
    svg = [f'<svg viewBox="{x-18} {y-18} {X-x+36} {Y-y+36}"><image width="{w}" height="{h}" '
           f'opacity=".22" href="data:image/png;base64,{bg}"/>']
    for row in data["curves"]:
        xy = project(row["points_mm"],reg)
        svg.append(f'<polyline id="r{row["id"]}" stroke="#2063af" points="{coords(xy)}">'
                   f'<title>Rhino {row["id"]}</title></polyline>')
    for row in data["predictions"]:
        svg.append(f'<polyline id="p{row["id"]}" stroke="#c14018" points="{coords(row["points_px"])}">'
                   f'<title>Parts {row["id"]}</title></polyline>')
    svg.append("</svg>")
    rows = []
    for m in data["matches"]:
        d = m["visible"]
        values = "".join(f'<td>{d["pooled"][unit][key]:.4f}</td>' if d else "<td>—</td>"
                         for unit in ("px","mm") for key in ("mean","p95","maximum"))
        rows.append(f'<tr data-ref="{m["reference"]}" data-part="{m["part"]}"><td>{m["reference"]}</td>'
                    f'<td>{m["part"]}</td><td>{m["iou"]:.3f}</td>{values}'
                    f'<td>{html.escape(str(m["expected"] or "—"))} / {html.escape(m["predicted"])}</td></tr>')
    summary = html.escape(json.dumps({k:data[k] for k in ("unmatched_reference","unmatched_parts",
        "merged","split","classification")},indent=2))
    controls = "".join(f'<li>{c["role"]} · {c["pair"]} · {c["px"]:.3f} px / {c["mm"]:.4f} mm</li>'
                       for c in reg["controls"])
    rate = lambda x:"n/a" if x is None else f"{x:.1%}"
    return f"""<!doctype html><meta charset="utf-8"><title>Filigree · Region comparison</title>
<style>body{{font:15px/1.5 Segoe UI,sans-serif;color:#17353c;background:#f1f5f5;max-width:1160px;margin:auto;padding:22px}}
section,header{{background:white;border-radius:12px;padding:16px 24px;margin-bottom:16px;overflow:auto}}
strong{{color:#9e3418}}h1,h2{{margin:0 0 8px}}svg{{width:100%;max-height:64vh}}
polyline{{stroke-width:1.8;vector-effect:non-scaling-stroke;fill:none}}polyline.active{{stroke-width:5}}
td,th{{text-align:right;padding:7px;border-bottom:1px solid #dae4e4}}table{{width:100%;border-collapse:collapse}}
tbody tr:hover{{background:#e4f4ed}}pre{{white-space:pre-wrap}}</style>
<header><h1>Filigree · Region comparison</h1><strong>{data["reference"]} {reg["status"].upper()}</strong>
<p>Largest withheld landmark residual against PNG controls &nbsp; {reg["check_max_px"]:.3f} px /
{reg["check_max_mm"]:.4f} reference mm. Physical accuracy unknown.</p>
<details><summary>{reg['method']} · two fit landmarks, {len(reg['controls'])-2} withheld</summary>
<ul>{controls}</ul></details></header>
<section><b style="color:#2063af">Rhino · {data['reference_count']} closed</b> &nbsp; &nbsp;
<b style="color:#c14018">Parts · {data['part_count']} closed</b> &nbsp; &nbsp; Hover a match to highlight both outlines.
{''.join(svg)}</section>
<section><h2>{len(rows)} matches · Recall {rate(data['recall'])} · Precision {rate(data['precision'])}</h2>
<p>{data["distance_reference"]} Bidirectional samples pooled. IoU threshold 0.50.</p>
<table><thead><tr><th>Rhino</th><th>Part</th><th>IoU</th><th>Mean px</th><th>P95 px</th><th>Max px</th>
<th>Mean mm</th><th>P95 mm</th><th>Max mm</th><th>Label / Output</th></tr></thead><tbody>{''.join(rows)}</tbody></table>
<pre>{summary}</pre></section><script>
for(const row of document.querySelectorAll('tbody tr')){{
for(const event of ['mouseenter','mouseleave'])row.addEventListener(event,()=>{{
for(const id of ['r'+row.dataset.ref,'p'+row.dataset.part])document.getElementById(id).classList.toggle('active',event==='mouseenter')
}})}}</script>"""


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("model",type=Path)
    cli.add_argument("png",type=Path)
    cli.add_argument("--layer",dest="layers",action="append",default=[])
    cli.add_argument("--objects",nargs="+",type=int,default=[])
    cli.add_argument("--pair",dest="pairs",action="append",nargs=4,type=float,metavar=("X_MM","Y_MM","U_PX","V_PX"))
    cli.add_argument("--roi",nargs="+",type=float,help="PNG polygon x1 y1 x2 y2 x3 y3 ...")
    cli.add_argument("--behind",action="append",nargs=2,type=int,default=[],metavar=("BACK_ID","FRONT_ID"))
    cli.add_argument("--labels",type=Path)
    cli.add_argument("--cross-version",action="store_true")
    cli.add_argument("--source-pitch",type=float,help="Fixed segmentation mm/px independent of registration")
    args = vars(cli.parse_args())
    path,image = args.pop("model"),args.pop("png")
    if args["roi"]:
        if len(args["roi"])<6 or len(args["roi"])%2:
            cli.error("Provide at least three pairs of ROI coordinates.")
        args["roi"] = np.reshape(args["roi"],(-1,2))
    try:
        data = run(path,image,**args)
    except ValueError as exc:
        cli.error(str(exc))
    out = Path("build/groundtruth")
    out.mkdir(parents=True,exist_ok=True)
    report = page(data,image)
    Path("docs/groundtruth.json").write_text(json.dumps(data,allow_nan=False),encoding="utf8")
    (out/"index.html").write_text(report,encoding="utf8")
    print(data["reference"],data["registration"]["status"],data["registration"]["check_max_px"])
    print({k:data[k] for k in ("reference_count","part_count","recall","precision","merged","split",
                               "unmatched_reference","unmatched_parts","classification")})


if __name__=="__main__":
    main()
