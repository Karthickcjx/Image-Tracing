"""Refit fixed stage C contours at four fit allowances and plot cost against CAD."""
import json
from collections import Counter
from pathlib import Path

import numpy as np

from engine.budget import refit
from engine.geometry import _tangent
from engine.trace import trace
from engine.topology import symmetry_fit
from tools import jewellery as cad
from tools.attribution import render
from tools.synth import save


def costs(loops: list[dict], tolerance: float, sym: str) -> dict:
    """Count handles, tangent joins within 1 degree and feasible symmetry pairings."""
    types = Counter()
    joins = g1 = eligible = 0
    for loop in loops:
        segments = loop["segments"]
        types.update(s["type"] for s in segments)
        if len(segments)>1:
            for left,right in zip(segments,segments[1:]+segments[:1]):
                joins += 1
                g1 += int(_tangent(left,-1)@_tangent(right,0)>=np.cos(np.deg2rad(1)))
        eligible += int(symmetry_fit(np.array(loop["original"]),sym,tolerance)[1]["applied"])
    return dict(nodes=sum(1 if l["circle"] else len(l["handles"]) for l in loops),
                primitives=dict(types),g1=g1,joins=joins,symmetry_eligible=eligible)


def study(name: str, image: np.ndarray, truth: list[np.ndarray], pitch: float,
          sym: str) -> list[dict]:
    """Measure the same contours and corner anchors at every fit setting."""
    loops = trace(image,pitch,.035,mode="advanced",corners=True)["loops"]
    rows = []
    for tolerance in (.035,.020,.015,.010):
        row = dict(name=name,fit_mm=tolerance,pitch=pitch)
        try:
            fitted = refit(loops,tolerance,{})
            outline = [cad.outline(l) for l in fitted]
            samples = np.vstack([cad.directed(outline,truth),cad.directed(truth,outline)])
            row.update(**costs(fitted,tolerance,sym),**cad.statistics(samples),
                       fit_max_mm=max(s["metrics"]["hausdorff"] for l in fitted for s in l["segments"]))
            row["growth_pct"] = 100*(row["nodes"]/(rows[0]["nodes"] if rows else row["nodes"])-1)
            row["over_25_percent"] = row["growth_pct"]>25
        except ValueError as exc:
            row["failure"] = str(exc)
        rows.append(row)
    return rows


def run() -> None:
    """Include original designs and the three fine-pitch attribution phases."""
    rows = []
    for name,image,truth,_ in cad.cases():
        rows.extend(study(name,image,truth,.04,"rotate 180" if name in ("filigree","floral") else "mirror x"))
    for name in ("floral","filigree"):
        for seed in (137,211,307):
            rows.extend(study(f"{name}-{seed}",*render(name,seed,.005),.005,
                              "rotate 180" if name=="filigree" else "mirror x"))
    save(Path("docs/budgets.json"),dict(reference="fit_max_mm D vs C, other errors D vs CAD",rows=rows))
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="960" height="1250" '
           'font-family="Segoe UI, sans-serif" fill="#123c38"><rect width="100%" height="100%" fill="white"/>',
           '<text x="24" y="35" font-size="23">Maximum D vs CAD (mm) by node count</text>',
           '<text x="24" y="63">Labels show fit limit in microns. Red marks node growth above 25%.</text>']
    for i in range(0,len(rows),4):
        batch = rows[i:i+4]
        valid = [r for r in batch if "failure" not in r]
        x,y = 32+(i//4%3)*310,115+(i//12)*225
        svg.append(f'<text x="{x}" y="{y}">{batch[0]["name"]} · {batch[0]["pitch"]} mm/px</text>')
        front = []
        for r in sorted(valid,key=lambda v:(v["nodes"],v["max_mm"])):
            if not front or r["max_mm"]<front[-1]["max_mm"]:
                front.append(r)
        def xy(r: dict) -> tuple[float,float]:
            return x+30+200*r["nodes"]/max(v["nodes"] for v in valid),y+158-122*r["max_mm"]/max(v["max_mm"] for v in valid)
        pts = " ".join(f"{xy(r)[0]},{xy(r)[1]}" for r in front)
        svg.append(f'<path d="M{x+30} {y+26}v135h230" fill="none" stroke="#899"/>'
                   f'<polyline points="{pts}" fill="none" stroke="#158571" stroke-width="2"/>')
        for r in valid:
            a,b = xy(r)
            colour = "#b04128" if r["over_25_percent"] else "#11689a"
            svg.append(f'<circle cx="{a}" cy="{b}" r="5" fill="{colour}">'
                       f'<title>{r["nodes"]} nodes · {r["max_mm"]:.6f} mm</title></circle>'
                       f'<text x="{a+6}" y="{b-4}" font-size="11">{r["fit_mm"]*1000:g}</text>')
        if valid:
            svg.append(f'<text x="{x}" y="{y+185}" font-size="13">0–{max(r["nodes"] for r in valid)} nodes · '
                       f'0–{max(r["max_mm"] for r in valid):.5f} mm</text>')
    Path("build/synthetic/pareto.svg").write_text("".join(svg)+"</svg>",encoding="utf8")


if __name__=="__main__":
    run()
