"""Inject changes into a synthetic pair of panels with a known drawn divider."""
from pathlib import Path
import json
import cv2
import numpy as np
from shapely.geometry import box
from shapely.geometry.polygon import orient
from engine.parts import Part, PartSet, curve
from tools.parts_checks import inspect


def study():
    rows = []
    for pen in (1,2,3):
        for divider in (False,True):
            im = np.full((140,220),255,np.uint8)
            for offset in (20,130):
                cv2.rectangle(im,(offset,35),(offset+60,95),0,pen)
                if divider:
                    cv2.line(im,(offset+30,35),(offset+30,95),0,pen)
            def panel(key,x,X):
                geometry = curve(orient(box(x+.5,35.5,X+.5,95.5),sign=-1).exterior.coords)
                return Part(key,geometry,geometry)
            clean = [panel(1,20,80),panel(2,130,190)]
            for fault in ("deleted","merged","split","gap"):
                parts = [panel(1,20,80),panel(2,130,190)]
                if fault=="deleted":
                    parts.pop()
                elif fault=="merged":
                    parts = [panel(1,20,190)]
                elif fault=="split":
                    parts = [panel(1,20,50),panel(3,50,80),parts[1]]
                else:
                    parts[0].visible_outline["closed"] = False
                def measure(objects):
                    return inspect(im,PartSet(objects,[],[],[],dict(stroke_px=pen)),1)[0]
                baseline = measure(clean)
                result = measure(parts)
                reasons = {r["id"]:set(r["reasons"]) for r in result["review"]}
                if fault=="deleted":
                    hit = any(row[1]>120 for row in result["uncovered"])
                elif fault=="gap":
                    hit = "open loop" in reasons.get(1,set())
                else:
                    hit = any(reasons.get(k,set()) & {"unsupported boundary","possible merge","possible split"}
                              for k in ((1,) if fault=="merged" else (1,3)))
                rows.append(dict(pen=pen,divider=divider,fault=fault,caught=bool(hit),
                                 clean_flags=len(baseline["review"])))
    return rows


if __name__=="__main__":
    rows = study()
    Path("docs/parts_check_faults.json").write_text(json.dumps(rows,indent=2))
    for fault in ("deleted","merged","split","gap"):
        print(fault,sum(r["caught"] for r in rows if r["fault"]==fault),"/ 6")
