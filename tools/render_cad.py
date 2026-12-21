"""Clean synthetic coverage images and their source polygons in millimetres."""
from collections.abc import Iterator
from math import ceil, isfinite

import cv2
import numpy as np

from tools import bench, jewellery


def cases(pitch: float = .04) -> Iterator[tuple[str, np.ndarray, list[np.ndarray]]]:
    """Render at the requested mm/px, rounding the 20.48 mm field up to whole pixels.

    Coordinates start at the top-left pixel corner, with y increasing downwards.
    Each implicitly closed exterior precedes its cutouts. Only the 8x raster
    uses quantized vertices. The returned CAD retains full precision.
    """
    if not isfinite(pitch) or pitch <= 0:
        raise ValueError("Pixel pitch must be finite and positive.")
    size = ceil(2 * jewellery.CENTER / pitch)
    center = size * pitch / 2
    _, _, _, inner, outer = next(bench.cases())
    ring = [jewellery.UNIT * (radius * .05) for radius in (outer, inner)]
    factor = 8
    canvas = np.empty((size * factor, size * factor), np.uint8)
    for name, contours, _ in [("ring_01", ring, None), *jewellery.designs()]:
        truth = [p + center for p in contours]
        canvas.fill(230)
        for i, p in enumerate(truth):
            pixels = np.rint(p * factor / pitch - .5).astype(np.int32)
            cv2.fillPoly(canvas, [pixels], 230 if i else 35)
        yield name, cv2.resize(canvas, (size, size), interpolation=cv2.INTER_AREA), truth
