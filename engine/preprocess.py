"""Deterministic foreground preparation. Coordinates use pixel edges as origins."""
from dataclasses import dataclass
import math

import cv2
import numpy as np


@dataclass(frozen=True)
class Transform:
    """Uniform padding in native pixels followed by integer resampling."""
    pad: int
    scale: int
    width: int
    height: int
    mm_per_px: float | None
    plane: dict | None = None

    def to_original(self, xy: np.ndarray) -> np.ndarray:
        """Map pixel-edge coordinates to the unpadded native raster."""
        return np.asarray(xy, dtype=float) / self.scale - self.pad

    def to_mm(self, xy: np.ndarray) -> np.ndarray:
        """Recover calibrated dimensions without rounding to the source grid."""
        if self.mm_per_px is None:
            raise ValueError("Calibration required for millimetres.")
        return self.to_original(xy) * self.mm_per_px


@dataclass(frozen=True)
class PreprocessResult:
    """White foreground mask, aligned signal, mapping and native padded mask."""
    binary_mask: np.ndarray
    grayscale: np.ndarray
    transform: Transform
    report: dict
    base_mask: np.ndarray


def resize_mask(binary_mask: np.ndarray, factor: int) -> np.ndarray:
    """Lanczos interpolate the native binary mask, then restore binary values."""
    if factor == 1:
        return binary_mask.copy()
    enlarged = cv2.resize(binary_mask, None, fx=factor, fy=factor, interpolation=cv2.INTER_LANCZOS4)
    return cv2.threshold(enlarged, 127, 255, cv2.THRESH_BINARY)[1]


def _stroke(mask: np.ndarray, percentile: float) -> tuple[float, float]:
    """Measure skeleton diameters. Isolated ridges overcount odd widths by a pixel."""
    padded = np.pad(mask, 1)
    skel = cv2.ximgproc.thinning(padded)
    y, x = np.nonzero(skel)
    if not len(y):
        raise ValueError("No measurable stroke.")
    dist = cv2.distanceTransform(padded, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    radii = dist[y, x]
    # Opposing background pixel centres lie half a pixel beyond the stroke
    # on each side. A two-pixel plateau already offsets this centre bias.
    ridge = ((np.maximum(dist[y-1, x], dist[y+1, x]) < radii) |
             (np.maximum(dist[y, x-1], dist[y, x+1]) < radii))
    return (float(np.percentile(2*radii-ridge, percentile)),
            float(np.percentile(2*radii, percentile)))


def preprocess(image: np.ndarray, mm_per_px: float | None = None, *,
               polarity: str = "auto", threshold: int | None = None,
               min_area_mm2: float = .05, min_stroke_px: float = 3.,
               max_upscale: int = 8, area_fraction: float = 1e-6,
               stroke_percentile: float = 10., uniformity_min: float = .9,
               window_fraction: float = .125, adaptive_offset: float = 3.,
               pad_min: int = 16, pad_strokes: float = 4.) -> PreprocessResult:
    """Prepare uint8 RGB or grey data. Dark/light describe the foreground.

    Uniformity is one minus the 5–95% range of closed background luminance
    divided by 255. Closing and local mean use the closest odd window to
    window_fraction times the short side (minimum 3). The adaptive offset
    uses 8-bit levels. Noise area uses calibrated mm² or fraction of frame.
    A low percentile of corrected skeleton widths controls enlargement.
    Manual thresholds use the original luminance convention.
    """
    if image.dtype != np.uint8 or not image.size or not (
            image.ndim == 2 or (image.ndim == 3 and image.shape[2] == 3)):
        raise ValueError("Expected uint8 grayscale or RGB.")
    if mm_per_px is not None and not 0 < mm_per_px < math.inf:
        raise ValueError("Expected positive finite calibration.")
    if polarity not in ("auto", "light", "dark") or (threshold is not None and not 0 <= threshold <= 255):
        raise ValueError("Invalid polarity or threshold.")
    if (not isinstance(max_upscale, int) or max_upscale < 1 or not 0 <= stroke_percentile <= 100
            or not 0 < window_fraction <= 1 or not 0 <= uniformity_min <= 1
            or min(min_area_mm2, min_stroke_px, area_fraction, pad_min, pad_strokes) < 0):
        raise ValueError("Invalid preprocessing settings.")
    gray = image.copy() if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    h, w = gray.shape
    border = np.concatenate([gray[0], gray[-1], gray[:,0], gray[:,-1]])
    median = float(np.median(border))
    otsu, light = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    chosen = ("dark" if median > otsu else "light") if polarity == "auto" else polarity
    normalized = gray if chosen == "dark" else 255-gray
    background = light > 0 if chosen == "dark" else light == 0
    window = max(3, int(min(h,w)*window_fraction) | 1)
    closed = cv2.morphologyEx(normalized, cv2.MORPH_CLOSE, np.ones((window, window), np.uint8))
    values = closed[background] if background.any() else closed
    lo, level, hi = np.percentile(values, [5, 50, 95])
    uniformity = float(1 - (hi-lo)/255)
    if threshold is None and uniformity < uniformity_min:
        method = "adaptive"
        mask = cv2.adaptiveThreshold(normalized, 255, cv2.ADAPTIVE_THRESH_MEAN_C,
                                     cv2.THRESH_BINARY_INV, window, adaptive_offset)
    else:
        method = "otsu" if threshold is None else "manual"
        threshold = otsu if threshold is None else threshold
        mask = cv2.threshold(gray, threshold, 255, cv2.THRESH_BINARY_INV
                             if chosen == "dark" else cv2.THRESH_BINARY)[1]
    area = min_area_mm2 / mm_per_px**2 if mm_per_px is not None else area_fraction*h*w
    _, ids, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    remove = stats[:, cv2.CC_STAT_AREA] < area
    remove[0] = False
    mask[remove[ids]] = 0
    if not mask.any() or mask.all():
        raise ValueError("No distinct foreground after threshold and area filtering.")
    stroke, diameter = _stroke(mask, stroke_percentile)
    pad = max(pad_min, math.ceil(stroke*pad_strokes))
    requested = max(1, math.ceil(min_stroke_px/stroke))
    factor = min(requested, max_upscale)
    base = np.pad(mask, pad)
    bg = int(round(level if chosen == "dark" else 255-level))
    signal = np.pad(gray, pad, constant_values=bg)
    if factor > 1:
        signal = cv2.resize(signal, None, fx=factor, fy=factor, interpolation=cv2.INTER_LANCZOS4)
    report = dict(method=method, polarity=chosen, requested_polarity=polarity,
                  width=w, height=h, mm_per_px=mm_per_px, border_median=median, background=bg,
                  uniformity=uniformity, uniformity_min=uniformity_min, window=window,
                  window_fraction=window_fraction, adaptive_offset=adaptive_offset, otsu=otsu,
                  threshold=threshold, min_area_px=area, removed_components=int(remove.sum()),
                  min_area_mm2=min_area_mm2, area_fraction=area_fraction,
                  stroke_px=stroke, diameter_px=diameter, stroke_percentile=stroke_percentile,
                  min_stroke_px=min_stroke_px, scale=factor, max_upscale=max_upscale,
                  pad=pad, pad_min=pad_min, pad_strokes=pad_strokes, capped=requested > factor,
                  warnings=["Stroke enlargement capped."] if requested > factor else [])
    return PreprocessResult(resize_mask(base, factor), signal,
                            Transform(pad, factor, w, h, mm_per_px), report, base)
