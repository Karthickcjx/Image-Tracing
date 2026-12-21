"""Interpret a foreground drawing as enclosed background cells, in source units."""
from dataclasses import replace
import cv2
import numpy as np
from shapely import LinearRing, STRtree
from .preprocess import PreprocessResult, resize_mask


def enclosed(mask: np.ndarray) -> tuple[np.ndarray, int]:
    """Use complementary four-connectivity for background, excluding the frame."""
    n, labels = cv2.connectedComponents(cv2.bitwise_not(mask), connectivity=4)
    return np.uint8((labels != labels[0,0]) & (labels != 0))*255, n-2


def suggest(prepared: PreprocessResult, thin_ratio: float = .025,
            ink_limit: float = .25) -> dict:
    """Recommend stroke axes for sparse thin line art, regions for pierced solids."""
    t = prepared.transform
    mask = prepared.base_mask
    skeleton = cv2.ximgproc.thinning(mask)
    distances = cv2.distanceTransform(mask, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    width = float(2*np.median(distances[skeleton != 0]))
    ratio = width/min(t.width, t.height)
    occupancy = np.count_nonzero(mask)/(t.width*t.height)
    _, count = enclosed(mask)
    thin = ratio <= thin_ratio and occupancy < ink_limit
    return dict(foreground_ratio=occupancy, median_width_px=width, relative_width=ratio,
                enclosed=count, thin_ratio=thin_ratio, ink_limit=ink_limit,
                suggested="centreline" if thin else "region")


def region_trace(prepared: PreprocessResult, tolerance: float, gap_mm: float,
                 options: dict) -> dict:
    """Trace bounded background only. Flag near neighbours without merging geometry."""
    from .trace import _trace
    t = prepared.transform
    if not 0 <= gap_mm < float("inf"):
        raise ValueError("Gap distance must be finite and non-negative.")
    cells, count = enclosed(prepared.base_mask)
    if not count:
        raise ValueError("No enclosed background. Use standard outlines for filled silhouettes.")
    failures = []
    for factor in range(t.scale, prepared.report["max_upscale"]+1):
        transform = replace(t, scale=factor)
        try:
            result = _trace(resize_mask(cells, factor), t.mm_per_px/factor, tolerance, None,
                            "light", transform=transform, **options)
        except ValueError as exc:
            failures.append(str(exc))
            continue
        paths = [LinearRing(l["points"]) for l in result["loops"]]
        tree = STRtree(paths)
        close = [[i,int(j)] for i,p in enumerate(paths)
                 for j in sorted(tree.query(p, predicate="dwithin", distance=gap_mm)) if i<j]
        result["regions"] = dict(enclosed=count, close_pairs=close, gap_mm=gap_mm,
                                 scale=factor, retries=failures)
        if close:
            result["warnings"].append(f"{len(close)} boundary pairs within the gap limit. No merging applied.")
        return result
    raise ValueError(f"Region validation failed: {failures[-1]}")

