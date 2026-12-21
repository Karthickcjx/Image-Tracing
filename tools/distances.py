"""Self-referenced raster and independent CAD tolerance-band measurements."""
import math

import cv2
import numpy as np
import shapely as sh
from scipy.spatial import cKDTree

from engine.centreline import _adjacency, _paths
from engine.geometry import sample_segment
from engine.regions import enclosed


def paths(loops: list[dict]) -> list[np.ndarray]:
    """Sample CAD primitives without introducing chords across open strokes."""
    result = []
    for loop in loops:
        if loop.get("segments"):
            spans = [sample_segment(s, .0005) for s in loop["segments"]]
            p = np.vstack([*(span[:-1] for span in spans), spans[-1][-1:]])
        elif loop.get("circle") is not None:
            x, y, radius = loop["circle"]
            p = sample_segment(dict(type="circle", center=[x,y], radius=radius,
                                    clockwise=False), .0005)
        else:
            p = np.asarray(loop["points"], float)
        if loop.get("closed", True) and not np.array_equal(p[0], p[-1]):
            p = np.vstack([p, p[0]])
        result.append(p)
    return result


def mask_paths(mask: np.ndarray, kind: str = "standard") -> list[np.ndarray]:
    """Measure the input mask independently of refinement, pruning or fitting.

    Pixel centres are (x+.5, y+.5). Cell-side boundaries have integer
    coordinates. Padding keeps edge-touching strokes and holes well-defined.
    """
    ink = np.pad(np.uint8(mask != 0)*255, 1)
    if kind == "centreline":
        y, x = np.nonzero(cv2.ximgproc.thinning(ink))
        xy = np.column_stack((x, y)) - .5
        adjacency = _adjacency(xy)
        return [xy[chain] for chain in _paths(adjacency)]
    if kind == "region":
        ink, _ = enclosed(ink)
    elif kind != "standard":
        raise ValueError("Choose standard, centreline or region.")
    # Each change across adjacent cells contributes exactly one exposed side.
    y, x = np.nonzero(ink[1:] != ink[:-1])
    horizontal = np.column_stack((x-1, y))
    y, x = np.nonzero(ink[:,1:] != ink[:,:-1])
    vertical = np.column_stack((x, y-1))
    start = np.vstack([horizontal, vertical])
    if not len(start):
        return []
    end = np.vstack([horizontal+[1,0], vertical+[0,1]])
    edges = sh.linestrings(np.stack([start, end], axis=1))
    merged = sh.line_merge(sh.multilinestrings(edges))
    return [sh.get_coordinates(line) for line in sh.get_parts(merged)]


def samples(curves: list[np.ndarray], spacing: float) -> np.ndarray:
    """Arc-length samples with at most spacing between points, no repeated seam."""
    chunks = []
    for curve in curves:
        p = np.asarray(curve, float)
        if len(p) < 2:
            continue
        lengths = np.linalg.norm(np.diff(p, axis=0), axis=1)
        s = np.r_[0, np.cumsum(lengths)]
        if s[-1] == 0:
            continue
        count = math.ceil(s[-1]/spacing)
        closed = np.array_equal(p[0], p[-1])
        t = np.linspace(0, s[-1], count+int(not closed), endpoint=not closed)
        chunks.append(np.column_stack([np.interp(t, s, axis) for axis in p.T]))
    return np.vstack(chunks) if chunks else np.empty((0,2))


def measure(traced: list[np.ndarray], reference: list[np.ndarray],
            unit: str = "px") -> tuple[dict, np.ndarray, np.ndarray]:
    """Return metrics, missed reference and extra trace samples at the first band."""
    if unit not in ("px", "mm"):
        raise ValueError("Use px or mm.")
    spacing, limits = (.5, (1,2,3)) if unit == "px" else (.005, (.02,.035,.05))
    a, b = samples(traced, spacing), samples(reference, spacing)
    if not len(a) or not len(b):
        reason = "Empty reference" if not len(b) else "Empty trace"
        return {"unavailable": reason}, np.empty((0,2)), np.empty((0,2))
    forward = cKDTree(b).query(a)[0]
    reverse = cKDTree(a).query(b)[0]
    bands = []
    for t in limits:
        precision = float(np.mean(forward <= t))
        recall = float(np.mean(reverse <= t))
        f = 2*precision*recall/(precision+recall) if precision+recall else 0.
        bands.append(dict(t=t, precision=precision, recall=recall, f_score=f))
    metrics = dict(unit=unit, spacing=spacing, bands=bands,
                   chamfer=float((forward.mean()+reverse.mean())/2),
                   hausdorff=float(max(forward.max(), reverse.max())),
                   hd95=float(max(np.percentile(forward,95),np.percentile(reverse,95))))
    return metrics, b[reverse > limits[0]], a[forward > limits[0]]
