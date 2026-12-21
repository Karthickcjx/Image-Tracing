"""Deterministic fitting in millimetres. Source samples define a piecewise linear reference."""
import math

import cv2
import numpy as np
import shapely as sh
from scipy.interpolate import CubicSpline
from scipy.signal import savgol_filter


def _norm(x):
    return np.linalg.norm(x, axis=-1)


def _unit(v):
    return v / max(float(_norm(v)), 1e-14)


def arc_parameters(points):
    """Centre, radius, initial angle and signed sweep through the middle point."""
    p, q, r = np.asarray(points, float)
    m = np.array([q-p, r-p])
    if abs(np.linalg.det(m)) <= 1e-11 * _norm(m).max()**2:
        raise ValueError("Collinear or degenerate arc controls.")
    center = p + np.linalg.solve(2*m, (m*m).sum(axis=1))
    a, b, c = np.arctan2(*(np.array([p, q, r])-center).T[::-1])
    sweep = (c-a) % math.tau
    if (b-a) % math.tau > sweep:
        sweep -= math.tau
    return center, float(_norm(p-center)), a, sweep


def sample_segment(seg, tolerance):
    """Linear interpolation error <= max second derivative * step² / 8."""
    kind = seg["type"]
    if not np.isfinite(tolerance) or tolerance <= 0:
        raise ValueError("Sampling tolerance must be positive.")
    if kind == "line":
        return np.asarray(seg["points"], float)
    if kind == "spline":
        p = np.asarray(seg["points"], float)
        bound = 6 * _norm(np.diff(p, n=2, axis=0)).max()
        n = max(2, math.ceil(math.sqrt(bound/(8*tolerance))))
        t = np.linspace(0, 1, n+1)[:, None]
        u = 1-t
        return np.hstack([u**3, 3*t*u*u, 3*t*t*u, t**3]) @ p
    if kind == "arc":
        center, radius, start, sweep = arc_parameters(seg["points"])
        major = np.array([radius, 0])
    elif kind in ("circle", "ellipse"):
        center = np.asarray(seg["center"])
        major = np.array([seg["radius"], 0]) if kind == "circle" else np.asarray(seg["major"])
        radius = _norm(major)
        start, sweep = 0, -math.tau if seg["clockwise"] else math.tau
    else:
        raise ValueError(f"Unknown curve type {kind}")
    n = max(2 if kind == "arc" else 24, math.ceil(abs(sweep)*math.sqrt(radius/(8*tolerance))))
    angle = np.linspace(start, start+sweep, n+1)[:, None]
    minor = major[::-1]*[-1, 1]*seg.get("ratio", 1)
    coords = center + np.cos(angle)*major + np.sin(angle)*minor
    if kind == "arc":
        coords[[0, -1]] = np.array(seg["points"])[[0, -1]]
    else:
        coords[-1] = coords[0]
    return coords


def _directed(src, dst, limit):
    """Distances to the nearest finite segment plus a continuous upper bound.

    Distance is 1-Lipschitz. For each edge the two endpoint cones intersect
    at height (d0+d1+length)/2. Bisect uncertain edges only. When both ends
    project onto the same convex segment their maximum already bounds it.
    """
    tree = sh.STRtree(sh.linestrings(np.stack([dst[:-1], dst[1:]], axis=1)))

    def query(x):
        (_, idx), distances = tree.query_nearest(sh.points(x), all_matches=False,
                                                 return_distance=True)
        return idx, distances

    index, distances = query(src)
    a, b = src[:-1], src[1:]
    left, right = distances[:-1], distances[1:]
    i, j = index[:-1], index[1:]
    worst = distances.max()
    upper = worst
    for step in range(13):
        cone = (left + right + _norm(a-b))/2
        ambiguous = i != j
        if worst > limit or step == 12:
            upper = max(upper, cone[ambiguous].max(initial=0))
            break
        split = ambiguous & (cone > limit)
        upper = max(upper, cone[ambiguous & ~split].max(initial=0))
        if not split.any():
            break
        a, b = a[split], b[split]
        m = (a+b)/2
        k, d = query(m)
        worst = max(worst, d.max())
        upper = max(upper, worst)
        a, b = np.vstack([a, m]), np.vstack([m, b])
        left, right = np.r_[left[split], d], np.r_[d, right[split]]
        i, j = np.r_[i[split], k], np.r_[k, j[split]]
    return distances, worst, upper


def segment_metrics(segment, source, tolerance):
    """Sample statistics and conservative continuous two-way acceptance test."""
    p = np.asarray(source, float)
    kind = segment["type"]
    if kind == "circle" and sh.Polygon(p).contains(sh.Point(segment["center"])):
        # Each ray hits the contour. Its distance to the circle is the
        # radial residual, extremal at a vertex or the nearest edge foot.
        radius = segment["radius"]
        d = abs(_norm(p-segment["center"])-radius)
        nearest = sh.LineString(p).distance(sh.Point(segment["center"]))
        maximum = hausdorff = upper = max(d.max(), radius-nearest)
    else:
        budget = 0 if kind == "line" else tolerance*.05
        curve = sample_segment(segment, budget or tolerance)
        d, maximum, upper = _directed(p, curve, tolerance-budget)
        _, reverse, bound = _directed(curve, p, tolerance-budget)
        hausdorff = max(maximum, reverse)
        upper = max(upper, bound)+budget
    count = {"circle": 1, "ellipse": 3, "line": 2, "arc": 3, "spline": 4}[kind]
    return dict(max=float(maximum), mean=float(d.mean()), p95=float(np.percentile(d, 95)),
                hausdorff=float(hausdorff), upper_bound=float(upper), nodes=count,
                passed=bool(upper <= tolerance), confidence=float(max(0, 1-hausdorff/tolerance)))


def _prepare(p, smoothing, sensitivity, tolerance):
    # Uniform samples for differential features only. Preserve source indices
    # for hard anchors and verify against the original, unsmoothed boundary.
    closed = np.vstack([p, p[0]])
    s = np.r_[0, np.cumsum(_norm(np.diff(closed, axis=0)))]
    n = len(p)
    step = s[-1]/n
    target = step*np.arange(n)
    uniform = np.column_stack([np.interp(target, s, axis) for axis in closed.T])
    if n < 9:
        return p, list(range(n))
    smooth = savgol_filter(uniform, 7, 3, axis=0, mode="wrap")

    def turn(width):
        v = smooth-np.roll(smooth, width, axis=0)
        v /= np.maximum(_norm(v), 1e-12)[:, None]
        return np.arccos(np.clip((v*np.roll(v, -width, axis=0)).sum(axis=1), -1, 1))

    w = min(max(2, round(tolerance/step)), max(2, n//16))
    score = np.minimum(turn(w)*1.25, turn(2*w))
    peaks = np.flatnonzero((score > np.radians(75-55*sensitivity)) &
                           (score >= np.roll(score, 1)) & (score > np.roll(score, -1)))
    corners = set()
    for i in peaks:
        j = int(np.argmin(abs(s[:-1]-target[i])))
        candidates = np.arange(j-1, j+2) % n
        # Recover the original vertex, including asymmetric sample spacing.
        before = p[candidates-w]-p[candidates]
        after = p[(candidates+w)%n]-p[candidates]
        curvature = (before*after).sum(axis=1)/np.maximum(_norm(before)*_norm(after), 1e-15)
        corners.add(int(candidates[curvature.argmax()]))
    shift = np.column_stack([np.interp(s[:-1], target, axis, period=s[-1])
                             for axis in (smooth-uniform).T])
    # A sparse straight edge can occupy many uniform samples. Anchor its
    # turning vertices and avoid smearing adjacent fine features across it.
    long = np.flatnonzero(np.diff(s) > 4*step)
    endpoints = set()
    for j in long:
        for k in (j, (j+1)%n):
            turn_cos = _unit(p[k]-p[k-1]) @ _unit(p[(k+1)%n]-p[k])
            if turn_cos < np.cos(np.radians(75-55*sensitivity)):
                endpoints.add(int(k))
    if len(long):
        for k in endpoints:
            corners.difference_update({(k-1)%n, (k+1)%n})
        corners.update(endpoints)
        return p.copy(), sorted(corners)
    out = p + shift*np.minimum(smoothing, tolerance*.4/np.maximum(_norm(shift), 1e-12))[:, None]
    out[list(corners)] = p[list(corners)]
    return out, sorted(corners)


def _arc(p):
    # Constrain the centre to the perpendicular bisector so joins are exact.
    chord = p[-1]-p[0]
    normal = _unit(chord[::-1]*[-1, 1])
    half = _norm(chord)/2
    midpoint = (p[0]+p[-1])/2
    offset = p-midpoint
    h = offset @ normal
    if half < 1e-10 or h@h < 1e-14:
        return
    t = h @ ((offset**2).sum(axis=1)-half**2)/(2*(h@h))
    for _ in range(6):
        radius = math.hypot(t, half)
        distances = np.maximum(_norm(offset-t*normal), 1e-12)
        jac = (t-h)/distances - t/radius
        t -= jac @ (distances-radius)/max(jac@jac, 1e-18)
    radius = math.hypot(t, half)
    if radius > half*1e5:
        return
    side = 1 if np.sum(h) > 0 else -1
    through = midpoint + normal*(t+side*radius)
    return dict(type="arc", points=[p[0].tolist(), through.tolist(), p[-1].tolist()])


def _cubic(p, start, end):
    lengths = np.r_[0, np.cumsum(_norm(np.diff(p, axis=0)))]
    t = (lengths/lengths[-1])[:, None]
    u = 1-t
    base = u*u*(1+2*t)*p[0] + t*t*(1+2*u)*p[-1]
    mat = np.column_stack([(3*u*u*t*start).ravel(), (-3*u*t*t*end).ravel()])
    a, b = np.clip(np.linalg.lstsq(mat, (p-base).ravel(), rcond=None)[0],
                   lengths[-1]*.025, lengths[-1]*.8)
    return dict(type="spline", points=np.array([p[0], p[0]+a*start, p[-1]-b*end, p[-1]]).tolist())


def _tls_anchors(p, corners, tolerance):
    """Intersect adjacent orthogonal regression lines at polygon corners."""
    if len(corners) < 3:
        return
    lines = []
    for i, start in enumerate(corners):
        stop = corners[(i+1) % len(corners)]
        span = p[np.arange(start, (stop if stop > start else len(p)+stop)+1) % len(p)]
        center = span.mean(axis=0)
        _, _, basis = np.linalg.svd(span-center, full_matrices=False)
        normal = basis[-1]
        lines.append((normal, center@normal) if abs((span-center)@normal).max() <= tolerance else None)
    for i, j in enumerate(corners):
        if lines[i-1] and lines[i]:
            matrix, rhs = map(np.asarray, zip(lines[i-1], lines[i]))
            if abs(np.linalg.det(matrix)) > .1:
                corner = np.linalg.solve(matrix, rhs)
                if _norm(corner-p[j]) <= tolerance*.5:
                    p[j] = corner


def _checked(seg, source, tolerance):
    seg["source"] = source.tolist()
    seg["metrics"] = segment_metrics(seg, source, tolerance)
    return seg


def _periodic(p, ref, tolerance):
    """A periodic cubic interpolant with adaptive knots, split into exact Bézier spans."""
    knots = np.linspace(0, len(p)-1, 5, dtype=int)
    s = np.r_[0, np.cumsum(_norm(np.diff(p, axis=0)))]
    for _ in range(7):
        spline = CubicSpline(s[knots], p[knots], bc_type="periodic")
        curves, insert = [], []
        for a, b in zip(knots, knots[1:]):
            scale = (s[b]-s[a])/3
            controls = [p[a], p[a]+scale*spline(s[a], 1), p[b]-scale*spline(s[b], 1), p[b]]
            seg = _checked(dict(type="spline", points=np.array(controls).tolist()), ref[a:b+1], tolerance)
            curves.append(seg)
            if not seg["metrics"]["passed"]:
                if b-a < 3:
                    return
                insert.append((a+b)//2)
        if not insert:
            return curves
        knots = np.sort(np.r_[knots, insert])


def _tangent(seg, end):
    p = np.asarray(seg["points"])
    if seg["type"] == "arc":
        center, _, _, sweep = arc_parameters(p)
        return _unit((p[end]-center)[::-1]*[-1, 1])*np.sign(sweep)
    return _unit(p[-1]-p[-2] if end else p[1]-p[0])


def fit_contour(points, tolerance, smoothing=.5, sensitivity=.5, g2=False, reference=None,
                protected=None):
    """Fit an implicitly closed loop. Each returned segment carries its own gate."""
    from .trace import _circle
    p = np.asarray(points, float)
    ref = p if reference is None else np.asarray(reference, float)
    if (p.ndim != 2 or p.shape[1] != 2 or ref.shape != p.shape or not np.isfinite([p, ref]).all()
            or not 0 < tolerance < math.inf or not 0 <= smoothing <= 1 or not 0 <= sensitivity <= 1):
        raise ValueError("Invalid coordinates, tolerance or curve settings.")
    keep = _norm(p-np.roll(p, 1, axis=0)) > 1e-10
    p, ref = p[keep], ref[keep]
    if len(p) < 3 or sh.Polygon(p).area <= 1e-14:
        raise ValueError("Degenerate contour.")
    if not sh.Polygon(p).is_valid or not sh.Polygon(ref).is_valid:
        raise ValueError("Self-intersecting source contour. Inspect the image before fitting.")
    clockwise = not sh.LinearRing(p).is_ccw
    ref = np.vstack([ref, ref[0]])
    if len(p) >= 12:
        center, radius, error = _circle(p)
        if error <= tolerance:
            circle = _checked(dict(type="circle", center=center.tolist(), radius=float(radius),
                                   clockwise=clockwise), ref, tolerance)
            if circle["metrics"]["passed"]:
                return [circle]
        center, axes, angle = cv2.fitEllipse(p.astype(np.float32))
        major, minor = max(axes)/2, min(axes)/2
        theta = np.radians(angle + (90 if axes[0] < axes[1] else 0))
        axis = np.array([np.cos(theta), np.sin(theta)])*major
        if major <= np.ptp(p, axis=0).max() and minor > 1e-9:
            # Avoid sampling an obviously unsuitable conic on every outline.
            if np.max(abs((p-center) @ _unit(axis))) <= major + tolerance:
                ellipse = _checked(dict(type="ellipse", center=list(center), major=axis.tolist(),
                                        ratio=minor/major, clockwise=clockwise), ref, tolerance)
                if ellipse["metrics"]["passed"]:
                    return [ellipse]
    source = p.copy()
    p, corners = _prepare(p, smoothing, sensitivity, tolerance)
    if protected:
        corners = []
        for record in protected:
            i, w = record["index"], record["radius"]
            ids = np.arange(i-w,i+w+1)%len(p)
            p[ids] = source[ids]
            corners.append(i)
        corners.sort()
    else:
        _tls_anchors(p, corners, tolerance)
    n = len(p)
    if g2 and not corners:
        result = _periodic(np.vstack([p, p[0]]), ref, tolerance)
        if result:
            return result
    anchors = corners or [0]
    offset = anchors[0]
    cuts = [j-offset for j in anchors] + [n]
    order = np.arange(offset, offset+n+1) % n
    p, ref = p[order], ref[order]

    def tangent(j):
        width = min(4, max(1, n//20))
        return _unit(p[(j+width)%n]-p[(j-width)%n])

    if protected and any(r["model"] == "semicubical" for r in protected):
        tolerance *= .5

    def split(a, b):
        span = p[a:b+1]
        original = ref[a:b+1]
        # Reserve part of the fit budget for extrapolated anchor uncertainty.
        if b-a < n:
            chord = _unit(p[b]-p[a])
            if abs((original-p[a]) @ (chord[::-1]*[-1, 1])).max() <= tolerance or b-a == 1:
                line = _checked(dict(type="line", points=span[[0,-1]].tolist()), original, tolerance)
                if line["metrics"]["passed"] or b-a == 1:
                    return [line]
            if b-a >= 2:
                arc = _arc(span)
                if arc and _checked(arc, original, tolerance)["metrics"]["passed"]:
                    return [arc]
            if b-a >= 3:
                w = min(4, max(1, (b-a)//5))
                u = _unit(p[a+w]-p[a]) if a in cuts else tangent(a)
                v = _unit(p[b]-p[b-w]) if b in cuts else tangent(b)
                cubic = _checked(_cubic(span, u, v), original, tolerance)
                if cubic["metrics"]["passed"]:
                    return [cubic]
        mid = (a+b)//2
        return split(a, mid) + split(mid, b)

    segments = []
    for a, b in zip(cuts, cuts[1:]):
        segments.extend(split(a, b))
    # Match spline tangents at smooth joins. Retain only revalidated changes.
    boundaries = {tuple(p[j]) for j in cuts if corners}
    for i, seg in enumerate(segments):
        if seg["type"] != "spline":
            continue
        controls = np.asarray(seg["points"])
        for end, neighbor in [(0, segments[i-1]), (-1, segments[(i+1)%len(segments)])]:
            if tuple(controls[end]) in boundaries:
                continue
            direction = _tangent(neighbor, -1 if end == 0 else 0)
            if direction @ _tangent(seg, end) < .85:
                continue
            handle = 1 if end == 0 else -2
            length = _norm(controls[handle]-controls[end])
            controls[handle] = controls[end]+direction*(length if end == 0 else -length)
        candidate = _checked(dict(type="spline", points=controls.tolist()), np.asarray(seg["source"]), tolerance)
        if candidate["metrics"]["passed"]:
            segments[i] = candidate
    return segments
