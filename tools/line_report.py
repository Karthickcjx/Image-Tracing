"""Local, self-referenced ink comparisons for alternative line-art interpretations."""
from pathlib import Path
from html import escape
import json

import cv2
import numpy as np
import shapely as sh

from engine.capture import load_image
from engine.trace import trace
from tools.design_report import picture


def strokes(loops: list, shape: tuple, scale: float = 1.) -> np.ndarray:
    """Sample stroke coverage at pixel centres. Region outlines use a 1 px hairline."""
    mask = np.zeros(shape, bool)
    for loop in loops:
        coords = loop["points"]
        line = sh.LineString(coords + coords[:1] if loop.get("closed",True) else coords)
        ink = line.buffer(loop.get("stroke_width", scale)/(2*scale))
        x0,y0,x1,y1 = ink.bounds
        x0,y0 = max(0,int(x0)),max(0,int(y0))
        x1,y1 = min(shape[1],int(x1)+1),min(shape[0],int(y1)+1)
        y,x = np.ogrid[y0:y1,x0:x1]
        mask[y0:y1,x0:x1] |= sh.intersects_xy(ink,x+.5,y+.5)
    return mask


def trial(gray: np.ndarray, mode: str, interpretation: str,
          gap: float = 0., prune: float = 2.) -> tuple[dict, np.ndarray | None]:
    """Trace one image with the same pixel-space settings as tools.designs."""
    from tools.designs import LIMIT, MIN_AREA
    try:
        result = trace(gray, 1., LIMIT, min_area=MIN_AREA, mode=mode,
                       interpretation=interpretation, gap_mm=gap, prune_length=prune)
    except ValueError as exc:
        return {"failure":str(exc)}, None
    loops = result["loops"]
    if any(not s["metrics"]["passed"] for l in loops for s in l.get("segments",[])):
        return {"failure":"Failed segment"}, None
    mask = strokes(loops, gray.shape)
    ink = cv2.threshold(gray,0,255,cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1] != 0
    row = dict(curves=len(loops), open=sum(not l.get("closed",True) for l in loops),
               fit_max_px=result["max_error"], preprocessing=result["preprocess"],
               missing=int((ink & ~mask).sum()), extra=int((mask & ~ink).sum()),
               iou=int((ink & mask).sum())/max(1,int((ink | mask).sum())))
    if "graph" in result:
        row["graph"] = {k:v for k,v in result["graph"].items() if k != "skeleton_pixels"}
    if "regions" in result:
        row["regions"] = result["regions"]
    return row, mask


def run(folder: Path, out: Path, interpretations: list[str], gap: float = 0.,
        prune: float = 2., pendants_only: bool = False) -> dict:
    """Produce self-contained panels. Keep all rejected inputs in the denominator."""
    from tools.designs import SIZES, MODES, PENDANTS, cases
    out.mkdir(parents=True, exist_ok=True)
    records, panels = [], []
    for file in PENDANTS if pendants_only else SIZES:
        gray = cv2.cvtColor(load_image(folder/file)[0], cv2.COLOR_RGB2GRAY)
        for variant,name,img,_ in cases(file,gray):
            if variant != "native":
                continue
            ink = cv2.threshold(img,0,255,cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1] != 0
            for engine in MODES:
                cells = ["<div>Input"+picture(img,name)+"</div>"]
                for kind in interpretations:
                    row, mask = trial(img,engine,kind,gap,prune)
                    records.append(dict(file=file,name=name,engine=engine,mode=kind,**row))
                    if mask is None:
                        cells.append(f"<div>{kind} · {escape(row['failure'])}</div>")
                        continue
                    overlay = cv2.cvtColor(img,cv2.COLOR_GRAY2BGR)
                    overlay[mask] = [140,150,0]
                    diff = np.full_like(overlay,255)
                    diff[mask & ink] = [55,55,55]
                    diff[mask & ~ink] = [235,90,10]
                    diff[~mask & ink] = [25,30,225]
                    cells.append(f"<div>{kind} · {row['curves']} curves{picture(overlay,kind)}</div>")
                    cells.append(f"<div>Ink IoU {row['iou']:.1%}{picture(diff,'ink difference')}</div>")
                panels.append(f"<h2>{escape(name)} · {engine}</h2><section>{''.join(cells)}</section>")
    html = """<!doctype html><meta charset=utf-8><title>Filigree · Line art</title>
    <style>body{font:16px Segoe UI;background:#edf3f1;color:#163e41;margin:3%}
    section{display:flex;background:white;padding:16px}div{flex:1;min-width:0;text-align:center}
    img{display:block;width:100%;max-height:800px;object-fit:contain;margin-top:10px}</style>
    <h1>Line art · self-referenced</h1>Teal trace · Red missing · Blue extra · Dark matched.
    Centreline uses measured median stroke widths. Region outlines are 1 px wide.
    Ink agreement against Otsu is sensitive to stroke weight. It does not establish physical accuracy."""
    (out/"line-art.html").write_text(html+"".join(panels), encoding="utf8")
    (out/"line-art.json").write_text(json.dumps(records,indent=2,allow_nan=False),encoding="utf8")
    return records
