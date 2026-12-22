"""Inspect every original open source ID in the two local stone views."""
from collections import Counter
import base64
import json
from pathlib import Path

import cv2
import numpy as np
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
    data["reductions"] = [dict(source=r["id"],reason=r["evidence"]) for r in rows if r["action"]=="suppress"]
    for i,e in enumerate(result.open_curves,1):
        e.update(output_id=i,cause="other (ambiguous facet)" if e["review"] else "gem facet candidate")
        data["reductions"].extend(dict(source=k,output=i,reason="Joined aligned branches on measured ink")
                                  for k in e["sources"][1:])
    print({k:v for k,v in data.items() if k not in ("sources","outputs","reductions")})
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
        overlay = cv2.cvtColor(crop,cv2.COLOR_GRAY2BGR)
        overlay = cv2.resize(overlay,None,fx=3,fy=3,interpolation=cv2.INTER_NEAREST)
        for item in result.open_curves:
            if item["part_id"] != owner:
                continue
            coords = np.rint((np.array(item["points"])/pitch-[x,y])*3).astype(np.int32)
            color = (0,125,230) if item["review"] else (105,125,0)
            cv2.polylines(overlay,[coords],False,color,2)
            pos = tuple(coords[len(coords)//2])
            cv2.putText(overlay,str(item["output_id"]),pos,cv2.FONT_HERSHEY_SIMPLEX,.58,(255,255,255),4)
            cv2.putText(overlay,str(item["output_id"]),pos,cv2.FONT_HERSHEY_SIMPLEX,.58,color,1)
        cv2.imwrite(str(out/f"open_outputs_stone_{owner}.png"),overlay)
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
