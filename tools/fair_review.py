"""Offline review. Never include designer geometry or the complete source raster."""
from collections import Counter
from zipfile import ZipFile,ZIP_DEFLATED
from pathlib import Path
import json

import cv2
import numpy as np

from tools.designer_review import source
from tools.rhino_style import OUT,STEP,inputs,compare
from tools.smooth_report import common_edges,pair_residual


def load(path):
    return json.loads(path.read_text())


def crop(image,index,spot,variants):
    x,y = np.rint(spot["point"]).astype(int)
    x0,y0 = x-68,y-68
    patch = cv2.getRectSubPix(image,(136,136),(float(x)-.5,float(y)-.5))
    cv2.imwrite(str(OUT/f"spot{index}.png"),patch)
    panels = []
    for label,paths in variants.items():
        i = spot["part"]
        if i not in paths:
            panels.append("<div>No corresponding part</div>")
            continue
        q,k,_ = paths[i]
        p = q/STEP*[1,-1]+[0,len(image)]
        j = int(np.argmin(np.linalg.norm(p-spot["point"],axis=1)))
        direction = 1
        if label=="current":
            j = spot["index"]
            ref = p[(j+2)%len(k)]-p[j-2]
        elif (p[(j+2)%len(k)]-p[j-2])@ref<0:
            direction = -1
        v = k[(j+direction*np.arange(-50,51))%len(k)]*direction
        pts = " ".join(f"{a:.1f},{b:.1f}" for a,b in p-[x0,y0])
        graph = " ".join(f"{a*1.36:.2f},{164-np.clip(b,-20,20):.2f}" for a,b in enumerate(v))
        panels.append(f"""<figure><b>{label}</b><svg viewBox="0 0 136 190">
        <svg width="136" height="136"><image href="spot{index}.png" width="136" height="136"/>
        <polygon points="{pts}" stroke="#008f85" stroke-width="1.1" fill="none"/>
        <circle cx="68" cy="68" r="7" stroke="#ed6500" stroke-width="1.3" fill="none"/></svg>
        <path d="M0 164 H136 M68 142 V186" stroke="#bec9cf" stroke-width=".6"/>
        <polyline points="{graph}" stroke="#13518a" stroke-width=".9" fill="none"/></svg></figure>""")
    return f'<h3>{index:02} · Part {spot["part"]} · {spot["location"]} · ({x}, {y})</h3><section>'+''.join(panels)+'</section>'


def main():
    image = source()
    files = inputs()
    for key in ("Balanced","Smooth","Snapped"):
        files[key] = OUT/(key+"_UNSCALED.3dm")
    rows,graphs,paths,summary = [],{}, {},{}
    for name,file in files.items():
        r,curves = compare(file)
        summary[name] = r
        name_link = "Designer" if name=="designer" else f'<a href="{file.name}">{name}</a>'
        if name=="graph":
            name_link += " / Exact"
        row = [name_link,r["curves"],round(r["cp10"],2),*[round(x,3) for x in r["inflections"]],
               int(r["median"][1]),round(r["join_peak_per_loop"]["mean"],3),
               round(r["join_peak_per_loop"]["maximum"],3),f'{r["within05"]} / {r["neighbours"]}',
               round(r["gaps_mm"]["p95"],4)]
        rows.append("<tr>"+"".join(f"<td>{v}</td>" for v in row)+"</tr>")
        if name=="designer":
            continue
        if name!="Snapped":
            graphs[name] = curves
        doc = load(file.with_suffix(".3dm.report.json"))
        paths[name] = {p["id"]:np.array((p["visible_outline"] if p["completed"] and "accepted" not in p["flags"]
                            else p["outline"])["points"])/STEP for p in doc["parts"]}
    common = common_edges(paths["graph"])
    for name in paths:
        summary[name]["shared"] = pair_residual(common,paths[name])
    graphs = {key:graphs[key] for key in ("current","graph","Balanced","Smooth")}
    locations = load(OUT/"locations.json")
    counts = Counter(r["location"] for r in locations)
    (OUT/"measurements.json").write_text(json.dumps(summary,indent=2))
    sections = ''.join(crop(image,index,spot,graphs) for index,spot in enumerate(locations[:20],1))
    page = """<!doctype html><meta charset="utf-8"><title>Filigree · Curve review</title>
    <style>body{max-width:1340px;margin:4%;font:16px/1.55 Segoe UI,Arial;color:#17353b;background:#f1f6f5}
    h1{font:38px Georgia}h3{margin:32px 0 10px}table{border-collapse:collapse;background:white;width:100%}
    td,th{padding:10px;text-align:right;border-bottom:1px solid #dae3e3}td:first-child,th:first-child{text-align:left}
    section{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}figure{background:white;margin:0;padding:10px}
    svg{display:block;width:100%}a,b{color:#006e64}p{max-width:96ch}article{overflow:auto}</style>
    <h1>Filigree · Curve review</h1>
    <p>Different-version designer reference in native mm. Tikka uses a nominal 0.03 mm/px and is unscaled. No physical accuracy claim. Current means e1fb584. Snapped means Balanced with optional sharing requested.</p>
    <article><table><tr><th>Rhino file</th><th>Loops</th><th>CP / 10 mm</th><th>0.01</th><th>0.02</th><th>0.05</th>
    <th>Median at 0.02</th><th>Mean peak Δκ</th><th>Max Δκ</th><th>≤0.05 / ≤1 mm</th><th>Gap P95</th></tr>"""+"".join(rows)+"""</table></article>
    <p>Counts are mean significant sign changes per loop at the three inverse-mm thresholds. Sample interval ≤0.03 mm, Gaussian σ 1.5 samples. Join jumps include corners. Pair distances use minimum boundary distance, including crossings.
    <a href="measurements.json">Loop and pair measurements</a> · <a href="locations.json">Every reversal</a> ·
    <a href="previous-shifts.json">Previous snap movements</a> · <a href="fairing.md">Methods and limits</a></p>
    <h2>Twenty largest reversals at 0.02/mm</h2><p>"""+", ".join(f"{key} {value}" for key,value in counts.items())+""".
    Orange marks the original event, teal the corresponding part. Signed curvature is aligned to the current traversal direction, ±50 samples around the nearest point, clipped at ±20/mm. Several events can occur in the same crop. Ranking uses local peak-to-peak curvature.</p>"""+sections
    (OUT/"index.html").write_text(page,encoding="utf8")
    with ZipFile(OUT.parent/"Filigree-fairing.zip","w",ZIP_DEFLATED) as z:
        for file in sorted(OUT.iterdir()):
            if file.suffix in (".html",".json",".3dm") or file.name.startswith("spot"):
                z.write(file,file.name)
        z.write("docs/fairing.md","fairing.md")
        if (OUT/"diff-stat.txt").exists():
            z.write(OUT/"diff-stat.txt","diff-stat.txt")


if __name__=="__main__":
    main()
