"""Paired removal of camera effects from the original 40 synthetic captures."""
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2

from tools.degrade import degrade
from tools.render_cad import cases
from tools.synth import score

GROUPS = {
    "perspective": ["perspective"], "radial": ["radial"],
    "both_warps": ["perspective","radial"], "blur": ["blur"],
    "illumination": ["shadow","gradient","glare"],
    "noise_grain": ["gaussian","shot","texture"], "jpeg": ["jpeg"],
}


def remove(row: dict) -> list[dict]:
    """Reuse the original clean input and Poisson seed for each paired variant."""
    cv2.setNumThreads(1)
    pitch = row["mm_per_px"]
    image, truth = next((im,p) for n,im,p in cases(pitch) if n==row["name"])
    results = []
    for group, factors in GROUPS.items():
        gray,_ = degrade(image,row["severity"],row["seed"],**{k:0. for k in factors})
        record = dict(image=row["image"],disabled=group)
        try:
            record.update(score(gray,pitch,truth))
        except ValueError as exc:
            record["failure"] = str(exc)
        results.append(record)
    return results


if __name__=="__main__":
    data = json.loads(Path("docs/synthetic.json").read_text())
    with ProcessPoolExecutor(max_workers=3) as pool:
        rows = [r for batch in pool.map(remove,[r for r in data["rows"] if r["severity"]]) for r in batch]
    out = Path("build/attribution")
    out.mkdir(parents=True,exist_ok=True)
    (out/"ablation.json").write_text(json.dumps(rows,allow_nan=False))
    print({k:sum(r.get("max_mm",1)<=.035 for r in rows if r["disabled"]==k) for k in GROUPS})
