"""Transactional edits on a Parts session. Keep source evidence separate from edits."""
from copy import deepcopy
from shapely import LineString, Polygon, Point
from shapely.ops import split, substring

from .parts import Part, TYPES, curve, descriptors, hierarchy


def accept_depth(parts):
    """Only explicit completions constrain the proposed back-to-front order."""
    from graphlib import CycleError,TopologicalSorter
    lookup = {p.id:p for p in parts}
    behind = {p.id:set() for p in parts}
    for p in parts:
        for front in p.displayed.get("front_ids",[]):
            if front not in lookup:
                raise ValueError("The proposed foreground was edited. Review the overlap again.")
            behind[front].add(p.id)
    try:
        for key in TopologicalSorter(behind).static_order():
            for back in behind[key]:
                lookup[key].z_order = max(lookup[key].z_order,lookup[back].z_order+1)
    except CycleError:
        raise ValueError("Conflicting stacking. Reject the opposing hidden edge first.") from None


def replace_shape(p,poly):
    if poly.geom_type!="Polygon" or poly.is_empty or poly.interiors or not poly.is_valid:
        raise ValueError("Edit must produce a single simple closed outline without holes.")
    p.outline = p.visible_outline = curve(poly.exterior.coords)
    p.inferred,p.completed_ranges,p.completed = [],[],False
    p.descriptors = descriptors(poly)
    p.flags = ["manual boundary"]
    p.review,p.risks = ["BOUNDARY","TYPE","TOPOLOGY"],{}
    p.confidence = .5


def redraw(poly,path):
    if len(path)<3:
        raise ValueError("Mark the start, at least one replacement point and the end.")
    ring = LineString(poly.exterior)
    a,b = [ring.project(Point(path[i])) for i in (0,-1)]
    if abs(a-b)<1e-8:
        raise ValueError("Choose two distinct positions on the outline.")
    if a>b:
        a,b,path = b,a,path[::-1]
    if b-a<=ring.length/2:
        return Polygon(list(substring(ring,0,a).coords)+path[1:-1]+list(substring(ring,b,ring.length).coords))
    return Polygon(list(substring(ring,a,b).coords)+path[1:-1])


class History:
    def __init__(self,result,record=None):
        self.record = record
        self.result = result
        self.undo_stack,self.redo_stack = [],[]
        self.audit = []
        result.report["edits"] = self.audit

    def restore(self,redo=False):
        src,dst = (self.redo_stack,self.undo_stack) if redo else (self.undo_stack,self.redo_stack)
        if src:
            if self.record:
                self.record(self.result,src[-1],dict(action="redo" if redo else "undo"))
            dst.append(self.result)
            self.result = src.pop()
            self.audit.append(dict(action="redo" if redo else "undo"))
            self.result.report["edits"] = self.audit

    def edit(self,action,ids,value=None):
        work = deepcopy(self.result)
        lookup = {p.id:p for p in work.parts}
        if not ids or any(i not in lookup for i in ids):
            raise ValueError("Select a part.")
        p = lookup[ids[0]]
        poly = Polygon(p.displayed["points"])
        removed = set()
        if action in ("repair ink","keep ink"):
            from .ink import decide
            decide(work,p.id,action=="repair ink")
        elif action in ("group","ungroup") and len(ids)>1:
            groups = work.report.setdefault("groups",{})
            for key in ids:
                groups.pop(key,None)
            if action=="group":
                groups.update(dict.fromkeys(ids,value))
            else:
                work.report.setdefault("rejected_groups",[]).append(sorted(ids))
        elif action=="rename" and str(value).strip():
            p.name = str(value).strip()
        elif action=="relabel" and value in TYPES:
            p.type = p.layer = value
            p.flags = [f for f in p.flags if f!="user: space"] + ["user: type"]
        elif action=="space":
            p.flags = [f for f in p.flags if not f.startswith("user:")] + ["user: space"]
        elif action=="visibility":
            p.visible = not p.visible
        elif action=="delete":
            removed.update(ids)
            work.open_curves = [e for e in work.open_curves if e["part_id"] not in removed]
        elif action=="merge":
            if len(ids)!=2:
                raise ValueError("Select two touching or overlapping parts.")
            q = lookup[ids[1]]
            replace_shape(p,poly.union(Polygon(q.displayed["points"])))
            removed.add(q.id)
            for e in work.open_curves:
                if e["part_id"]==q.id:
                    e["part_id"] = p.id
        elif action=="split":
            pieces = split(poly,LineString(value)).geoms
            if len(pieces)!=2:
                raise ValueError("Draw a cut through the part exactly once.")
            replace_shape(p,pieces[0])
            new_id = max(lookup)+1
            other = Part(new_id,{}, {},type=p.type,layer=p.layer,name=f"{p.name}_split",z_order=p.z_order)
            replace_shape(other,pieces[1])
            work.parts.append(other)
            for e in work.open_curves:
                if e["part_id"]==p.id:
                    line = LineString(e["points"])
                    if pieces[1].intersection(line).length>pieces[0].intersection(line).length:
                        e["part_id"] = new_id
        elif action=="redraw":
            replace_shape(p,redraw(poly,value))
        elif action in ("accept","reject") and p.completed:
            if action=="reject":
                p.outline = p.visible_outline
                p.completed,p.inferred,p.completed_ranges = False,[],[]
                p.review = [s for s in p.review if s!="COMPLETED"]
            p.flags = [s for s in p.flags if s not in ("inferred","accepted") and not s.startswith("DO NOT TRUST")]
            p.flags.append("accepted" if action=="accept" else "rejected")
            if action=="accept" and p.outline.get("front_ids"):
                accept_depth(work.parts)
        elif action in ("front","back"):
            levels = [s.z_order for s in work.parts]
            p.z_order = max(levels)+1 if action=="front" else min(levels)-1
        else:
            raise ValueError("Select an eligible part and supply a valid edit.")
        work.parts = [q for q in work.parts if q.id not in removed]
        if action in ("space","relabel"):
            p.flags = [f for f in p.flags if f!="accepted AI type"]
            proposal = self.result.report.get("ai_preview",{}).get(p.id)
            if proposal and proposal["top2"][0]["label"]==("space" if action=="space" else value):
                p.flags.append("accepted AI type")
                work.report.setdefault("accepted_ai",{})[p.id] = proposal
            else:
                work.report.get("accepted_ai",{}).pop(p.id,None)
        if action in ("group","ungroup","merge","split","redraw","delete"):
            work.report.pop("group_suggestions",None)
        for key in removed:
            work.report.get("groups",{}).pop(key,None)
        if action in ("delete","merge","split","redraw","reject","front","back","repair ink") or (
                action=="accept" and p.outline.get("front_ids")):
            polys = hierarchy(work.parts)
            work.adjacency,work.overlap = [],[]
            from shapely import STRtree
            tree = STRtree(polys)
            for i,a in enumerate(polys):
                for j in sorted(tree.query(a,predicate="dwithin",distance=2*work.report["pitch"])):
                    if i>=j or a.contains(polys[j]) or polys[j].contains(a):
                        continue
                    pair = sorted([work.parts[i],work.parts[j]],key=lambda q:q.z_order)
                    edge = [q.id for q in pair]
                    work.adjacency.append(edge)
                    if pair[0].z_order!=pair[1].z_order:
                        work.overlap.append(edge)
        if self.record:
            preview = self.result.report.get("ai_preview",{})
            proposal = next((g for g in self.result.report.get("group_suggestions",[])
                             if g["ids"]==sorted(ids)),None)
            self.record(self.result,work,dict(action=action,ids=list(ids),value=value,group_suggestion=proposal,
                        suggestions={key:preview[key] for key in ids if key in preview}))
        self.undo_stack.append(self.result)
        self.redo_stack.clear()
        self.result = work
        self.audit.append(dict(action=action,ids=list(ids),value=value))
        self.result.report["edits"] = self.audit
