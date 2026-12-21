"""Observe native pendant failures. Run python -m tools.pendant_diagnosis FOLDER."""
import argparse
import json
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
import shapely as sh

from engine import trace as engine
from engine.capture import load_image
from tools.designs import LIMIT, MIN_AREA, MODES, PENDANTS


def crossings(paths: list, image: np.ndarray, output: Path) -> dict:
    """Count pairwise boundary contacts and mark all contact locations red."""
    lines = [sh.LinearRing(p) for p in paths]
    tree = sh.STRtree(lines)
    view = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
    contacts = []
    for i, line in enumerate(lines):
        coords = np.rint(np.asarray(line.coords) - .5).astype(np.int32)
        cv2.polylines(view, [coords], True, (150, 100, 10), 1)
        for j in sorted(tree.query(line, predicate="intersects")):
            if j > i:
                shared = sh.get_coordinates(line.intersection(lines[j]))
                contacts.append(dict(pair=[i, int(j)], contact_px=shared.tolist()))
    for contact in contacts:
        for x,y in contact["contact_px"]:
            cv2.circle(view, (int(x), int(y)), 4, (0, 0, 255), 1)
    if not cv2.imwrite(str(output), view):
        raise OSError(output)
    return dict(loops=len(lines), non_simple=sum(not line.is_simple for line in lines),
                touching_pairs=len(contacts), first_contact=contacts[0] if contacts else None)


def diagnose(path: Path, output: Path) -> dict:
    """Save threshold evidence and replay the unmodified pipeline with validation observed."""
    rgb, _ = load_image(path)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    smooth = cv2.GaussianBlur(gray, (5, 5), .8)
    level, mask = cv2.threshold(smooth, 0, 255, cv2.THRESH_OTSU)
    dark = np.r_[mask[[0,-1]].ravel(), mask[:,[0,-1]].ravel()].mean() > 127
    if dark:
        mask = cv2.bitwise_not(mask)
    border = mask.copy()
    border[1:-1, 1:-1] = 0
    view = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    view[cv2.dilate(border, np.ones((5,5), np.uint8)) > 0] = (0,0,255)
    for label, pixels in [("gray", gray), ("blur", smooth), ("ink", mask), ("border", view)]:
        if not cv2.imwrite(str(output / f"{label}.png"), pixels):
            raise OSError(label)
    contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    record = dict(threshold=level, polarity="dark" if dark else "light",
                  foreground_pixels=cv2.countNonZero(mask), extracted=len(contours),
                  frame_pixels=cv2.countNonZero(border),
                  frame_xy=np.argwhere(border)[:, ::-1].tolist())
    if not border.any():
        raw = [p[:,0].astype(float) for p in contours
               if len(p) >= 5 and cv2.contourArea(p) >= MIN_AREA]
        record["filtered_out"] = len(contours)-len(raw)
        record["raw"] = crossings([p+.5 for p in raw], gray, output/"raw.png")
        field = (smooth if dark else 255-smooth).astype(np.float32)
        refined = [engine._refine(field, p)[0]+.5 for p in raw]
        record["refined"] = crossings(refined, gray, output/"refined.png")

    for mode in MODES:
        with patch.object(engine, "validate", wraps=engine.validate) as validation:
            try:
                engine.trace(gray, 1, LIMIT, min_area=MIN_AREA, mode=mode)
            except ValueError as exc:
                stage = "topology" if validation.called else "border" if border.any() else "pre-validation"
                record[mode] = dict(stage=stage, failure=str(exc))
            else:
                record[mode] = dict(stage="passed")
            if validation.called:
                loops = validation.call_args.args[0]
                record[mode]["display_mesh"] = crossings(
                    [loop["points"] for loop in loops], gray, output/f"{mode}.png")
    return record


def run(folder: Path, output: Path = Path("build/diagnosis")) -> dict:
    """Return and save image-specific measurements at native source scale."""
    results = {}
    for filename, label in PENDANTS.items():
        target = output / ("pendant_" + label.split()[0].lower())
        target.mkdir(parents=True, exist_ok=True)
        results[filename] = diagnose(folder / filename, target)
    (output/"pendants.json").write_text(json.dumps(results, indent=2), encoding="utf8")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.folder), indent=2))
