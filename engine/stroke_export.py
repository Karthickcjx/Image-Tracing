"""Composite clamped Bezier splines, one per part. Verify actual stored controls."""
import json
import math
import numpy as np
from . import scale
from .geometry import arc_parameters
from .export import _check,_same


def composite(segs):
    controls,weights = [],[]
    for seg in segs:
        p = seg["points"]
        weight = 1.
        if seg["type"]=="arc":
            # Elevate the rational quadratic in homogeneous coordinates.
            backwards = tuple(p[0])>tuple(p[-1])
            if backwards:
                p = p[::-1]
            c,_,_,sweep = arc_parameters(p)
            w = math.cos(sweep/2)
            vertex = c+((p[0]+p[-1])/2-c)/w**2
            weight = (1+2*w)/3
            p = np.array([p[0],(p[0]+2*w*vertex)/(3*weight),(p[-1]+2*w*vertex)/(3*weight),p[-1]])
            if backwards:
                p = p[::-1]
        if seg["type"]=="line":
            a,b = p
            p = np.array([a,(2*a+b)/3,(a+2*b)/3,b])
        _check(len(p)==4)
        if controls:
            _same(controls[-1],p[0])
        weights.extend([weight,weight,1.] if controls else [1.,weight,weight,1.])
        controls.extend(p[1:] if controls else p)
    if segs[0]["closed"]:
        _same(controls[0],controls[-1])
    knots = [0.]*4+[float(i) for i in range(1,len(segs)) for _ in range(3)]+[float(len(segs))]*4
    return np.column_stack([controls,np.zeros(len(controls))]),knots,weights


def dxf(path,rows,height,unscaled,fair):
    import ezdxf
    doc = ezdxf.new("R2010",units=ezdxf.units.MM)
    doc.appids.add("FILIGREE")
    model = doc.modelspace()
    for name in sorted({row[0] for row in rows}):
        doc.layers.add(name)
    for layer,closed,q,meta in rows:
        attrs = dict(layer=layer)
        if not closed and (meta.get("id") not in fair or
                           (len(q)==2 and fair[meta["id"]][0]["type"]=="line")):
            points = np.c_[q[:,0],height-q[:,1]]
            obj = (model.add_line(*points,dxfattribs=attrs) if len(points)==2 else
                   model.add_lwpolyline(points,dxfattribs=attrs))
        else:
            segs = fair[meta["id"]]
            s = segs[0]
            if s["type"]=="circle":
                obj = model.add_circle(s["center"],s["radius"],dxfattribs=attrs)
            elif s["type"]=="ellipse":
                obj = model.add_ellipse(s["center"],s["major"],s["ratio"],dxfattribs=attrs)
            else:
                pts,knots,weights = composite(segs)
                if min(weights)<1:
                    obj = model.add_rational_spline(pts,weights,degree=3,knots=knots,dxfattribs=attrs)
                else:
                    obj = model.add_open_spline(pts,degree=3,knots=knots,dxfattribs=attrs)
                obj.closed = closed
        text = json.dumps(meta)
        obj.set_xdata("FILIGREE",[(1000,text[i:i+200]) for i in range(0,len(text),200)])
    if unscaled:
        scale.mark_dxf(doc)
    doc.saveas(path)
    actual = scale.read_dxf(ezdxf.readfile(path),unscaled)
    _check(len(actual)==len(rows))
    for obj,(layer,closed,q,meta) in zip(actual,rows):
        d = obj.dxf
        data = json.loads("".join(t.value for t in obj.get_xdata("FILIGREE")))
        if closed or (meta.get("id") in fair and len(q)>2):
            segs = fair[meta["id"]]
            s = segs[0]
            if s["type"]=="circle":
                _check(obj.dxftype()=="CIRCLE")
                _same(d.center,[*s["center"],0])
                _same(d.radius,s["radius"])
            elif s["type"]=="ellipse":
                _check(obj.dxftype()=="ELLIPSE")
                _same(d.center,[*s["center"],0])
                _same(d.major_axis,[*s["major"],0])
                _same([d.ratio,d.start_param,d.end_param],[s["ratio"],0,math.tau])
            else:
                pts,knots,weights = composite(segs)
                _check(obj.dxftype()=="SPLINE" and obj.closed==closed and d.degree==3)
                _same(obj.weights,weights if min(weights)<1 else [])
                _same(obj.knots,knots)
                _same(obj.control_points,pts)
                if closed:
                    _same(obj.control_points[0],obj.control_points[-1])
        else:
            _check(obj.dxftype()=="LINE" or (obj.dxftype()=="LWPOLYLINE" and not obj.closed and not obj.has_arc))
            points = np.array([list(d.start)[:2],list(d.end)[:2]]) if obj.dxftype()=="LINE" else np.array(obj.get_points("xy"))
            _same(points,np.c_[q[:,0],height-q[:,1]])
        yield d.layer,closed,q,data

