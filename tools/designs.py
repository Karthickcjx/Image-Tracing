"""Local pixel-space benchmark for the four supplied design images."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
from engine.raster import rasterize

from engine.capture import load_image
from engine.trace import trace
from tools.design_charts import CHARTS

JPEG = "gateway_c03609a31b2049efa3c0c1e9e0dc4c77.thumb.jpg"
PENDANTS = {"team shared .png": "Fine pendant", JPEG: "Bold pendant"}
SIZES = {"Shapes.png": (1830, 491), "Screenshot 2026-12-18 111730.png": (662, 288),
         "team shared .png": (497, 952), JPEG: (339, 720)}
MODES = ("classic", "advanced")
LIMIT = .5
MIN_AREA = 4


def cases(filename, gray):
    if filename in PENDANTS:
        name = PENDANTS[filename]
        yield "native", name, gray, 1
        padded = np.pad(gray, 10, constant_values=255)
        binary = np.uint8(padded > 160) * 255
        yield "padded 3x", name, cv2.resize(binary, None, fx=3, fy=3, interpolation=cv2.INTER_NEAREST), 3
        return
    for name, (x, y, right, bottom) in CHARTS[filename]:
        crop = gray[y:bottom, x:right]
        yield "native", name, crop, 1
        contours, _ = cv2.findContours((crop < 190).astype(np.uint8), cv2.RETR_EXTERNAL,
                                       cv2.CHAIN_APPROX_SIMPLE)
        filled = cv2.drawContours(np.full_like(crop, 255), contours, -1, 0, cv2.FILLED)
        yield "silhouette", name, filled, 1


def overlay(mask: np.ndarray, missed: np.ndarray, extra: np.ndarray) -> np.ndarray:
    """Show only locations outside the smallest tolerance band in red or blue."""
    view = np.full((*mask.shape,3),255,np.uint8)
    view[mask] = [65,68,28]
    h,w = mask.shape
    for points, color in ((missed,[67,52,225]), (extra,[225,106,22])):
        if len(points):
            x,y = np.floor(points).astype(int).T
            view[y.clip(0,h-1),x.clip(0,w-1)] = color
    return view


def evaluate(gray: np.ndarray, scale: float, mode: str, reference: np.ndarray,
             overlays: dict | None = None, **options) -> tuple[dict, np.ndarray | None]:
    """Measure native coordinates against a reference independent of fitted geometry."""
    from tools.distances import measure, paths, mask_paths
    from tools.line_report import strokes
    try:
        result = trace(gray, 1/scale, LIMIT, min_area=MIN_AREA, mode=mode, **options)
    except ValueError as exc:
        return {"failure": str(exc)}, None
    loops = result["loops"]
    segments = [s for loop in loops for s in loop.get("segments", [])]
    failed = sum(not s["metrics"]["passed"] for s in segments)
    if failed:
        return {"failure": f"{failed} segments outside tolerance"}, None
    kind = result.get("preprocess",{}).get("used","standard")
    mask = (strokes(loops,reference.shape) if kind in ("centreline","region")
            else rasterize(loops, reference.shape))
    metrics, missing, excess = measure(paths(loops), mask_paths(reference,kind))
    if overlays is not None:
        overlays[mode] = overlay(mask, missing, excess)
    intersection = int((mask & reference).sum())
    nodes = sum(1 if loop["circle"] else len(loop.get("handles", loop["points"])) for loop in loops)
    row = dict(loops=len(loops), holes=sum(l["hole"] for l in loops), nodes=nodes,
               distances=metrics, reference=f"self-referenced {kind}", open=sum(
                   not l.get("closed",True) for l in loops),
               area_px2=int(mask.sum()), signed_area_error_px2=int(mask.sum())-int(reference.sum()),
               iou=intersection / max(1, int((mask | reference).sum())),
               precision=intersection / max(1, int(mask.sum())),
               recall=intersection / max(1, int(reference.sum())),
               fit_max_px=result["max_error"], threshold=result["threshold"],
               warnings=[w for w in result["warnings"] if not w.startswith("Pixel spacing")])
    if "preprocess" in result:
        row["preprocess"] = result["preprocess"]
    if "graph" in result:
        row["graph"] = {k:v for k,v in result["graph"].items() if k!="skeleton_pixels"}
    if "regions" in result:
        row["regions"] = result["regions"]
    if segments:
        row["primitives"] = dict(Counter(s["type"] for s in segments))
        row["bound_px"] = max(s["metrics"]["upper_bound"] for s in segments)
    return row, mask


def summarize(rows):
    paired = [r for r in rows if all("failure" not in r[m] for m in MODES)]
    summary = dict(cases=len(rows), paired=len(paired))
    for mode in MODES:
        summary[mode] = dict(valid=sum("failure" not in r[mode] for r in rows),
                             paired_nodes=sum(r[mode]["nodes"] for r in paired),
                             paired_mean_iou=(sum(r[mode]["iou"] for r in paired)/len(paired)
                                              if paired else None))
    return summary


def benchmark(folder: Path, preview=None, interpretations: tuple = (), **options) -> dict:
    """Append the explicitly requested line interpretations to the original panels."""
    rows, hashes = [], {}
    for filename, size in SIZES.items():
        path = folder / filename
        rgb, _ = load_image(path)
        if rgb.shape[:2][::-1] != size:
            raise ValueError(f"Unexpected source dimensions for {filename}. Check chart coordinates.")
        hashes[filename] = hashlib.sha256(path.read_bytes()).hexdigest()
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        inputs = list(cases(filename,gray))
        for kind in interpretations:
            inputs.extend((kind,n,g,s) for v,n,g,s in cases(filename,gray) if v=="native")
        for variant, name, image, scale in inputs:
            # Keep the original ink reference for the enlarged pendant trial.
            source = np.pad(gray, 10, constant_values=255) if scale > 1 else image
            level, ink = cv2.threshold(source, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
            reference = ink.astype(bool)
            row = dict(file=filename, name=name, variant=variant, reference_threshold=level)
            masks, overlays = {}, {}
            settings = dict(options)
            if variant in interpretations:
                settings["interpretation"] = variant
            for mode in MODES:
                row[mode], masks[mode] = evaluate(image, scale, mode, reference, overlays, **settings)
            if all(m is not None for m in masks.values()):
                row["advanced_minus_classic_px2"] = int(masks["advanced"].sum()) - int(masks["classic"].sum())
                row["changed_pixels"] = int((masks["advanced"] ^ masks["classic"]).sum())
            rows.append(row)
            if preview:
                preview(row, source, reference, masks, overlays)
    rows.sort(key=lambda r: r["variant"] in interpretations)
    groups = {v: summarize([r for r in rows if r["variant"] == v])
              for v in ("native", "silhouette", "padded 3x", *interpretations)}
    return dict(source_sha256=hashes, tolerance_px=LIMIT, min_area_px2=MIN_AREA,
                summary=groups, cases=rows)


if __name__ == "__main__":
    from tools.design_report import Report
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path, default=Path("build/designs"))
    parser.add_argument("--preprocess", action="store_true")
    parser.add_argument("--mode", choices=["standard","centreline","region","auto","both"], default="standard")
    parser.add_argument("--gap", type=float, default=0., help="Flag gaps below this many source pixels")
    parser.add_argument("--prune", type=float, default=2., help="Terminal spur length in local widths")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    kinds = {"standard": (), "both": ("centreline","region")}.get(args.mode,(args.mode,))
    report = Report()
    data = benchmark(args.folder, report.add, kinds, preprocess=args.preprocess,
                     gap_mm=args.gap, prune_length=args.prune, corners=True)
    (args.out / "results.json").write_text(json.dumps(data, indent=2, allow_nan=False), encoding="utf8")
    report.save(args.out / "index.html", data)
    print(json.dumps(data["summary"], indent=2))
