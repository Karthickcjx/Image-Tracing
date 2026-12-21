"""Inspect every original open source ID in the two local stone views."""
from collections import Counter
import base64
import json
from pathlib import Path

import cv2
from shapely import LineString, Polygon

from engine.parts import segment


def run():
    path = next((Path.home()/"Downloads").glob("*66f0c33319cfb4b8.png"))
    image = cv2.imread(str(path),0)
    pitch = .03
    raw = segment(image,pitch,audit_open=False)
    result = segment(image,pitch)
    assert raw.parts==result.parts
    rows = result.report["open_audit"]
    data = dict(reference="Source ink and measured boundaries only. Nominal .03 mm/px.",
        closed_before=len(raw.parts),closed_after=len(result.parts),changed_closed=[],
        open_before=len(rows),open_after=len(result.open_curves),
        original_causes=Counter(r["cause"] for r in rows),
        remaining_causes=Counter("facet candidate" if e["part_id"] else "open stroke" for e in result.open_curves),
        review_outputs=[i for i,e in enumerate(result.open_curves,1) if e["review"]],
        sources=rows,outputs=result.open_curves)
    print({k:v for k,v in data.items() if k not in ("sources","outputs")})
    Path("docs/open_curves_audit.json").write_text(json.dumps(data,indent=2,allow_nan=False),encoding="utf8")
    out = Path("build/parts")
    out.mkdir(parents=True,exist_ok=True)
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1540" height="920" viewBox="0 0 1540 920">',
        '<rect width="100%" height="100%" fill="white"/><g font-family="Segoe UI, sans-serif">',
        '<text x="32" y="36" font-size="23">Open detail · raw branch IDs   /   Teal facet candidate · amber review · red duplicate</text>']
    for k,owner in enumerate(sorted({r["owner"] for r in rows},reverse=True)):
        stone = next(p for p in result.parts if p.id==owner)
        x,y,X,Y = Polygon(stone.visible_outline["points"]).bounds
        x,y = int(x/pitch)-12,int(y/pitch)-12
        crop = image[y:int(Y/pitch)+13,x:int(X/pitch)+13]
        h,w = crop.shape
        scale = min(570/w,760/h)
        left,top = 385+770*k-w*scale/2,490-h*scale/2
        b64 = base64.b64encode(cv2.imencode(".png",crop)[1]).decode()
        svg.append(f'<image href="data:image/png;base64,{b64}" x="{left}" y="{top}" width="{w*scale}" height="{h*scale}" opacity=".22"/>')
        labels = []
        for r in rows:
            if r["owner"]!=owner:
                continue
            q = [((a/pitch-x)*scale+left,(b/pitch-y)*scale+top) for a,b in r["points"]]
            color = "#c32c38" if r["action"]=="suppress" else "#ae5c00" if r["review"] else "#006e6c"
            pts = " ".join(f"{a},{b}" for a,b in q)
            svg.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="4"/>')
            mid = LineString(q).interpolate(.5,normalized=True)
            labels.append((mid.x,mid.y,r["id"],color))
        for a,b,i,color in labels:
            svg.append(f'<circle cx="{a}" cy="{b}" r="13" fill="{color}"/><text x="{a}" y="{b+5}" fill="white" text-anchor="middle" font-size="14">{i}</text>')
        svg.append(f'<text x="{385+770*k}" y="902" text-anchor="middle" font-size="20">Stone {owner}</text>')
    (out/"open_curves.svg").write_text("".join(svg)+"</g></svg>",encoding="utf8")


if __name__=="__main__":
    run()
