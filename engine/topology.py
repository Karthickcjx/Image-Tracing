"""Join checks, optional per-contour symmetry and editable CAD control points."""
import math

import numpy as np
from scipy.spatial import cKDTree
from shapely.geometry import Polygon


def close_gap(points, tolerance):
    """Explicit open chains only. Bridge with a straight closing edge and report its size."""
    p = np.asarray(points, float)
    if len(p) < 3 or not np.isfinite(p).all() or not 0 <= tolerance < math.inf:
        raise ValueError("Invalid open chain or tolerance.")
    gap = math.dist(p[0], p[-1])
    if gap > tolerance:
        raise ValueError(f"Gap of {gap:.6g} mm exceeds tolerance.")
    if gap == 0:
        p = p[:-1]
    if len(p) < 3 or not Polygon(p).is_valid:
        raise ValueError("Closing this gap would create an invalid outline.")
    return p, gap


def symmetry_fit(points, mode, tolerance):
    """Pair ordered vertices. Pointwise bounds also bound corresponding straight edges."""
    p = np.asarray(points, float)
    center = (p.max(axis=0) + p.min(axis=0)) / 2
    q = p - center
    n = len(q)
    if mode in ("mirror x", "mirror y"):
        direction = [-1, 1] if mode == "mirror x" else [1, -1]
        reflected = q * direction
        # Best reverse cyclic pairing in the least-squares sense.
        corr = np.fft.irfft((np.fft.rfft(q, axis=0) *
                             np.fft.rfft(reflected, axis=0)).sum(axis=1), n=n)
        other = reflected[(corr.argmax() - np.arange(n)) % n]
    elif mode == "rotate 180":
        if n % 2:
            return p, dict(mode=mode, applied=False, reason="Uneven vertex count")
        other = -np.roll(q, n//2, axis=0)
    else:
        raise ValueError("Unsupported symmetry mode.")
    residual = float(np.linalg.norm(q-other, axis=1).max())
    candidate = center + (q+other)/2
    ok = residual <= tolerance and Polygon(candidate).is_valid
    return (candidate if ok else p), dict(mode=mode, applied=ok, center=center.tolist(),
        residual_mm=residual, max_change_mm=residual/2 if ok else 0.)


def rebuild(loop):
    """Derive a display and topology mesh from the authoritative CAD segments."""
    from .geometry import sample_segment
    segments = loop["segments"]
    parts, handles = [], []
    epsilon = min(.001, loop["tolerance"] / 32)
    for s in segments:
        part = np.asarray(sample_segment(s, epsilon))
        if len(part) < 2 or not np.isfinite(part).all():
            raise ValueError("Invalid curve.")
        if parts and math.dist(parts[-1][-1], part[0]) > 1e-7:
            raise ValueError("Gap between fitted segments.")
        parts.append(part)
        s["edges"] = len(part)-1
        if "center" in s:
            c = np.array(s["center"])
            axis = np.array(s["major"] if s["type"] == "ellipse" else [s["radius"], 0.])
            handles.extend([c.tolist(), (c+axis).tolist()])
            if s["type"] == "ellipse":
                handles.append((c + axis[::-1]*[-1,1]*s["ratio"]).tolist())
        else:
            handles.extend(s["points"][:-1])
    if math.dist(parts[0][0], parts[-1][-1]) > 1e-7:
        raise ValueError("Fitted outline does not close.")
    vertices = np.vstack([p[:-1] for p in parts])
    if len(vertices) < 3 or Polygon(vertices).exterior.is_ccw != loop["hole"]:
        raise ValueError("Invalid winding or collapsed outline.")
    loop["handles"] = handles
    loop["points"] = vertices.tolist()
    first = segments[0]
    loop["circle"] = (first["center"] + [first["radius"]]
                      if first["type"] == "circle" else None)
    nearest = cKDTree(loop["original"]).query(vertices)[1]
    loop["confidence"] = np.asarray(loop["strength"])[nearest].tolist()


def advanced_loop(points, quality, hole, tolerance, smoothing, sensitivity, g2, symmetry, protected=None):
    from .geometry import fit_contour
    # Image y increases downwards. CAD y increases upwards.
    if Polygon(points).exterior.is_ccw != hole:
        points, quality = points[::-1], quality[::-1]
        if protected:
            protected = [dict(r,index=len(points)-1-r["index"]) for r in protected]
    loop = dict(original=points.tolist(), strength=quality.tolist(), hole=hole,
                tolerance=tolerance)
    work = points
    if symmetry != "off":
        work, loop["symmetry"] = symmetry_fit(points, symmetry, tolerance)
    loop["segments"] = fit_contour(work, tolerance, smoothing=smoothing, sensitivity=sensitivity,
                                   g2=g2, reference=points if work is not points else None,
                                   protected=protected)
    if protected:
        loop["corners"] = protected
    rebuild(loop)
    return loop


def move_handle(loop, index, x, y):
    """Move a shared endpoint or one control point. Recheck against unchanged source."""
    from .geometry import segment_metrics
    segments = loop["segments"]
    for i, s in enumerate(segments):
        count = len(s.get("points", []))-1 if "points" in s else len(loop["handles"])
        if index < count:
            break
        index -= count
    else:
        raise ValueError("Invalid curve control.")
    affected = [s]
    if "points" in s:
        s["points"][index] = [x, y]
        if index == 0:
            segments[i-1]["points"][-1] = [x, y]
            affected.append(segments[i-1])
    elif index == 0:
        s["center"] = [x, y]
    else:
        axis = np.array([x,y]) - s["center"]
        length = float(np.linalg.norm(axis))
        if length <= 1e-8:
            raise ValueError("Zero-length axis.")
        if s["type"] == "circle":
            s["radius"] = length
        elif index == 1:
            s["major"] = axis.tolist()
        else:
            major = np.array(s["major"])
            ratio = float(abs(axis @ (major[::-1]*[-1,1]))/(major @ major))
            if not 0 < ratio <= 1:
                raise ValueError("Minor axis must be positive and no longer than the major axis.")
            s["ratio"] = ratio
    if "symmetry" in loop:
        loop["symmetry"]["edited_after_fit"] = True
    for seg in affected:
        seg["metrics"] = segment_metrics(seg, np.asarray(seg["source"]), loop["tolerance"])
    rebuild(loop)

