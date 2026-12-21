"""Classical scan tracer. Pixel centres are half a pixel from the image edges."""

import cv2
import numpy as np
from scipy.ndimage import gaussian_filter1d, map_coordinates
from scipy.spatial import cKDTree
from shapely import STRtree
from shapely.geometry import Point, Polygon, box


def _refine(image, points):
    # OpenCV follows the foreground on the right in image coordinates.
    tangent = np.roll(points, -2, axis=0) - np.roll(points, 2, axis=0)
    normal = tangent[:, ::-1] * [-1, 1]
    normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1)
    offsets = np.arange(-2, 2.01, 0.25)
    xy = points[:, None, :] + offsets[None, :, None] * normal[:, None, :]
    profile = map_coordinates(image, [xy[..., 1], xy[..., 0]], order=1, mode="nearest")
    # Interpolate the gradient peak with a parabola. Ignore competing edges
    # further than 1.5 px from this foreground boundary.
    gradient = gaussian_filter1d(profile[:, 2:] - profile[:, :-2], 1.25, axis=1)
    i = np.arange(len(points))
    k = gradient[:, 1:-1].argmax(axis=1) + 1
    a, b, c = (gradient[i, k + delta] for delta in (-1, 0, 1))
    shift = np.clip((c - a) / np.maximum(2 * (2 * b - a - c), 1e-6), -0.5, 0.5)
    distance = offsets[k + 1] + 0.25 * shift
    strength = np.clip(b / 35, 0, 1)
    monotonicity = np.clip((profile[:, -1] - profile[:, 0]) /
                           np.maximum(abs(np.diff(profile)).sum(axis=1), 1), 0, 1)
    quality = strength * monotonicity
    refined = points + normal * np.where(b > 1, distance, 0)[:, None]
    # Smooth staircase noise along straights while retaining high-curvature tips.
    smooth = gaussian_filter1d(refined, 1.2, axis=0, mode="wrap")
    keep = np.linalg.norm(smooth - refined, axis=1) > 0.45
    smooth[keep] = refined[keep]
    return smooth, quality


def _circle(points):
    origin = points.mean(axis=0)
    centred = points - origin
    matrix = np.column_stack((2 * centred, np.ones(len(points))))
    centre = origin + np.linalg.lstsq(matrix, (centred**2).sum(axis=1), rcond=None)[0][:2]
    radii = np.linalg.norm(points - centre, axis=1)
    radius = radii.mean()
    error = abs(radii - radius).max()
    return centre, radius, error


def _fit(points, tolerance):
    centre, radius, error = _circle(points)
    source = Polygon(points)
    if (len(points) >= 12 and error <= min(tolerance, radius * 0.05)
            and source.contains(Point(centre))):
        # Also supply editable display vertices with bounded chord sagitta.
        count = max(48, int(np.ceil(np.pi * np.sqrt(2 * radius / tolerance))))
        angle = np.linspace(0, 2 * np.pi, count, endpoint=False)
        if not source.exterior.is_ccw:
            angle *= -1
        vertices = centre + radius * np.column_stack((np.cos(angle), np.sin(angle)))
        return vertices, [*centre.tolist(), float(radius)], error

    epsilon = tolerance
    for _ in range(5):
        fit = cv2.approxPolyDP(points.astype(np.float32), epsilon, True).reshape(-1, 2)
        if len(fit) >= 3:
            polygon = Polygon(fit)
            error = polygon.exterior.hausdorff_distance(source.exterior)
            if polygon.is_valid and error <= tolerance:
                return fit, None, error
        epsilon /= 2
    return points, None, 0


def _contains(a, b):
    """Compare two boundaries exactly, including native CAD circles."""
    polygon, circle = a
    other, other_circle = b
    if circle and other_circle:
        gap = np.hypot(circle[0] - other_circle[0], circle[1] - other_circle[1])
        if abs(circle[2] - other_circle[2]) <= gap <= circle[2] + other_circle[2]:
            raise ValueError("Circles overlap or touch. Reduce the tolerance.")
        return gap + other_circle[2] < circle[2]
    if circle or other_circle:
        x, y, radius = circle or other_circle
        poly = other if circle else polygon
        centre = Point(x, y)
        maximum = np.linalg.norm(np.asarray(poly.exterior.coords) - [x, y], axis=1).max()
        if poly.exterior.distance(centre) <= radius <= maximum:
            raise ValueError("A circle intersects another outline. Reduce the tolerance.")
        return maximum < radius if circle else maximum > radius and poly.contains(centre)
    if polygon.exterior.intersects(other.exterior):
        raise ValueError("Outlines overlap or touch. Change the threshold or tolerance.")
    return polygon.contains(other)


def validate(loops):
    """Reject invalid closed geometry or changed hole nesting before export."""
    if loops and "stroke_width" in loops[0]:
        from .linefit import validate_graph
        return validate_graph(loops)
    if not loops:
        raise ValueError("No outlines found. Check the threshold, polarity and minimum area.")
    shapes = []
    for loop in loops:
        points = np.asarray(loop["points"])
        if len(points) < 3 or not np.isfinite(points).all():
            raise ValueError("Each outline needs at least three finite points.")
        polygon = Polygon(points)
        circle = loop.get("circle")
        if circle is not None and (not np.isfinite(circle).all() or circle[2] <= 0):
            raise ValueError("Invalid circle.")
        if not polygon.is_valid or polygon.area <= 0:
            raise ValueError("An outline crosses itself. Adjust the threshold or minimum area.")
        shapes.append((polygon, circle))
    bounds = []
    for polygon, circle in shapes:
        if circle:
            x, y, radius = circle
            bounds.append(box(x-radius, y-radius, x+radius, y+radius))
        else:
            bounds.append(polygon.envelope)
    tree = STRtree(bounds)
    for i, shape in enumerate(shapes):
        depth = sum(_contains(shapes[j], shape) for j in tree.query(bounds[i]) if i != j)
        if bool(depth % 2) != loops[i]["hole"]:
            raise ValueError("A cutout is misplaced. Check nesting and tolerance.")


def trace(gray: np.ndarray, mm_per_px: float, tolerance: float, threshold: int | None = None,
          polarity: str = "auto", min_area: float = .05, mode: str = "classic",
          smoothing: float = .5, sensitivity: float = .5, g2: bool = False,
          symmetry: str = "off", preprocess: bool = False, min_stroke_px: float = 3.,
          max_upscale: int = 8, interpretation: str = "standard",
          gap_mm: float = 0., prune_length: float = 2., corners: bool = False, stable_tips: bool = False) -> dict:
    """Trace in source millimetres. Optional recovery never replaces a valid native fit."""
    options = dict(min_area=min_area, mode=mode, smoothing=smoothing,
                   sensitivity=sensitivity, g2=g2, symmetry=symmetry, corners=corners)
    if stable_tips:
        if interpretation!="standard" or mode!="advanced":
            raise ValueError("Tip review requires Advanced Standard.")
        options["stable_tips"] = True
    if interpretation not in ("standard", "centreline", "region", "auto"):
        raise ValueError("Unknown input interpretation.")
    if not preprocess and interpretation == "standard":
        return _trace(gray, mm_per_px, tolerance, threshold, polarity, **options)
    from dataclasses import replace
    from .preprocess import preprocess as prepare, resize_mask
    prepared = prepare(gray, mm_per_px, polarity=polarity, min_area_mm2=min_area,
                       threshold=threshold, min_stroke_px=min_stroke_px, max_upscale=max_upscale)
    report = prepared.report
    from .regions import suggest, region_trace
    decision = suggest(prepared)
    used = decision["suggested"] if interpretation == "auto" else interpretation
    report.update(decision, requested=interpretation, used=used)
    if used != "standard":
        if used == "region":
            result = region_trace(prepared, tolerance, gap_mm, options)
            report["applied_scale"] = result["regions"]["scale"]
        else:
            from .centreline import graph
            from .linefit import fit_graph
            network = graph(prepared, prune_length=prune_length)
            loops = fit_graph(network, mm_per_px, tolerance, mode=mode,
                              smoothing=smoothing, sensitivity=sensitivity)
            validate(loops)
            result = dict(loops=loops, graph=network["report"], warnings=[],
                          threshold=report["threshold"] or 0,
                          max_error=max(s["metrics"]["hausdorff"] for l in loops for s in l["segments"]))
            report["applied_scale"] = prepared.transform.scale
        report.update(selected=used, applied_pad=prepared.transform.pad)
        result["preprocess"] = report
        result["warnings"].extend(report["warnings"])
        return result
    attempts = report["attempts"] = []
    native = gray if gray.ndim == 2 else cv2.cvtColor(gray, cv2.COLOR_RGB2GRAY)
    for factor in [0, *range(prepared.transform.scale, max_upscale+1)]:
        try:
            if factor == 0:
                result = _trace(native, mm_per_px, tolerance, threshold, polarity, **options)
            else:
                transform = replace(prepared.transform, scale=factor)
                mask = (prepared.binary_mask if factor == prepared.transform.scale else
                        resize_mask(prepared.base_mask, factor))
                result = _trace(mask, mm_per_px/factor, tolerance, None, "light",
                                transform=transform, **options)
            if any(not s["metrics"]["passed"] for loop in result["loops"]
                   for s in loop.get("segments", [])):
                raise ValueError("Failed fit")
        except ValueError as exc:
            attempts.append(dict(scale=factor or 1, path="mask" if factor else "native",
                                 failure=str(exc)))
            continue
        report.update(selected="mask" if factor else "native", applied_scale=factor or 1,
                      applied_pad=prepared.transform.pad if factor else 0)
        result["preprocess"] = report
        result["warnings"].extend(report["warnings"])
        if factor:
            result["warnings"].append("Automatic mask recovery. Inspect border and thin details.")
            if stable_tips:
                result["warnings"].append("Native tip checks unavailable after mask recovery.")
        return result
    raise ValueError(f"Preprocessing failed after {len(attempts)} attempts: {attempts[-1]['failure']}")


def _trace(gray: np.ndarray, mm_per_px: float, tolerance: float, threshold: int | None,
           polarity: str, min_area: float, mode: str, smoothing: float,
           sensitivity: float, g2: bool, symmetry: str, transform=None, corners=False, stable_tips: bool = False) -> dict:
    """Return closed contours in mm, with edge quality scores (not probabilities)."""
    if gray.ndim != 2 or gray.dtype != np.uint8 or gray.size == 0:
        raise ValueError("Expected a nonempty 8-bit grayscale image.")
    if (not np.isfinite([mm_per_px, tolerance, min_area]).all()
            or min(mm_per_px, tolerance) <= 0 or min_area < 0):
        raise ValueError("Check scale, tolerance and minimum area.")
    if mode not in ("classic", "advanced"):
        raise ValueError("Choose classic or advanced fitting.")
    if polarity not in ("auto", "dark", "light"):
        raise ValueError("Choose auto, dark or light foreground.")
    if threshold is not None and not 0 <= threshold <= 255:
        raise ValueError("Threshold must be between 0 and 255.")
    if stable_tips and transform is None:
        return _outlines(gray, mm_per_px, tolerance, threshold, polarity, min_area, mode,
                         smoothing, sensitivity, g2, symmetry, transform, False, True)
    if corners and mode == "advanced" and transform is None:
        from .corners import prefer
        standard = _trace(gray, mm_per_px, tolerance, threshold, polarity, min_area, mode,
                          smoothing, sensitivity, g2, symmetry)
        try:
            candidate = _outlines(gray, mm_per_px, tolerance, threshold, polarity, min_area, mode,
                                  smoothing, sensitivity, g2, symmetry, transform, True)
        except ValueError as exc:
            standard["corner_review"] = str(exc)
            return standard
        return prefer(gray, mm_per_px, standard, candidate, polarity, threshold)
    return _outlines(gray, mm_per_px, tolerance, threshold, polarity, min_area, mode,
                     smoothing, sensitivity, g2, symmetry, transform, False)


def _outlines(gray: np.ndarray, mm_per_px: float, tolerance: float, threshold: int | None,
              polarity: str, min_area: float, mode: str, smoothing: float, sensitivity: float,
              g2: bool, symmetry: str, transform, corners: bool, stable_tips: bool = False) -> dict:
    """Extract the fixed mask and fit one complete candidate for topology validation."""
    smooth = cv2.GaussianBlur(gray, (5, 5), 0.8)
    level, mask = cv2.threshold(smooth, threshold or 0, 255,
                                cv2.THRESH_OTSU if threshold is None else cv2.THRESH_BINARY)
    border = np.concatenate((mask[[0, -1]].ravel(), mask[:, [0, -1]].ravel()))
    if polarity == "dark" or (polarity == "auto" and border.mean() > 127):
        mask = cv2.bitwise_not(mask)
    else:
        smooth = cv2.bitwise_not(smooth)
    image = smooth.astype(np.float32)
    contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    warnings = []
    if mask[0].any() or mask[-1].any() or mask[:, 0].any() or mask[:, -1].any():
        raise ValueError("Foreground touches the frame. Add a clear margin or change polarity.")
    if mm_per_px > tolerance:
        warnings.append("Pixel spacing exceeds fit tolerance. Verify dimensions against a reference.")
    loops = []
    worst = 0
    for contour in contours:
        area = cv2.contourArea(contour, oriented=True)
        if len(contour) < 5 or abs(area) * mm_per_px**2 < min_area:
            continue
        raw = contour[:, 0].astype(float)
        protected = []
        if corners and mode == "advanced" and transform is None:
            from .corners import candidates, recover
            protected = candidates(raw, gray)
            # Require independent support on both sides. Reject corners whose
            # tangent windows would share samples with neighbouring vertices.
            protected = [r for r in protected if all(
                min(abs(r["index"]-s["index"]), len(raw)-abs(r["index"]-s["index"])) >= 2*16
                for s in protected if s is not r)]
        refined, quality = _refine(image, raw)
        if stable_tips:
            from .tips import stabilize
            refined, protected, review = stabilize(gray,image,raw,refined,mm_per_px,tolerance)
        elif protected:
            refined = recover(raw, refined, protected)
            if protected and any(r["fallback"] for r in protected):
                warnings.append("Corner extrapolation exceeded the sanity limit. Used the raw vertex.")
        points = (refined + 0.5) * mm_per_px if transform is None else transform.to_mm(refined + .5)
        if mode == "advanced":
            from .topology import advanced_loop
            loop = advanced_loop(points, quality, area > 0, tolerance, smoothing,
                                 sensitivity, g2, symmetry, protected)
            if stable_tips:
                loop["tips"] = review
            loops.append(loop)
            worst = max(worst, *(s["metrics"]["hausdorff"] for s in loop["segments"]))
            continue
        vertices, circle, error = _fit(points, tolerance)
        nearest = cKDTree(points).query(vertices)[1]
        scores = quality[nearest]
        loops.append(dict(points=vertices.tolist(), hole=area > 0,
                          confidence=scores.tolist(), circle=circle))
        worst = max(worst, float(error))
    validate(loops)
    if any(not s["metrics"]["passed"] for loop in loops for s in loop.get("segments", [])):
        warnings.append("Failed fit. Review red segments before export.")
    if any(min(loop["confidence"]) < 0.5 for loop in loops):
        warnings.append("Weak or ambiguous edges detected. Review before export.")
    return dict(loops=loops, threshold=level, max_error=worst, warnings=warnings)
