"""Audit measured open branches without changing any closed part."""
import math

import numpy as np
from shapely import LineString, Polygon


def join(a,b,poly,mask,pad,pitch,limit):
    """Only continue straight strokes. Never jump blank pixels."""
    for u in (a,a[::-1]):
        for v in (b,b[::-1]):
            gap = math.dist(u[-1],v[0])
            if gap>limit:
                continue
            d = np.array([np.subtract(u[-1],u[0]),np.subtract(v[-1],v[0])])
            d /= np.maximum(1e-12,np.linalg.norm(d,axis=1)[:,None])
            if d[0]@d[1]<math.cos(math.radians(28)):
                continue
            if gap:
                step = (np.array(v[0])-u[-1])/gap
                if min(d@step)<.45:
                    continue
                q = np.linspace(u[-1],v[0],math.ceil(2*gap/pitch)+1)
                x,y = (np.floor(q/pitch).astype(int)+pad).T
                if not mask[y,x].all() or not poly.buffer(1e-8).covers(LineString(q)):
                    continue
            path = u+(v if gap else v[1:])
            if not LineString(path).is_simple or path[0]==path[-1]:
                continue
            return float(1-d[0]@d[1]+gap/limit),gap,path


def audit(result,prepared):
    pitch = result.report["pitch"]
    width = result.report["stroke_px"]*pitch
    stones = {p.id:Polygon(p.visible_outline["points"]) for p in result.parts if p.type=="stone"}
    chains,rows = [],[]
    for i,e in enumerate(result.open_curves,1):
        line = LineString(e["points"])
        owner = e["part_id"]
        record = dict(id=i,owner=owner,points=e["points"],length_mm=line.length,action="retain")
        rows.append(record)
        if owner is None:
            record.update(cause="open stroke",evidence="Two free medial endpoints",review=True)
        elif owner not in stones:
            record.update(cause="other",evidence="No stone owner",action="review only",review=True)
            continue
        else:
            poly = stones[owner]
            fraction = line.intersection(poly.boundary.buffer(2*pitch)).length/line.length
            record.update(perimeter_fraction=fraction,outside_mm=line.difference(poly).length)
            if fraction>=.90:
                record.update(cause="possible duplicate perimeter",action="retain for review",
                              evidence="Perimeter proximity cannot distinguish a separate facet from a shared edge",
                              review=True)
            else:
                if not poly.covers(line):
                    line = line.intersection(poly)
                    if line.geom_type!="LineString" or line.length<2*pitch:
                        record.update(cause="other",action="review only",review=True,
                                      evidence="Insufficient continuous interior support")
                        continue
                    record["action"] = "clip to owner"
                record.update(cause="facet candidate",review=line.length<=1.5*width,
                              evidence="Fine medial branch in a connected stone network")
        chains.append(dict(points=list(map(list,line.coords)),part_id=owner,closed=False,
                           layer=e["layer"],sources=[i],joins_mm=[]))
    while True:
        choices = []
        for i,a in enumerate(chains):
            key = a["part_id"]
            if key is None:
                continue
            for j in range(i+1,len(chains)):
                b = chains[j]
                if b["part_id"]==key:
                    candidate = join(a["points"],b["points"],stones[key],prepared.base_mask,
                                     prepared.transform.pad,pitch,width)
                    if candidate:
                        score,gap,path = candidate
                        choices.append((score,i,j,gap,path))
        if not choices:
            break
        _,i,j,gap,path = min(choices)
        a,b = chains[i],chains.pop(j)
        a["points"] = path
        a["sources"].extend(b["sources"])
        a["joins_mm"].extend(b["joins_mm"]+[gap])
    for i,chain in enumerate(chains,1):
        q = chain["points"]
        chain["segments"] = [dict(type="line",points=[a,b]) for a,b in zip(q,q[1:])]
        chain["review"] = any(rows[k-1]["review"] for k in chain["sources"])
        for k in chain["sources"]:
            rows[k-1]["output"] = i
            if len(chain["sources"])>1:
                rows[k-1]["joined"] = "Aligned continuation on measured ink"
    result.open_curves = chains
    result.report["open_audit"] = rows
