"""Run with python -m tools.bench. All dimensions reported in mm."""

import json

import cv2
import numpy as np
from shapely.geometry import Point, Polygon

from engine.trace import trace
from tools import distances


def cases():
    rng = np.random.default_rng(7)
    y, x = np.mgrid[:480, :480] + 0.5
    for index in range(24):
        cx, cy = rng.uniform(233, 247, 2)
        outer = 120 + 4 * index
        inner = outer - rng.uniform(12, 50)
        radius = np.hypot(x - cx, y - cy)
        coverage = np.clip(np.minimum(radius - inner, outer - radius) + 0.5, 0, 1)
        image = 232 - (80 if index % 3 == 0 else 210) * coverage
        image = cv2.GaussianBlur(image, (7, 7), 0.4 + (index % 4) * 0.25)
        image += rng.normal(0, 1.5, image.shape)
        if index % 2:
            image = 255 - image
        yield image.astype(np.uint8), cx, cy, inner, outer


def benchmark(mode: str = "classic", **options) -> dict:
    """Each of the 24 rings must contribute exactly two validated loops."""
    scale = 0.05
    errors, dimensions = [], []
    nodes = circles = 0
    decisions = []
    rows = []
    angles = np.arange(4096) * (2 * np.pi / 4096)
    unit = np.column_stack((np.cos(angles), np.sin(angles)))
    unit = np.vstack([unit, unit[0]])
    for index, (image, cx, cy, inner, outer) in enumerate(cases(), start=1):
        result = trace(image, scale, 0.02, mode=mode, **options)
        if "preprocess" in result:
            decisions.append(result["preprocess"])
        if len(result["loops"]) != 2 or sum(loop["hole"] for loop in result["loops"]) != 1:
            raise ValueError("Unexpected ring topology")
        truth = [(unit * radius + [cx, cy]) * scale for radius in (inner, outer)]
        metrics, _, _ = distances.measure(distances.paths(result["loops"]), truth, unit="mm")
        rows.append(dict(name=f"ring_{index:02d}", reference="synthetic CAD", distances=metrics))
        for loop in result["loops"]:
            true_radius = (inner if loop["hole"] else outer) * scale
            if loop["circle"]:
                x, y, radius = loop["circle"]
                error = np.hypot(x - cx * scale, y - cy * scale) + abs(radius - true_radius)
                diameter = 2 * radius
                nodes += 1
                circles += 1
            else:
                centre = Point(cx * scale, cy * scale)
                polygon = Polygon(loop["points"])
                lo = polygon.exterior.distance(centre)
                hi = np.linalg.norm(np.array(loop["points"]) - [centre.x, centre.y], axis=1).max()
                error = max(abs(lo - true_radius), abs(hi - true_radius))
                diameter = polygon.bounds[2] - polygon.bounds[0]
                nodes += len(loop["points"])
            dimensions.append(abs(diameter / (2 * true_radius) - 1))
            errors.append(error)
    return dict(valid_loops=len(errors), expected_loops=48, circles=circles, nodes=nodes, cases=rows,
                **({"preprocess": decisions} if decisions else {}),
                max_mm=max(errors), mean_loop_max_mm=np.mean(errors),
                p95_loop_max_mm=np.percentile(errors, 95), max_px=max(errors) / scale,
                max_diameter_error_percent=100 * max(dimensions))


if __name__ == "__main__":
    print(json.dumps(benchmark(), indent=2))
