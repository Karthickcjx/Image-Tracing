"""Pixel-centre coverage for the input fidelity check and reports."""
import numpy as np
import shapely as sh


def rasterize(loops: list, shape: tuple) -> np.ndarray:
    """Even-odd rasterization at source pixel centres, exact for analytic circles."""
    mask = np.zeros(shape, bool)
    for loop in loops:
        if loop.get("circle"):
            cx, cy, r = loop["circle"]
            bounds = cx-r, cy-r, cx+r, cy+r
        else:
            polygon = sh.Polygon(loop["points"])
            bounds = polygon.bounds
        x0, y0 = np.maximum(0, np.floor(bounds[:2]).astype(int))
        x1, y1 = np.minimum(shape[::-1], np.ceil(bounds[2:]).astype(int))
        y, x = np.ogrid[y0:y1, x0:x1]
        if loop.get("circle"):
            inside = (x+.5-cx)**2 + (y+.5-cy)**2 <= r**2
        else:
            inside = sh.intersects_xy(polygon, x+.5, y+.5)
        mask[y0:y1, x0:x1] ^= inside
    return mask


