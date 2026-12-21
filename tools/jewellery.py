"""Deterministic image-to-CAD benchmark. Run python -m tools.jewellery.

All dimensions are mm. Compare both directions at <= 0.005 mm intervals,
including every vertex. Smooth CAD references are evaluated at 4096 angles,
independently of both image resolution and fitted geometry. Report sampled
errors, not continuous upper bounds or estimates of physical accuracy.
"""
import json

import cv2
import numpy as np
import shapely as sh

from engine.trace import trace, validate
from tools import distances


SCALE = 0.04
TOL = 0.035
SIZE = 512
CENTER = SIZE * SCALE / 2
ANGLE = np.arange(4096) * (2 * np.pi / 4096)
UNIT = np.column_stack((np.cos(ANGLE), np.sin(ANGLE)))


def designs():
    """Each design has one outer boundary, then zero or more openings.
    The matrix specifies a symmetry of the original, centred design.
    """
    mirror = np.diag([-1, 1])
    yield "oval_seat", [UNIT * [6, 8], UNIT * [4, 6]], mirror
    yield "thin_wire", [UNIT * 8, UNIT * 7.74], mirror
    diamond = np.array([[0, -8], [6, 0], [0, 8], [-6, 0]])
    yield "pendant", [diamond, UNIT * .6 + [0, -5]], mirror
    arch = UNIT[:2049] * 6 + [0, 1]
    yield "earring", [np.vstack((arch, [-6, -5], [6, -5])), UNIT * 1.2], mirror
    petals = (6 + 1.5 * np.cos(8 * ANGLE))[:, None] * UNIT
    beads = [UNIT * .29 + pos for pos in UNIT[::512] * 6]
    yield "floral", [petals, UNIT * 2, *beads], np.array([[0, -1], [1, 0]])
    x = 16 * np.sin(ANGLE)**3
    y = sum(a * np.cos(k * ANGLE) for k, a in enumerate([0, -13, 5, 2, 1]))
    yield "heart", [np.column_stack((x, y)) * .45], mirror
    radius = 6 + np.sin(4 * ANGLE) + .5 * np.cos(10 * ANGLE)
    yield "filigree", [UNIT * radius[:, None], UNIT * (radius[:, None] - .65)], -np.eye(2)


def cases():
    rng = np.random.default_rng(43)
    for i, (name, contours, symmetry) in enumerate(designs()):
        truth = [p + CENTER for p in contours]
        # Subpixel misregistration is deliberately NOT removed when scoring.
        shift = rng.uniform(-.008, .008, 2)
        factor = 8
        image = np.full((SIZE * factor,) * 2, 230, np.uint8)
        for j, p in enumerate(truth):
            vertices = np.rint((p + shift) * factor / SCALE - .5).astype(np.int32)
            cv2.fillPoly(image, [vertices], 35 if j == 0 else 230)
        image = cv2.resize(image, (SIZE, SIZE), interpolation=cv2.INTER_AREA)
        image = cv2.GaussianBlur(image, (7, 7), .45 + .2 * (i % 3))
        image = image + rng.normal(0, i + 1, image.shape)
        yield name, np.clip(image, 0, 255).astype(np.uint8), truth, symmetry


def outline(loop):
    if loop.get("circle"):
        x, y, r = loop["circle"]
        return UNIT * r + [x, y]
    if loop.get("segments"):
        from engine.geometry import sample_segment
        spans = [sample_segment(s, .0002) for s in loop["segments"]]
        for left, right in zip(spans, spans[1:] + spans[:1]):
            if np.linalg.norm(left[-1] - right[0]) > 1e-7:
                raise ValueError("Open segment junction")
        return np.vstack([span[:-1] for span in spans])
    return np.asarray(loop["points"])


def directed(source, target):
    """Euclidean distance from source samples to nearest target edge."""
    edges, samples, weights = [], [], []
    for p in target:
        edges.extend(sh.linestrings(np.stack([p, np.roll(p, 1, axis=0)], axis=1)))
    for p in source:
        ring = sh.LinearRing(p)
        if not ring.is_simple or not ring.is_valid:
            raise ValueError("Invalid ring")
        vertices = sh.get_coordinates(sh.segmentize(ring, .005))
        samples.append(vertices[:-1])
        lengths = np.linalg.norm(np.diff(vertices, axis=0), axis=1)
        weights.append((lengths + np.roll(lengths, 1)) / 2)
    points = sh.points(np.vstack(samples))
    edges = np.asarray(edges)
    nearest = sh.STRtree(edges).nearest(points)
    return np.column_stack((sh.distance(points, edges[nearest]), np.concatenate(weights)))


def statistics(samples):
    # Arc-length weighting prevents densely tessellated circles with many
    # vertices from overwhelming long straight sections in the mean and P95.
    errors, weights = samples.T
    order = np.argsort(errors)
    cumulative = np.cumsum(weights[order])
    index = np.searchsorted(cumulative, .95 * cumulative[-1])
    return dict(max_mm=errors.max(), mean_mm=np.average(errors, weights=weights),
                p95_mm=errors[order[index]])


def measure(loops: list[dict], truth: list[np.ndarray], symmetry: np.ndarray) -> tuple[dict, np.ndarray]:
    """Keep the original edge-distance gate and add paired sample distances to CAD."""
    validate(loops)
    if len(loops) != len(truth) or sum(loop["hole"] for loop in loops) != len(truth)-1:
        raise ValueError("Incorrect number of cutouts")
    result = [outline(loop) for loop in loops]
    segments = [s for loop in loops for s in loop.get("segments", [])]
    if any(not s["metrics"]["passed"] for s in segments):
        raise ValueError("Fit outside tolerance")
    # Each shared junction counts once. An analytic circle counts as one
    # primitive in both modes, an ellipse as three handles.
    nodes = sum(1 if loop.get("circle") else len(loop.get("handles", loop["points"]))
                for loop in loops)
    errors = np.concatenate([directed(result, truth), directed(truth, result)])
    transformed = [(p-CENTER) @ symmetry + CENTER for p in result]
    width = np.ptp(np.vstack(result)[:, 0])
    reference = [np.vstack([p, p[0]]) for p in truth]
    metrics, _, _ = distances.measure(distances.paths(loops), reference, unit="mm")
    row = dict(loops=len(result), nodes=nodes, **statistics(errors),
               reference="synthetic CAD", distances=metrics,
               horizontal_diameter_error_mm=abs(width - np.ptp(truth[0][:, 0])),
               symmetry_mm=max(directed(transformed, result)[:, 0].max(),
                               directed(result, transformed)[:, 0].max()))
    return row, errors


def benchmark(mode: str, **options) -> dict:
    """Count every expected loop, including designs rejected before measurement."""
    rows, samples = {}, []
    for name, image, truth, symmetry in cases():
        try:
            result = trace(image, SCALE, TOL, mode=mode, **options)
            rows[name], errors = measure(result["loops"], truth, symmetry)
            if "preprocess" in result:
                rows[name]["preprocess"] = result["preprocess"]
            samples.append(errors)
        except ValueError as exc:
            rows[name] = {"failure": str(exc), "distances": {"unavailable": str(exc)}}
        rows[name]["expected_loops"] = len(truth)
    valid = [row for row in rows.values() if "failure" not in row]
    summary = dict(valid_designs=len(valid), designs=len(rows),
                   valid_loops=sum(r["loops"] for r in valid),
                   expected_loops=sum(r["expected_loops"] for r in rows.values()),
                   nodes=sum(r["nodes"] for r in valid))
    if samples:
        values = np.concatenate(samples)
        summary.update(**statistics(values),
                       max_diameter_error_mm=max(r["horizontal_diameter_error_mm"] for r in valid),
                       max_symmetry_mm=max(r["symmetry_mm"] for r in valid))
    return dict(summary=summary, cases=rows)


def gaps():
    from engine.topology import close_gap
    report = {}
    for label, missing in [("small_gap", 2), ("missing_section", 512)]:
        points = UNIT[:-missing] * 5
        distance = np.linalg.norm(points[-1] - points[0])
        try:
            closed, residual = close_gap(points, TOL)
        except ValueError as exc:
            report[label] = dict(closed=False, gap_mm=distance, reason=str(exc))
        else:
            if not sh.LinearRing(closed).is_valid or not np.isclose(distance, residual):
                raise ValueError("Invalid closure")
            report[label] = dict(closed=True, gap_mm=distance)
    return report


if __name__ == "__main__":
    print(json.dumps(dict(classic=benchmark("classic"), advanced=benchmark("advanced"),
                          gaps=gaps()), indent=2))
