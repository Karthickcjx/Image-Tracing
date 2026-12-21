"""Local image decoding, diagnostics and planar perspective correction."""

import cv2
import numpy as np
from PIL import Image, ImageOps


def load_image(path):
    """Return upright RGB pixels and an optional isotropic DPI hint."""
    with Image.open(path) as source:
        dpi = source.info.get("dpi")
        hint = None
        if dpi and len(dpi) == 2:
            x, y = map(float, dpi)
            if 0 < x < np.inf and np.isclose(x, y, rtol=0.001):
                hint = (x + y) / 2
        image = ImageOps.exif_transpose(source)
        if "A" in image.getbands() or "transparency" in image.info:
            rgba = image.convert("RGBA")
            image = Image.new("RGB", rgba.size, "white")
            image.paste(rgba, mask=rgba.getchannel("A"))
        elif image.mode.startswith("I;16"):
            image = Image.fromarray((np.asarray(image) >> 8).astype(np.uint8))
        return np.array(image.convert("RGB")), hint


def quality(rgb):
    """Heuristic capture warnings. Exclude solid backgrounds from focus scoring."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    warnings = []
    if np.ptp(gray) < 40:
        warnings.append("Low contrast. Use a contrasting background.")
    if min(gray.shape) < 500:
        warnings.append("Small image. Verify scale and scan at higher resolution if needed.")
    # Evaluate native-resolution tiles to bound memory on large scans.
    strong, total, clipped = 0, 0, 0
    for row in range(0, len(gray), 512):
        tile = gray[row:row + 512]
        active = cv2.morphologyEx(tile, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) > 8
        total += int(active.sum())
        strong += int((np.abs(cv2.Laplacian(tile, cv2.CV_16S)[active]) > 12).sum())
        clipped += int(((tile[active] >= 254) | (tile[active] <= 1)).sum())
    if not total or strong < 0.05 * total:
        warnings.append("Few sharp edges. Check focus or use a flatbed scan.")
    if total and clipped > 0.4 * total:
        warnings.append(f"{clipped / total:.0%} of edge pixels near black or white. "
                        "For photos, check exposure and use diffuse light.")
    return warnings


def rectify(rgb, corners_px, width_mm, height_mm):
    """Warp a photographed rectangle onto a square-pixel grid, preserving scale."""
    corners = np.asarray(corners_px, np.float32)
    size = np.array([width_mm, height_mm], float)
    if not np.isfinite(size).all() or np.any(size <= 0):
        raise ValueError("Enter positive, finite dimensions.")
    if (corners.shape != (4, 2) or not np.isfinite(corners).all()
            or not cv2.isContourConvex(corners)
            or cv2.contourArea(corners, oriented=True) < 4):
        raise ValueError("Select four corners clockwise, starting at top left.")
    edges = np.linalg.norm(np.roll(corners, -1, axis=0) - corners, axis=1)
    # Preserve the better sampled axis. Fractional last pixels round only the crop.
    pitch = float(np.min(size / edges.reshape(2, 2).mean(axis=0)))
    span = size / pitch
    if span.prod() > 60_000_000 or span.max() >= 32765 or span.min() < 1:
        raise ValueError("Check dimensions or crop the image before rectifying.")
    target = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], float) * span
    transform = cv2.getPerspectiveTransform(corners, target.astype(np.float32))
    output = cv2.warpPerspective(rgb, transform, tuple(np.rint(span).astype(int) + 1),
                                 flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REPLICATE)
    return output, pitch
