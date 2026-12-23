"""Preserve contacts with the current drawing during a proposed ink edit."""
import numpy as np
import shapely as sh

from .geometry import sample_segment
from .strokes import sample_loop


def _line(seq):
    return sh.LineString(np.vstack([sample_loop(seq),sample_segment(seq[-1],.0002)[-1]]))


def _joined_ends(a,b):
    return {(i,j) for i in (0,-1) for j in (0,-1) if a.coords[i]==b.coords[j]}


def safe_contacts(data,before,after,changes,separated=()):
    # Include both the visible fit and retained hidden-edge alternatives.
    # Redraw, split and merge can replace graph references with plain loops.
    active = set()
    fixed = [sh.LineString(f["points"]) for f in data.open_curves]
    for part in data.parts:
        for loop in (part.visible_outline,part.outline):
            active.update(map(abs,loop.get("edge_ids",[])))
        if not part.displayed.get("edge_ids"):
            fixed.append(sh.LinearRing(part.displayed["points"]))
    if not active.issuperset(changes):
        return False
    fixed.extend(_line(before[i-1]["segments"]) for i in active.difference(changes))
    tree = sh.STRtree(fixed)
    pairs = {}
    for i in changes:
        old = _line(before[i-1]["segments"])
        new = _line(after[i-1]["segments"])
        # Search both positions. A detached branch no longer intersects new.
        for j in set(tree.query(old,predicate="intersects")) | set(tree.query(new,predicate="intersects")):
            other = fixed[j]
            if new.crosses(other) or not new.intersection(other).equals(old.intersection(other)):
                return False
        for j,(a,b) in pairs.items():
            was,now = old.intersection(a),new.intersection(b)
            if separated and separated[0] in (i,j) and {i,j}.issubset(separated):
                if not now.is_empty or (not was.is_empty and was.geom_type!="Point"):
                    return False
            elif now.length or new.crosses(b):
                return False
            elif not was.equals(now):
                # Two spans of the same wall may move their common node
                # together. Both must keep exactly that endpoint incidence.
                if (was.geom_type!="Point" or now.geom_type!="Point" or
                        not _joined_ends(old,a) or _joined_ends(old,a)!=_joined_ends(new,b)):
                    return False
        pairs[i] = old,new
    return True
