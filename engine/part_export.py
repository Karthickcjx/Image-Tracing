"""One object per part. Stage writes locally until actual read-back succeeds."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import xml.etree.ElementTree as ET

import numpy as np
from shapely import Polygon

from .export import _check, _same, _segments, _rhino_segment, signature
from .trace import validate
from . import scale


def records(result,height):
    polys = {p.id:Polygon(p.outline["points"]) for p in result.parts}
    _check(len(polys)==len(result.parts)>0 and np.isfinite(height) and height>0)
    shown = {p.id:Polygon(p.displayed["points"]) for p in result.parts}
    for part in result.parts:
        validate([part.displayed])
        validate([part.outline])
        poly = polys[part.id]
        parent = min((i for i,q in polys.items() if q.area>poly.area and q.covers(poly)),
                     key=lambda i:(polys[i].area,i),default=None)
        _check(part.parent_id==parent and part.type==part.layer)
        shown_poly = shown[part.id]
        parent = min((i for i,q in shown.items() if q.area>shown_poly.area and q.covers(shown_poly)),
                     key=lambda i:(shown[i].area,i),default=None)
        meta = dict(id=part.id,parent_id=parent,z_order=part.z_order,name=part.name,
                    completed=part.completed and not part.suggestion,ranges_mm=[] if part.suggestion else part.completed_ranges,
                    suggestion_excluded=part.suggestion)
        prediction = result.report.get("ai_preview",{}).get(part.id)
        reviewed = any(f.startswith("user:") for f in part.flags)
        layer = part.layer
        if prediction and not reviewed and prediction["needs_type"]:
            layer = "needs type"
        elif prediction and not reviewed and prediction["top2"][0]["label"]!="space":
            layer = prediction["top2"][0]["label"]
        group = result.report.get("groups",{}).get(part.id)
        if group:
            meta["group"] = group
            layer = group
        if part.displayed.get("component_fit"):
            meta["inference"] = part.displayed["component_fit"]
            meta["reviewed"] = "accepted" in part.flags
        if "edge_ids" in part.displayed:
            meta["edge_ids"] = part.displayed["edge_ids"]
        yield layer,True,np.array(part.displayed["points"]),meta
    for i,f in enumerate(result.open_curves):
        xy = np.array(f["points"])
        _check(len(xy)>=2 and np.isfinite(xy).all() and not np.array_equal(xy[0],xy[-1])
               and (f["part_id"] in polys or (f["part_id"] is None and f["layer"]=="centrelines")))
        meta = dict(name=f"{f['layer']}_{i+1:03}",parent_id=f["part_id"])
        if "edge_ids" in f:
            meta.update(id=-i-1,edge_ids=f["edge_ids"])
        yield f["layer"],False,xy,meta


def svg(path,rows,height,unscaled,fair=None):
    from .export import _svg_element,_verify_path
    original = {}
    lo = np.vstack([r[2] for r in rows]).min(0)
    hi = np.vstack([r[2] for r in rows]).max(0)
    w,h = hi-lo
    root = ET.Element("svg",xmlns="http://www.w3.org/2000/svg",width=f"{w}mm",height=f"{h}mm",
                      viewBox=f"{lo[0]} {lo[1]} {w} {h}",fill="none",stroke="black",
                      **{"stroke-width":".025"})
    for layer in sorted({r[0] for r in rows}):
        group = ET.SubElement(root,"g",id=layer)
        for key,closed,q,meta in rows:
            if key==layer:
                if fair and meta.get("id") in fair:
                    el = _svg_element(group,fair[meta["id"]])
                    el.set("data-part",json.dumps(meta))
                    original[meta["id"]] = q
                    continue
                ET.SubElement(group,"polygon" if closed else "polyline",
                    points=" ".join(f"{x},{y}" for x,y in q),attrib={"data-part":json.dumps(meta)})
    if unscaled:
        scale.mark_svg(root)
    ET.ElementTree(root).write(path,encoding="utf-8")
    read = ET.parse(path).getroot()
    _check(all(read.get(k)==root.get(k) for k in ("width","height","data-units")))
    _same(list(map(float,read.get("viewBox").split())),[*lo,w,h])
    for group in read:
        for el in group:
            if fair and not el.tag.endswith("polyline"):
                meta = json.loads(el.get("data-part"))
                seq = fair[meta["id"]]
                if el.tag.endswith("path"):
                    _verify_path(el,seq)
                else:
                    expected = _svg_element(ET.Element("g"),seq)
                    _check(el.tag.endswith("}"+expected.tag) and all(el.get(k)==v for k,v in expected.attrib.items()))
                yield group.get("id"),seq[0]["closed"],original[meta["id"]],meta
                continue
            yield group.get("id"),el.tag.endswith("polygon"),np.fromstring(
                el.get("points").replace(","," "),sep=" ").reshape(-1,2),json.loads(el.get("data-part"))


def dxf(path,rows,height,unscaled):
    import ezdxf
    doc = ezdxf.new("R2010",units=ezdxf.units.MM)
    doc.appids.add("FILIGREE")
    for layer in sorted({r[0] for r in rows}):
        doc.layers.add(layer)
    for layer,closed,q,meta in rows:
        obj = doc.modelspace().add_lwpolyline(np.c_[q[:,0],height-q[:,1]],close=closed,
                                            dxfattribs={"layer":layer})
        text = json.dumps(meta)
        obj.set_xdata("FILIGREE",[(1000,text[i:i+200]) for i in range(0,len(text),200)])
    if unscaled:
        scale.mark_dxf(doc)
    doc.saveas(path)
    read = ezdxf.readfile(path)
    for obj in scale.read_dxf(read,unscaled):
        q = np.array(obj.get_points("xy"))
        yield obj.dxf.layer,obj.closed,np.c_[q[:,0],height-q[:,1]],json.loads(
            "".join(t.value for t in obj.get_xdata("FILIGREE")))


def rhino(path,rows,height,unscaled,fair=None):
    import rhino3dm as r
    doc = r.File3dm()
    doc.Settings.ModelUnitSystem = r.UnitSystem.Millimeters
    layers = {key:doc.Layers.AddLayer(key,(0,0,0,255)) for key in sorted({r[0] for r in rows})}
    for layer,closed,q,meta in rows:
        attrs = r.ObjectAttributes()
        attrs.Name = meta["name"]
        attrs.LayerIndex = layers[layer]
        attrs.SetUserString("Filigree",json.dumps(meta))
        pts = [r.Point3d(x,height-y,0) for x,y in q]
        if fair and meta.get("id") in fair:
            segments = fair[meta["id"]]
            if len(segments)==1:
                c = _rhino_segment(r,segments[0])
            else:
                c = r.PolyCurve()
                for seg in segments:
                    _check(c.Append(_rhino_segment(r,seg)))
            _check(c.IsValid and c.IsClosed==closed)
        else:
            c = r.PolylineCurve(pts+pts[:int(closed)])
        doc.Objects.AddCurve(c,attrs)
    if unscaled:
        scale.mark_rhino(doc)
    _check(doc.Write(str(path),7))
    read = r.File3dm.Read(str(path))
    for obj in scale.read_rhino(read,unscaled):
        c = obj.Geometry
        _check(c.IsValid)
        meta = json.loads(obj.Attributes.GetUserString("Filigree"))
        if fair and meta.get("id") in fair:
            key = meta["id"]
            pieces = c.Explode() if isinstance(c,r.PolyCurve) else [c]
            _check(len(pieces)==len(fair[key]) and c.IsClosed==fair[key][0]["closed"])
            for piece,seg in zip(pieces,fair[key]):
                _same(signature(piece),signature(_rhino_segment(r,seg)))
            q = next(xy for _,closed,xy,m in rows if m.get("id")==key)
            yield read.Layers[obj.Attributes.LayerIndex].Name,c.IsClosed,q,meta
            continue
        pts = [c.Point(i) for i in range(c.PointCount-int(c.IsClosed))]
        yield (read.Layers[obj.Attributes.LayerIndex].Name,c.IsClosed,
               np.array([[p.X,height-p.Y] for p in pts]),json.loads(obj.Attributes.GetUserString("Filigree")))


def export_parts(path,result,height,*,source=None):
    path,authorization = scale.authorize(path,source,result.report["pitch"])
    unscaled = authorization["units"]=="unitless"
    writer = {".svg":svg,".dxf":dxf,".3dm":rhino}.get(path.suffix.lower())
    if not writer:
        raise ValueError("Choose SVG, DXF or 3DM.")
    rows = sorted(records(result,height),key=lambda row:row[0])
    with TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp)/path.name
        kwargs = {}
        if result.report.get("edges_fitted"):
            from .strokes import resolve,sample_loop
            fair = {}
            for part in result.parts:
                refs = part.displayed.get("edge_ids")
                if not refs:
                    raise ValueError("An edited loop has no shared edges. Rebuild the network before export.")
                seq = resolve(result.report["edges_fitted"],refs)
                _same(sample_loop(seq),part.displayed["points"])
                fair[part.id] = _segments(dict(segments=seq),0 if writer is svg else height)
            for i,detail in enumerate(result.open_curves):
                if detail.get("edge_ids"):
                    seq = resolve(result.report["edges_fitted"],detail["edge_ids"])
                    _same(np.vstack([sample_loop(seq),seq[-1]["points"][-1]]),detail["points"])
                    fair[-i-1] = _segments(dict(segments=seq,closed=False),0 if writer is svg else height)
            if writer is dxf:
                from .stroke_export import dxf as fitted_dxf
                writer = fitted_dxf
            kwargs["fair"] = fair
        elif writer is rhino:
            from .smooth import sample, scaled
            fair = {}
            for part in result.parts:
                segs = part.displayed.get("fair_segments")
                if segs:
                    pitch = result.report["pitch"]
                    _same(sample(scaled(segs,1/pitch))*pitch,part.displayed["points"])
                    fair[part.id] = _segments(dict(segments=segs),height)
            kwargs["fair"] = fair
        actual = list(writer(staged,rows,height,unscaled,**kwargs))
        _check(len(rows)==len(actual))
        for (layer,closed,xy,meta),(key,state,coords,data) in zip(rows,actual):
            _check((layer,closed,meta)==(key,state,data))
            _same(xy,coords)
            if closed:
                _check(Polygon(coords).is_valid)
        report = staged.with_suffix(staged.suffix+".report.json")
        preview = result.report.get("ai_preview",{})
        report.write_text(json.dumps(dict(units=authorization["units"],scale_source=authorization,
            ai_summary=dict(preview_count=len(preview),model_versions=sorted({v["version"] for v in preview.values()}),
                ai_labelled=sum(not v["needs_type"] and v["top2"][0]["label"]!="space"
                                and i not in result.report.get("groups",{}) for i,v in preview.items()),
                accepted_count=sum("accepted AI type" in p.flags for p in result.parts),
                group_count=len(set(result.report.get("groups",{}).values())),
                accepted_ids=[p.id for p in result.parts if "accepted AI type" in p.flags],
                unresolved=[r[3]["id"] for r in rows if r[0]=="needs type" and r[1]],
                user_reviewed=[p.id for p in result.parts if any(f.startswith("user:") for f in p.flags)]),
            outline_position=result.report.get("outline_position","Region boundary"),
            units_note=authorization["units_note"],round_trip=True,source_y_down=True,
            height_mm=None if unscaled else height,
            working_grid_note="All mm-labelled diagnostics are provisional grid values only." if unscaled else None,
            exported_objects=[r[3] for r in rows],**result.data()),allow_nan=False),encoding="utf8")
        staged.replace(path)
        report.replace(path.with_suffix(path.suffix+".report.json"))
    return path
