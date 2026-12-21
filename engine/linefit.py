"""Fit skeleton chains without moving endpoints shared by graph edges."""
from collections import Counter

import numpy as np
import shapely as sh

from .geometry import (_arc, _checked, _cubic, _prepare, _unit, fit_contour,
                       sample_segment)


def _runs(source: np.ndarray, closed: bool, tolerance: float, advanced: bool,
          smoothing: float, sensitivity: float) -> list[dict]:
    """Reuse periodic corner detection on an open chain by retracing its interior."""
    raw = np.vstack([source, source[0]]) if closed else source
    n = len(raw)-1
    p = raw.copy()
    corners = []
    if advanced and n >= 4:
        periodic = source if closed else np.vstack([source, source[-2:0:-1]])
        prepared, cuts = _prepare(periodic, smoothing, sensitivity, tolerance)
        p[1:n] = prepared[1:n]
        corners = [k for k in cuts if 0 < k < n]

    def split(a: int, b: int) -> list[dict]:
        """Try the simplest endpoint-constrained primitive, then bisect."""
        original = raw[a:b+1]
        span = p[a:b+1]
        if not np.array_equal(span[0], span[-1]):
            line = dict(type="line", points=span[[0,-1]].tolist())
            if _checked(line, original, tolerance)["metrics"]["passed"]:
                return [line]
            if advanced and b-a >= 2:
                arc = _arc(span)
                if arc and _checked(arc, original, tolerance)["metrics"]["passed"]:
                    return [arc]
            if advanced and b-a >= 3:
                width = min(4, max(1, (b-a)//5))
                cubic = _cubic(span, _unit(span[width]-span[0]),
                               _unit(span[-1]-span[-1-width]))
                if _checked(cubic, original, tolerance)["metrics"]["passed"]:
                    return [cubic]
        if b-a == 1:
            raise ValueError("Collapsed centreline span.")
        mid = (a+b)//2
        return split(a, mid) + split(mid, b)

    anchors = [0, *corners, n]
    return [s for a,b in zip(anchors, anchors[1:]) for s in split(a,b)]


def _mesh(loop: dict, segments: list[dict]) -> None:
    """Build an open or periodic display chain and verify every segment join."""
    pieces, controls, quality = [], [], []
    for segment in segments:
        if not segment["metrics"]["passed"]:
            raise ValueError("Failed centreline segment.")
        path = sample_segment(segment, min(.001, loop["tolerance"]/32))
        if pieces and not np.array_equal(pieces[-1][-1], path[0]):
            raise ValueError("Gap between centreline segments.")
        pieces.append(path)
        segment["edges"] = len(path)-1
        quality.extend([segment["metrics"]["confidence"]]*(len(path)-1))
        if "center" in segment:
            center = np.array(segment["center"])
            axis = np.array(segment["major"] if "major" in segment else [segment["radius"],0])
            controls.extend([center.tolist(), (center+axis).tolist()])
            if "major" in segment:
                controls.append((center+axis[::-1]*[-1,1]*segment["ratio"]).tolist())
        else:
            controls.extend(segment["points"][:-1])
    vertices = np.vstack([p[:-1] for p in pieces])
    if loop["closed"]:
        if not np.array_equal(vertices[0], pieces[-1][-1]):
            raise ValueError("Unclosed centreline cycle.")
    else:
        vertices = np.vstack([vertices, pieces[-1][-1]])
        controls.append(vertices[-1].tolist())
        quality.append(quality[-1])
    first = segments[0]
    circle = first["center"] + [first["radius"]] if first["type"] == "circle" else None
    loop.update(points=vertices.tolist(), confidence=quality, segments=segments,
                handles=controls, circle=circle)


def _conflicts(loops: list[dict]) -> set[int]:
    """Return indices crossing away from graph nodes, overlapping or folding back."""
    paths, joins, nodes, bad = [], [], {}, set()
    for i, loop in enumerate(loops):
        p = loop["points"]
        if loop["closed"] != (loop["start"] == loop["end"]):
            raise ValueError("Inconsistent edge closure.")
        if len(p) < (3 if loop["closed"] else 2) or not np.isfinite(p).all():
            raise ValueError("Invalid centreline points.")
        path = sh.LineString(np.vstack([p, p[0]]) if loop["closed"] else p)
        if not path.is_simple or not path.is_valid or path.is_closed != loop["closed"]:
            bad.add(i)
        ends = {loop["start"]: tuple(p[0]), loop["end"]: tuple(p[0 if loop["closed"] else -1])}
        for key, value in ends.items():
            if nodes.setdefault(key, value) != value:
                raise ValueError("Inconsistent centreline junction coordinates.")
        paths.append(path)
        joins.append(ends)
    bounds = [min(.001, edge["tolerance"]/32)
              if any(s["type"] != "line" for s in edge.get("segments", ())) else 0.
              for edge in loops]
    maximum = max(bounds, default=0.)
    tree = sh.STRtree(paths)
    for i, path in enumerate(paths):
        for j in tree.query(path, predicate="dwithin", distance=bounds[i]+maximum):
            if j >= i:
                continue
            shared = {joins[i][k] for k in joins[i].keys() & joins[j].keys()}
            if not shared:
                if path.distance(paths[j]) <= bounds[i]+bounds[j]:
                    bad.update([i, int(j)])
                continue
            hit = path.intersection(paths[j])
            if hit.geom_type not in ("Point", "MultiPoint") or any(
                    tuple(xy) not in shared for xy in sh.get_coordinates(hit)):
                bad.update([i, int(j)])
    return bad


def validate_graph(loops: list[dict]) -> None:
    """Reject missing edges, failed fits, inconsistent joins and new crossings."""
    if not loops:
        raise ValueError("No centreline edges.")
    if any(not s["metrics"]["passed"] or s["metrics"]["upper_bound"] > loop["tolerance"]
           for loop in loops for s in loop["segments"]):
        raise ValueError("Centreline exceeds tolerance.")
    if _conflicts(loops):
        raise ValueError("Centreline crossing or overlap outside a shared junction.")


def fit_graph(graph: dict, mm_per_px: float, tolerance: float, mode: str = "advanced",
              smoothing: float = .5, sensitivity: float = .5) -> list[dict]:
    """Convert pixel chains to millimetres, preserving graph incidence and loop anchors."""
    if (mode not in ("classic","advanced") or not 0 < mm_per_px < np.inf
            or not 0 < tolerance < np.inf or not 0 <= smoothing <= 1 or not 0 <= sensitivity <= 1):
        raise ValueError("Invalid centreline fit parameters.")
    edges = graph["edges"]
    degree = Counter(e[key] for e in edges for key in ("start","end"))
    loops = []
    for edge in edges:
        p = np.asarray(edge["points"], float)*mm_per_px
        closed = edge["closed"]
        width = edge["width"]*mm_per_px
        if p.ndim != 2 or p.shape[1] != 2 or not np.isfinite(p).all() or not 0 < width < np.inf:
            raise ValueError("Invalid centreline input.")
        p = p[np.r_[True, np.any(np.diff(p, axis=0), axis=1)]]
        if len(p) < (3 if closed else 2):
            raise ValueError("Degenerate centreline.")
        loop = dict(start=edge["start"], end=edge["end"], closed=closed, hole=False,
                    original=p.tolist(), stroke_width=width, tolerance=tolerance)
        loops.append(loop)

    # Refuse to silently remove even a small source crossing by simplifying it.
    if _conflicts([dict(loop, points=loop["original"]) for loop in loops]):
        raise ValueError("Invalid centreline source topology.")
    for loop in loops:
        p = np.asarray(loop["original"])
        closed = loop["closed"]
        try:
            if closed and degree[loop["start"]] == 2 and mode == "advanced":
                segments = fit_contour(p, tolerance, smoothing, sensitivity)
            else:
                segments = _runs(p, closed, tolerance, mode == "advanced", smoothing, sensitivity)
            _mesh(loop, segments)
        except ValueError:
            _mesh(loop, _runs(p, closed, tolerance, False, 0, 0))

    # Preserve measured source spans on conflicting edges only. Recheck after
    # each change, since replacing one edge can affect a neighbouring fit.
    restored = set()
    while pending := _conflicts(loops) - restored:
        for i in sorted(pending):
            loop = loops[i]
            raw = np.array(loop["original"])
            if loop["closed"]:
                raw = np.vstack([raw, raw[0]])
            _mesh(loop, [_checked(dict(type="line", points=raw[k:k+2].tolist()),
                                  raw[k:k+2], tolerance) for k in range(len(raw)-1)])
            loop["fallback"] = "source spans"
        restored.update(pending)
    validate_graph(loops)
    return loops
