"""Replay the fixed-seed synthetic heart. Run python -m tools.cusp_diagnosis."""
import json
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
import shapely as sh

from engine import geometry, trace
from tools.jewellery import SCALE, TOL, cases, directed, outline, statistics


def stages() -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray]]:
    """Observe the benchmark renderer and engine without changing any return values."""
    blur = cv2.GaussianBlur
    observed = {}

    def capture_blur(image, *args, **kwargs):
        observed["before"] = image.copy()
        return blur(image, *args, **kwargs)

    with patch.object(cv2, "GaussianBlur", capture_blur):
        _, gray, (truth,), _ = next(row for row in cases() if row[0] == "heart")

    def contour(image: np.ndarray) -> np.ndarray:
        _, mask = cv2.threshold(image, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
        return (max(contours, key=cv2.contourArea)[:, 0] + .5) * SCALE

    paths = {"Raster before capture blur": contour(observed["before"]),
             "Raw input Otsu": contour(gray),
             "Engine blur and Otsu": contour(blur(gray, (5, 5), .8))}
    gaussian = trace.gaussian_filter1d
    prepare = geometry._prepare

    def capture_points(points, *args, **kwargs):
        if kwargs.get("axis") == 0:
            paths["Subpixel before smoothing"] = (points.copy()+.5)*SCALE
        return gaussian(points, *args, **kwargs)

    def capture_prepare(points, *args, **kwargs):
        paths["Refined contour"] = points.copy()
        prepared, corners = prepare(points, *args, **kwargs)
        paths["Geometry smoothing"] = prepared.copy()
        return prepared, corners

    with patch.object(trace, "gaussian_filter1d", capture_points), patch.object(
            geometry, "_prepare", capture_prepare):
        loop, = trace.trace(gray, SCALE, TOL, mode="advanced")["loops"]
    paths["Advanced fit"] = outline(loop)
    return gray, truth, paths


def metrics(path: np.ndarray, truth: np.ndarray) -> dict:
    """Report weighted benchmark distances and the worst sample in either direction."""
    forward = directed([path], [truth])
    reverse = directed([truth], [path])
    source, distances, direction = ((path, forward, "trace_to_truth")
        if forward[:, 0].max() > reverse[:, 0].max() else (truth, reverse, "truth_to_trace"))
    samples = sh.get_coordinates(sh.segmentize(sh.LinearRing(source), .005))
    return dict(**statistics(np.vstack([forward, reverse])), direction=direction,
                worst_xy_mm=samples[distances[:, 0].argmax()].tolist(),
                notch_mm=sh.Point(truth[0]).distance(sh.LinearRing(path)),
                bottom_mm=sh.Point(truth[len(truth)//2]).distance(sh.LinearRing(path)))


def diagnose(folder: Path = Path("build/diagnosis")) -> dict:
    """Save a local overlay around the worst fit and JSON measurements."""
    folder.mkdir(exist_ok=True, parents=True)
    gray, truth, paths = stages()
    data = {name: metrics(p, truth) for name, p in paths.items()}
    center = np.array(data["Advanced fit"]["worst_xy_mm"])
    image = np.full((760, 1210, 3), 250, np.uint8)
    font = cv2.FONT_HERSHEY_SIMPLEX
    cv2.putText(image, "Heart cusp    /    0.04 mm per source pixel", (25, 40), font, .85, (40,50,50), 2, cv2.LINE_AA)
    origin = np.rint(center/SCALE).astype(int)-14
    x, y = origin
    crop = gray[y:y+28, x:x+28]
    image[60:, :700] = cv2.resize(cv2.cvtColor(crop, cv2.COLOR_GRAY2BGR),
                                  (700,700), interpolation=cv2.INTER_NEAREST)
    palette = [(45,190,15),(70,70,220),(15,165,250),(230,100,20),
               (160,60,165),(190,155,5),(25,210,220),(65,25,235)]
    for i, (name, path) in enumerate({"CAD truth": truth, **paths}.items()):
        color = palette[i]
        line = np.rint((path/SCALE-origin)*25-.5).astype(np.int32)
        cv2.polylines(image[60:, :700], [line], True, color, 3 if i == 0 else 2, cv2.LINE_AA)
        top = 95+76*i
        cv2.line(image, (722, top-6), (763, top-6), color, 5)
        cv2.putText(image, name, (780, top), font, .68, (35,45,45), 1, cv2.LINE_AA)
        if i:
            cv2.putText(image, f"Max {data[name]['max_mm']:.6f} mm", (780, top+26), font, .56, (55,65,65), 1, cv2.LINE_AA)
    cv2.line(image, (730,727), (855,727), (20,30,30), 3)
    cv2.putText(image, "0.20 mm", (870,734), font, .65, (20,30,30), 1, cv2.LINE_AA)
    if not cv2.imwrite(str(folder / "heart.png"), image):
        raise OSError("Cannot write cusp overlay")
    (folder / "heart.json").write_text(json.dumps(data, indent=2), encoding="utf8")
    return data


if __name__ == "__main__":
    print(json.dumps(diagnose(), indent=2))
