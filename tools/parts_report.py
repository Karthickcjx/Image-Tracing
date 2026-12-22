"""Build a self-contained review plate and check each CAD round trip."""
from collections import Counter
from pathlib import Path
import base64
import json
import argparse
import cv2
import numpy as np
from shapely import Polygon

from engine.parts import TYPES, descriptors, classify, segment
from engine.part_export import export_parts

OUT = Path("build/parts")
PITCH = .03
PALETTE = dict(zip(TYPES,["#1b797e","#ca5c28","#8759af","#ae3366","#3474c6","#6f4e37",
                           "#068142","#bf8725","#0075a1","#5953c9","#636c79"]))


def reference():
    data = json.loads(Path("docs/reference_tikka_parts.json").read_text())
    labels = Counter()
    median = data["summary"]["median_area_mm2"]
    for item in data["curves"]:
        if item["closed"]:
            p = Polygon(item["points"]).buffer(0)
            if p.geom_type=="Polygon" and p.area>1e-8:
                labels[classify(dict(descriptors(p),relative_size=p.area/median))[0]] += 1
            else:
                labels["other"] += 1
    return data["summary"],labels


def coords(xy):
    return " ".join(f"{x/PITCH:.2f},{y/PITCH:.2f}" for x,y in xy)


def run(path,acknowledge_unscaled=False):
    OUT.mkdir(exist_ok=True,parents=True)
    image = cv2.imread(str(path),0)
    h,w = image.shape
    result = segment(image,PITCH)
    result.report.update(source=path.name,scale="Nominal only",pixel_truth=None)
    links = "Preview only. Use Scale before CAD export or explicitly acknowledge unscaled output."
    if acknowledge_unscaled:
        for fmt in ["svg","3dm","dxf"]:
            export_parts(OUT/("tikka."+fmt),result,h*PITCH,
                         source=dict(method="Unscaled",acknowledged=True))
        links = "UNSCALED · arbitrary units · " + " · ".join(
            f'<a href="tikka_UNSCALED.{ext}">{ext}</a>' for ext in ("3dm","dxf","svg","svg.report.json"))
    from tools.parts_checks import write_report
    checks = write_report(image,result,PITCH,OUT)
    ref,types = reference()
    parts = result.parts
    counts = Counter(p.type for p in parts)
    plain = Counter(classify(p.descriptors)[0] for p in parts)
    diff = {k:plain[k]-types[k] for k in TYPES}
    review = sorted(parts,key=lambda p:(p.confidence,p.id))[:20]
    info = dict(closed=len(parts),open=len(result.open_curves),types=counts,
        inferred=sum(p.completed for p in parts),low=sum(bool(p.review) for p in parts),
        reference=ref,reference_rules=types,png_rules=plain,rule_difference=diff,
        review=[dict(id=p.id,name=p.name,score=p.confidence,flags=p.review+p.flags) for p in review],
        scale="Nominal .03 mm/px",physical=None,pixel_truth=None)
    print({k:v for k,v in info.items() if k!="review"})
    Path("docs/parts_review.json").write_text(json.dumps(info,indent=2,allow_nan=False),encoding="utf8")
    rows = "".join(f'<tr><td><i style="background:{PALETTE[k]}"></i>{k}</td><td>{counts[k]}</td>'
                   f'<td>{plain[k]}</td><td>{types[k]}</td><td>{diff[k]:+}</td></tr>' for k in TYPES)
    buttons = "".join(f'<button onclick="focusPart({p.id})"><b>{p.id}</b> {p.name}'
                      f'<span>{p.confidence:.0%}</span></button>' for p in review)
    shapes,labels = [],[]
    for p in sorted(parts,key=lambda p:p.z_order):
        color = PALETTE[p.type]
        x,y = Polygon(p.visible_outline["points"]).representative_point().coords[0]
        shapes.append(f'<g id="p{p.id}" onclick="focusPart({p.id})"><title>{p.name} · {p.confidence:.0%}'
            f' · {", ".join(p.review+p.flags)}</title><polygon fill="{color}" stroke="{color}" '
            f'points="{coords(p.displayed["points"])}"/></g>')
        labels.append(f'<text x="{x/PITCH:.1f}" y="{y/PITCH:.1f}" fill="'
                      f'{"#b71938" if p.review else "#112934"}">{p.id}</text>')
    details = "".join(f'<polyline stroke="{"#ae5c00" if e.get("review") else "#4b288d"}" points="{coords(e["points"])}"/>'
                      for e in result.open_curves)
    bridges = "".join(f'<polyline stroke-dasharray="10 6" stroke="#ff8500" points="{coords(p.inferred)}"/>'
                      for p in parts if p.completed)
    bg = base64.b64encode(path.read_bytes()).decode()
    biggest = ", ".join(f"{k} ({diff[k]:+})" for k in sorted(diff,key=lambda k:-abs(diff[k]))[:3])
    html = f"""<!doctype html><meta charset="utf-8"><title>Filigree · Tikka review</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;color:#14313c;background:#f0f5f4;font:14px/1.5 Segoe UI,sans-serif}}
header{{background:#12343c;color:white;padding:18px 4%;display:flex;gap:30px;align-items:center}}
header strong{{font-size:20px;margin-right:auto}}main{{display:grid;grid-template-columns:1fr 390px;gap:18px;margin:20px auto;max-width:1340px;padding:0 16px}}
aside,article{{background:white;padding:20px;border-radius:12px}}article{{position:sticky;top:10px;height:96vh}}
h2{{font-size:18px;margin:6px 0}}svg{{width:100%;height:calc(100% - 80px);touch-action:none;cursor:grab}}polygon{{stroke-width:3;fill-opacity:.19;cursor:pointer}}
polygon:hover,.active polygon{{fill-opacity:.66;stroke:#102d36;stroke-width:5}}polyline{{fill:none;stroke-width:4;pointer-events:none}}
text{{font:bold 22px Segoe UI;text-anchor:middle;paint-order:stroke;stroke:white;stroke-width:4px;pointer-events:none}}
table,button{{width:100%;font:inherit;border:0}}td,th{{text-align:right;padding:4px}}td:first-child,th:first-child{{text-align:left}}
tr:nth-child(odd),button:hover{{background:#edf4f2}}i{{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:7px}}
button{{cursor:pointer;text-align:left;background:white;padding:6px;color:inherit;border-bottom:1px solid #dee6e6}}button span{{float:right}}
button b{{display:inline-block;width:34px}}article button{{width:auto;background:#e0f1ed;margin-right:6px;padding:7px 12px}}
small{{display:block;margin:10px 0}}a{{color:#086860}}@media(max-width:850px){{main{{display:block}}article{{position:relative;height:76vh}}header{{flex-wrap:wrap;gap:8px}}}}
</style><header><strong>Filigree &nbsp; / &nbsp; Tikka review</strong>
<div>{len(parts)} closed</div><div>{info['open']} open</div><div>{info['inferred']} inferred</div><div>{info['low']} low confidence</div></header>
<main><article><button onclick="resetView()">Fit</button><button onclick="scaleView(.65)">Zoom in</button>
<button onclick="scaleView(1.5)">Zoom out</button><button onclick="toggle('labels')">IDs</button>
<button onclick="toggle('overlay')">Outlines</button>
<small id="status">Red IDs need review · Dashed suggestions excluded · Violet open detail. Click to inspect or drag to pan.</small>
<svg id="plate" viewBox="0 0 {w} {h}"><image width="{w}" height="{h}" opacity=".42" href="data:image/png;base64,{bg}"/>
<g id="overlay">{''.join(shapes)}{details}{bridges}</g><g id="labels">{''.join(labels)}</g></svg></article>
<aside><h2>Different designs</h2>The Rhino drawing has {ref['closed']} closed and {ref['open']} open curves.
The PNG has {len(parts)-ref['closed']:+} closed and {info['open']-ref['open']:+} open candidates relative to it.
No pixel-level ground truth exists for the PNG. Dimensions use a nominal 0.03 mm/px. Physical accuracy is unknown.
<p>{links}</p><h2>Measured geometry checks</h2>
<p>{checks['unexplained_pct']:.2f}% unexplained ink ? {len(checks['uncovered'])} uncovered cells ?
{len(checks['doubled'])} multiply covered cells ? {len(checks['review'])} parts to inspect.
<a href="unexplained.png">Red ink overlay</a> ? <a href="checks.json">Ranked findings</a></p>
<h2>Shape comparison</h2><table><tr><th>Type</th><th>Final</th><th>PNG</th><th>3DM</th><th>Δ</th></tr>{rows}</table>
<p>Final includes context. PNG and 3DM use the same shape rules alone. The reference has no verified type labels.
Largest differences are {biggest}. A clipped cell can lose its symmetry or taper. Separate facet runs can also split one designer curve into several branches.</p>
<p><a href="completion.html">Hidden CAD study</a> · <a href="open_curves.svg">Numbered open-curve audit</a> · <a href="confidence.html">Synthetic calibration plots</a></p><h2>Review first · lowest 20</h2>Confidence is calibrated on synthetic data only. Select an ID and compare its edge with the ink.
{buttons}</aside></main>
<script>
const plate=document.querySelector('#plate'),note=document.querySelector('#status');
function view(x,y,w,h){{
plate.setAttribute('viewBox',[x,y,w,h].join(' '));
const unit=1/plate.getScreenCTM().a;
document.querySelectorAll('#labels text').forEach(t=>{{t.style.fontSize=Math.min(24,unit*13)+'px';t.style.strokeWidth=Math.min(5,unit*3)+'px'}})
}}
let start=null,dragged=false;
plate.onpointerdown=e=>{{start=[e.clientX,e.clientY,plate.viewBox.baseVal.x,plate.viewBox.baseVal.y];dragged=false}};
plate.onpointermove=e=>{{if(!start||!e.buttons)return;
let dx=e.clientX-start[0],dy=e.clientY-start[1];
if(Math.hypot(dx,dy)<4&&!dragged)return;
dragged=true;let b=plate.viewBox.baseVal,k=plate.getScreenCTM().a;
view(start[2]-dx/k,start[3]-dy/k,b.width,b.height)}};
plate.onpointerup=()=>start=null;
plate.addEventListener('click',e=>{{if(dragged)e.stopPropagation()}},true);
window.onresize=()=>scaleView(1);scaleView(1);
function resetView(){{view(0,0,{w},{h});document.querySelector('.active')?.removeAttribute('class');note.textContent='Red IDs need review · Dashed suggestions excluded · Violet open detail'}}
function scaleView(f){{let b=plate.viewBox.baseVal;view(b.x+b.width*(1-f)/2,b.y+b.height*(1-f)/2,b.width*f,b.height*f)}}
function toggle(id){{let g=document.getElementById(id);g.style.display=g.style.display?'':'none'}}
function focusPart(id){{resetView();let g=document.getElementById('p'+id),b=g.getBBox();g.setAttribute('class','active');note.textContent=id+'   '+g.querySelector('title').textContent;
let p=Math.max(45,b.width*.25);view(b.x-p,b.y-p,b.width+2*p,b.height+2*p)}}
</script>"""
    (OUT/"index.html").write_text(html,encoding="utf8")


if __name__=="__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("png",nargs="?",type=Path)
    cli.add_argument("--acknowledge-unscaled",action="store_true",
                     help="Export arbitrary units for review only, never for manufacturing.")
    args = cli.parse_args()
    run(args.png or next((Path.home()/"Downloads").glob("*66f0c33319cfb4b8.png")),args.acknowledge_unscaled)
