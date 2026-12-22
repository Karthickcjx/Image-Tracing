"""Build the local Tikka review from the supplied DXF, sidecar and PNG."""
from collections import Counter
from pathlib import Path
import json

import cv2
import numpy as np

from engine.part_export import export_parts
from engine.parts import Part,PartSet
from engine.smooth import stats
from engine.strokes import trace_shared
from tools.designer_review import source
from tools.dxf_quality import analyse
from tools.smooth import synthetic
from tools.smooth_report import corners,duplicate

OUT = Path("build/centreline")
FILES = Path.home()/"Downloads"


def generate():
    OUT.mkdir(exist_ok=True,parents=True)
    sidecar = FILES/"sapme.dxf.report.json"
    if not sidecar.exists():
        sidecar = OUT/"previous.3dm.report.json"
    d = json.loads(sidecar.read_bytes())
    base = PartSet([Part(**x) for x in d["parts"]],d["open_curves"],d["adjacency"],d["overlap"],d["report"])
    pitch = base.report["pitch"]
    im = source()
    assert len(im)*pitch==d["height_mm"]
    def save(name,data):
        return export_parts(OUT/name,data,d["height_mm"],source=d["scale_source"])
    save("previous.3dm",base)
    def double(data):
        return duplicate({p.id:np.asarray(p.displayed["points"])/pitch for p in data.parts},
                         im<128,base.report["stroke_px"])
    report = dict(pitch=pitch,previous_double=double(base),modes={})
    for mode in ("Balanced","Smooth","Exact"):
        data = trace_shared(im,pitch,mode,baseline=base)
        name = "shared" if mode=="Balanced" else mode.lower()
        r = data.report
        edges = r["edges_fitted"]
        joins = [j for n in r["nodes"] for j in n["joins"] if j["g1_expected"]]
        if mode=="Balanced":
            for ext in (".3dm",".svg"):
                save(name+ext,data)
        metrics,_ = analyse(save(name+".dxf",data))
        sample = trace_shared(synthetic(),.03,mode)
        shifts = np.concatenate([np.linalg.norm(np.array(e["estimate_px"])-e["skeleton_px"],axis=1) for e in edges])
        entry = dict(entities=metrics["entities"],bytes=metrics["bytes"],vertices=metrics["vertices"],
                     per10=metrics["per10"],means=metrics["means"],medians=metrics["medians"],
                     shared_percent=metrics["shared_percent"],crossings=len(metrics["crossing_pairs"]),
                     roughness_mm=metrics["roughness_mm"],double=double(data),
                     corner_mm=corners([np.array(p.displayed["points"])/.03 for p in sample.parts]),
                     edges=len(edges),shared_edges=sum(len(e["owners"])>1 for e in edges),
                     shift_px=stats(shifts),refined=int((shifts>1e-9).sum()),tolerances=r["tolerances"],
                     max_bound_mm=max(e["deviation_mm"] for e in edges),node_contacts=len(r["node_contacts"]),
                     g1_pairs=len(joins),jump_per_mm=stats([j["jump_per_mm"] for j in joins]),
                     max_gap=max(n["gap_mm"] for n in r["nodes"]),
                     max_overlap=max(j["overlap_mm"] for n in r["nodes"] for j in n["joins"]),
                     issues=Counter(i["reason"] for i in r["join_issues"]))
        print(mode,entry["means"],entry["issues"],entry["corner_mm"],flush=True)
        report["modes"][mode] = entry
        (OUT/"measurements.json").write_text(json.dumps(report,indent=2))
        (OUT/(name+".metrics.json")).write_text(json.dumps(metrics,indent=2))


def page():
    report = json.loads((OUT/"measurements.json").read_bytes())
    pitch = report["pitch"]
    im = source()
    old,before = analyse(FILES/"sapme.dxf")
    new,after = analyse(OUT/"shared.dxf")
    designer = json.loads(Path("docs/dxf_quality_baseline.json").read_bytes())["South Trousseau File Tikka.3dm"]
    assert len(before)==len(after)==148
    html = ["""<!doctype html><meta charset="utf-8"><title>Tikka · Shared centreline</title>
<style>body{margin:40px auto;max-width:1120px;background:#f7f6f1;color:#18292c;font:16px/1.5 Segoe UI,sans-serif}
h1,h2{font-family:Georgia;font-weight:normal}h1{font-size:44px;margin-bottom:4px}a{color:#086969;margin-right:18px}
table{width:100%;text-align:right;border-collapse:collapse;background:white;font-variant-numeric:tabular-nums}
td,th{padding:9px;border-bottom:1px solid #ddd}th:first-child,td:first-child{text-align:left}
section{display:grid;grid-template-columns:1fr 1fr;gap:18px}figure{margin:0;background:white;padding:12px}
svg{width:100%;display:block}figcaption{font-weight:600}small{color:#485861}article{margin-bottom:32px}</style>
<small>FILIGREE &nbsp; / &nbsp; OFFLINE CAD REVIEW</small>
<h1>Tikka · Shared centreline</h1>
<p>Visual review and self-referenced measurements only. The Rhino design is a different version.
No aligned hand trace is available for real-drawing accuracy.</p>
<p><a href="previous.3dm">Previous Rhino</a><a href="shared.3dm">Balanced Rhino</a>
<a href="shared.dxf">Balanced DXF</a><a href="shared.svg">SVG</a>
<a href="smooth.dxf">Smooth DXF</a><a href="exact.dxf">Exact DXF</a>
<a href="measurements.json">Measurements</a></p>
<h2>Self-referenced · full drawing</h2>
<table><tr><th>Drawing</th><th>Bytes</th><th>Controls</th><th>Per 10 mm</th>
<th>Mean flips at .01 / .02 / .05</th><th>Within .02 mm</th><th>Crossing pairs</th></tr>"""]
    for name,m in [("Previous",old),*report["modes"].items(),("Rhino style",designer)]:
        means = " / ".join(f"{v:.2f}" for v in m["means"])
        crossings = m.get("crossings",len(m.get("crossing_pairs",[])))
        html.append(f'<tr><td>{name}</td><td>{m["bytes"]:,}</td><td>{m["vertices"]:,}</td>'
                    f'<td>{m["per10"]:.1f}</td><td>{means}</td><td>{m["shared_percent"]:.1f}%</td><td>{crossings}</td></tr>')
    html.append(f"""</table><p>50 mm two-point scale · {pitch:.8f} mm/px. Counts include open details.
    Crossing pairs include junction contacts. Proximity counts coincident copies required for closed CAD parts.
    The designer row uses original model units. Control counts include analytic conic equivalents.</p>
    <p>Previous DXF {old['entities']}<br>Balanced DXF {new['entities']}</p>
    <h2>Fit bounds and synthetic checks</h2><table><tr><th>Preset</th><th>Tikka bound / allowance (mm)</th>
    <th>Double candidates</th><th>Synthetic corner max (mm)</th></tr>""")
    for mode,row in report["modes"].items():
        html.append(f'<tr><td>{mode}</td><td>{row["max_bound_mm"]:.5f} / {row["tolerances"]["smoothing_mm"]:.5f}</td>'
                    f'<td>{len(row["double"])}</td><td>{row["corner_mm"]["maximum"]:.5f}</td></tr>')
    html.append("""</table><p>Bounds apply to the estimated centreline. Synthetic values use six known corners
    at 0.03 mm/px. The independent verification level is 0.045 mm.</p>
    <h2>Decision · keep on the feature branch</h2>
    <p>Balanced closes the 148 loops and passes the deviation check. Its mean still exceeds twice
    the Rhino style value. Smooth approaches that target but exceeds the independent limit on
    some edges. Exact preserves more noise and misses the corner target. See the located flags below.</p>
    <p>Every shared span is fitted once. Repeated CAD entities use that same geometry.
    Balanced has 32 node contacts and three possible occluding pairs. High curvature jumps
    remain even with aligned tangents. These require visual review.</p>
    <h2>Visual review · matched crops</h2>
    <p>Same image, position and zoom in each pair. Signed curvature below each crop uses 600 equal
    arc-length samples per loop and a five-point moving average. Horizontal axis spans the whole loop.
    Vertical axis clips at ±10/mm. Graph starts are aligned to the nearest matching point.</p>""")
    for n,(x,y) in enumerate([(666,535),(666,1060),(530,1570),(790,1810),(520,2050),(401,2190),(658,2460)]):
        idx = min(range(len(before)),key=lambda i:np.linalg.norm(before[i][0]/pitch-[x,len(im)-y],axis=1).min())
        a,b = before[idx][0],after[idx][0]
        assert np.linalg.norm(a.mean(0)-b.mean(0))<.2
        offset = np.linalg.norm(b-a[0],axis=1).argmin()
        backwards = (a[2]-a[-2])@(b[(offset+2)%600]-b[offset-2])<0
        image = f"crop{n}.png"
        cv2.imwrite(str(OUT/image),im[y-90:y+90,x-132:x+132])
        html.append(f'<article><h2>Loop {idx+1} · {x}, {y} px</h2><section>')
        for title,series,m,color in [("Previous",before,old,"#bc402c"),("Balanced",after,new,"#00796c")]:
            q,k = series[idx]
            if series is after:
                k = np.roll(k,-offset)
                if backwards:
                    k = -np.roll(k[::-1],1)
            p = q/pitch*[1,-1]+[132-x,len(im)+90-y]
            coords = " ".join(f"{u:.3f},{v:.3f}" for u,v in p)
            graph = " ".join(f"{i},{50-5*v:.2f}" for i,v in enumerate(np.clip(k,-10,10)))
            html.append(f"""<figure><figcaption>{title} · {m['inflections'][idx][1]} sign changes</figcaption>
            <svg viewBox="0 0 264 180"><image href="{image}" width="264" height="180" opacity=".46"/>
            <polygon points="{coords}" fill="none" stroke="{color}" stroke-width=".9"/></svg>
            <svg viewBox="0 0 600 100"><path d="M0 50H600" stroke="#abb"/>
            <polyline points="{graph}" fill="none" stroke="{color}" stroke-width="1.6"/></svg></figure>""")
        html.append("</section></article>")
    html.append("<h2>Review flags</h2><p>Negative IDs indicate open details. Locations are in source pixels.</p>")
    for name,stem in (("Balanced","shared"),("Smooth","smooth"),("Exact","exact")):
        data = json.loads((OUT/(stem+".dxf.report.json")).read_bytes())["report"]
        issues = data["join_issues"]
        html.append(f'<details><summary>{name} · {len(issues)} events</summary><table>'
                    '<tr><th>Check</th><th>Position (px)</th><th>Parts or edge</th></tr>')
        for item in issues:
            x,y = item["point_px"]
            label = item["reason"]+(" (resolved)" if item.get("resolved") else "")
            ids = item.get("parts",item.get("edge",item.get("part",item.get("pair",""))))
            html.append(f'<tr><td>{label}</td><td>{x:.1f}, {y:.1f}</td><td>{ids}</td></tr>')
        html.append("</table></details>")
    (OUT/"index.html").write_text("".join(html),encoding="utf8")


if __name__=="__main__":
    generate()
    page()
