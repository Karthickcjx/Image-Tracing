"""Deterministic medial graph in native pixel-edge coordinates."""
from collections import Counter
import math

import cv2
import numpy as np
from scipy.ndimage import map_coordinates

from .preprocess import PreprocessResult


def _adjacency(coords: np.ndarray) -> dict[int, set[int]]:
    """Keep diagonals only when no axial two-step route exists."""
    ids = {tuple(p): i for i, p in enumerate(coords.tolist())}
    adj = {i: set() for i in ids.values()}
    for (x, y), i in ids.items():
        for dx, dy in ((1,0), (0,1), (1,1), (-1,1)):
            j = ids.get((x+dx,y+dy))
            if j is not None and not (dx and dy and ((x+dx,y) in ids or (x,y+dy) in ids)):
                adj[i].add(j)
                adj[j].add(i)
    return adj


def _paths(adj: dict[int, set[int]]) -> list[list[int]]:
    """Walk each undirected link once, leaving pure cycles for the second pass."""
    visited = set()
    chains = []
    for i in sorted(adj, key=lambda j: (len(adj[j]) == 2, j)):
        for j in sorted(adj[i]):
            if (i,j) in visited:
                continue
            path = [i]
            a, b = i, j
            while True:
                visited.update(((a,b), (b,a)))
                path.append(b)
                if b == i or len(adj[b]) != 2:
                    break
                a,b = b,next(iter(adj[b] - {a}))
            chains.append(path)
    return chains


def _clean(adj: dict, xy: np.ndarray, widths: np.ndarray, prune: float) -> tuple:
    """Contract short junction links, then iteratively remove short terminal spurs."""
    clusters = Counter(i for i in adj if len(adj[i]) >= 3)
    merges, cuts = 0, []
    while True:
        chains = _paths(adj)
        degrees = Counter(node for p in chains for node in (p[0], p[-1]))
        choices, candidates = [], []
        for path in chains:
            a,b = path[0], path[-1]
            if a == b:
                continue
            length = float(np.linalg.norm(np.diff(xy[path],axis=0),axis=1).sum())
            width = float(np.median(widths[path]))
            if min(degrees[a], degrees[b]) >= 3 and length <= width:
                # Thinning can leave a solid 2x2 block at an X crossing.
                # Only collapse shared neighbours when they are junctions.
                shared = (adj[a] & adj[b]) - set(path)
                if any(len(adj[j]) < 3 for j in shared) or (len(path) == 3 and b in adj[a]):
                    continue
                choices.append((length, path))
            elif min(degrees[a], degrees[b]) == 1 and max(degrees[a], degrees[b]) >= 3:
                if length < prune*width:
                    branch = path if degrees[a] == 1 else path[::-1]
                    candidates.append((length, branch, width))
        if choices:
            _, path = min(choices)
            a,b = path[0], path[-1]
            count = clusters[a]+clusters[b]+len(path)-2
            xy[a] = (xy[a]*clusters[a]+xy[b]*clusters[b]+xy[path[1:-1]].sum(axis=0))/count
            clusters[a] = count
            adj[a].remove(path[1])
            for j in adj[b] - {path[-2]}:
                adj[j].remove(b)
                adj[j].add(a)
                adj[a].add(j)
            for j in path[1:]:
                del adj[j]
            merges += 1
            continue
        if not candidates:
            return chains, merges, cuts
        length, branch, width = min(candidates)
        cuts.append(dict(endpoint=xy[branch[0]].tolist(), length=length, width=width))
        adj[branch[-1]].remove(branch[-2])
        for j in branch[:-1]:
            del adj[j]


def _correct(p: np.ndarray, gray: np.ndarray, binary: np.ndarray,
             width: float, closed: bool, endpoints: tuple[bool, bool]) -> np.ndarray:
    """Locate flanking edge crossings along normals and restore eroded flat ends."""
    n = len(p)
    span = min(max(1, round(width)), max(1, (n-1)//2))
    indices = np.arange(n)
    def at(i: np.ndarray) -> np.ndarray:
        return p[i % n if closed else i.clip(0,n-1)]
    tangent = at(indices+span)-at(indices-span)
    tangent /= np.maximum(np.linalg.norm(tangent,axis=1,keepdims=True),1e-9)
    normal = tangent[:,::-1]*[-1,1]
    # Quarter-pixel samples extend past both edges of a typical stroke.
    distances = np.arange(0, width+2, .25)
    offsets = np.r_[-distances[:0:-1], distances]
    q = p[:,None,:]+normal[:,None,:]*offsets[None,:,None]
    samples = map_coordinates(gray, q.T[::-1], order=1, mode="nearest").T
    middle = len(distances)-1
    level = (samples[:,middle]+np.maximum(samples[:,:middle].min(1),
                                          samples[:,middle+1:].min(1)))*.5
    def crossing(side: np.ndarray) -> np.ndarray:
        k = np.argmax(side < level[:,None], axis=1)
        i = np.arange(n)
        a,b = side[i,k-1], side[i,k]
        return np.where(k>0, (k-1+np.clip((a-level)/np.maximum(a-b,1e-8),0,1))*.25, 0.)
    left,right = crossing(samples[:,middle::-1]), crossing(samples[:,middle:])
    shift = np.where((left>0)&(right>0), (right-left)/2, 0.)
    # Bound displacement to half a grid diagonal, avoiding branch switches.
    out = p + normal * shift.clip(-math.sqrt(.5), math.sqrt(.5))[:,None]
    if not closed:
        for idx, sign, terminal in [(0,-1,endpoints[0]), (-1,1,endpoints[1])]:
            if not terminal:
                out[idx] = p[idx]
                continue
            direction = sign*tangent[idx]
            ray = out[idx] + distances[:,None]*direction
            ink = map_coordinates(binary,ray.T[::-1],order=1,mode="constant")
            end = int(np.argmax(ink < 128))
            if end:
                out[idx] += direction*max(0., distances[end]-width/2)
    return out


def _safe_corrections(edges: list[dict], original: list[np.ndarray],
                      halvings: int = 8) -> dict[int, float]:
    """Backtrack only conflicting subpixel shifts, keeping shared nodes fixed."""
    from .linefit import _conflicts
    proposed = [np.asarray(edge["points"]) for edge in edges]
    # A junction centroid can sit beyond the last measured points on its
    # incident arms. First undo only the adjacent normal shifts. This avoids
    # moving unaffected parts of long strokes when the arms swap order.
    bad = _conflicts(edges)
    local = {}
    for i in sorted(bad):
        edge = edges[i]
        if edge["closed"] or len(edge["points"]) < 3:
            continue
        for key, k in (("start",1),("end",-2)):
            if any(i != j and edge[key] in (edges[j]["start"],edges[j]["end"]) for j in bad):
                edge["points"][k] = original[i][k].tolist()
                local[i] = 0.
    if not bad or not _conflicts(edges):
        return local
    for i in local:
        edges[i]["points"] = proposed[i].tolist()
    factors = {}
    for step in range(halvings+2):
        bad = _conflicts(edges)
        if not bad:
            return factors
        if step == halvings+1:
            break
        for i in sorted(bad):
            factor = factors.get(i, 1.)/2 if step < halvings else 0.
            factors[i] = factor
            edges[i]["points"] = (original[i]+factor*(proposed[i]-original[i])).tolist()
    raise ValueError("Skeleton contains crossings outside shared junctions.")


def graph(prepared: PreprocessResult, prune_length: float = 2.) -> dict:
    """Thin ink, prune terminal branches below prune_length local widths and refine."""
    if not 0 <= prune_length < math.inf:
        raise ValueError("Expected non-negative spur length.")
    mask = prepared.binary_mask
    skeleton = cv2.ximgproc.thinning(mask)
    y,x = np.nonzero(skeleton)
    xy = np.column_stack([x,y]).astype(float)
    adj = _adjacency(xy)
    dt = cv2.distanceTransform(mask, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    raw = 2*dt[y,x]
    # Correct the centre-to-centre diameter for odd-width ridges.
    ridge = ((np.maximum(dt[y-1,x],dt[y+1,x]) < raw/2) |
             (np.maximum(dt[y,x-1],dt[y,x+1]) < raw/2))
    widths = raw-ridge
    transform = prepared.transform
    scale = transform.scale
    pixels = np.column_stack([transform.to_original(xy+.5), raw/scale])
    gray = prepared.grayscale.astype(np.float32)
    if prepared.report["polarity"] == "dark":
        gray = 255-gray
    paths, merges, cuts = _clean(adj, xy, widths, prune_length)
    if not paths:
        raise ValueError("No continuous skeleton edges.")
    edges, original = [], []
    for path in paths:
        a,b = path[0],path[-1]
        closed = a == b
        if closed:
            path = path[:-1]
        p = xy[path]
        width = float(np.median(widths[path]))
        refined = _correct(p, gray, mask, width, closed, (len(adj[a])==1, len(adj[b])==1))
        if closed and len(adj[a]) >= 3:
            refined[0] = p[0]
        original.append(transform.to_original(p+.5))
        edges.append(dict(start=a, end=b, closed=closed, width=width/scale,
                          points=transform.to_original(refined+.5).tolist()))
    factors = _safe_corrections(edges, original)
    corrections = np.concatenate([np.linalg.norm(np.asarray(e["points"])-p, axis=1)
                                  for e,p in zip(edges,original)])
    for cut in cuts:
        cut["endpoint"] = transform.to_original(np.array(cut["endpoint"])+.5).tolist()
        cut["length"] /= scale
        cut["width"] /= scale
    # Recompute short terminal branches after normal correction. Report any
    # that crossed the threshold only after correction, without re-pruning.
    remaining = []
    for index, edge in enumerate(edges):
        degrees = sorted(len(adj[edge[k]]) for k in ("start", "end"))
        if degrees[0] == 1 and degrees[1] >= 3:
            length = float(np.linalg.norm(np.diff(edge["points"],axis=0),axis=1).sum())
            if length < prune_length*edge["width"]:
                remaining.append(dict(edge=index, length=length, width=edge["width"],
                                      reason="Below spur limit after correction"))
    report = dict(endpoints=sum(len(v)==1 for v in adj.values()),
                  junctions=sum(len(v)>=3 for v in adj.values()), merged=merges,
                  isolated_pixels=sum(not v for v in adj.values()), pruned=cuts,
                  prune_length=prune_length, remaining_candidates=remaining,
                  reduced_corrections=[dict(edge=i,factor=factors[i]) for i in sorted(factors)],
                  skeleton_pixels=pixels.tolist(), correction_max_px=float(max(corrections)),
                  correction_mean_px=float(np.mean(corrections)))
    return dict(edges=edges, report=report)
