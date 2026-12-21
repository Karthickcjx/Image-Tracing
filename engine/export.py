"""Native CAD export. Geometry is expressed in millimetres, y down before conversion."""
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

import numpy as np

from .geometry import arc_parameters
from . import scale


def _check(condition):
    if not condition:
        raise ValueError("Export round-trip failed: check dimensions, layers and closure.")


def _same(a, b):
    _check(np.shape(a) == np.shape(b) and np.allclose(a, b, atol=1e-7, rtol=0))


def _segments(loop: dict, flip_height: float) -> list[dict]:
    """Map fitted geometry to file coordinates without closing open graph edges."""
    closed = loop.get("closed", True)
    if loop.get("segments"):
        segments = loop["segments"]
        if any(not s["metrics"]["passed"] for s in segments):
            raise ValueError("Cannot export failed curve fits. Review segments first.")
    elif loop.get("circle"):
        x, y, radius = loop["circle"]
        segments = [dict(type="circle", center=[x, y], radius=radius, clockwise=True)]
    else:
        segments = [dict(type="polygon", points=loop["points"])]

    result = []
    for s in segments:
        kind = s["type"]
        _check(kind in ("arc", "circle", "ellipse", "line", "spline", "polygon"))
        if kind in ("circle", "ellipse", "polygon"):
            _check(closed and len(segments) == 1)
        seg = dict(s, closed=closed)
        for name in ("points", "center", "major"):
            if name in s:
                p = np.array(s[name], dtype=float)
                _check(np.isfinite(p).all() and p.shape[-1] == 2)
                if flip_height:
                    p[..., 1] = (0 if name == "major" else flip_height) - p[..., 1]
                seg[name] = p
        if kind in ("circle", "ellipse"):
            seg["sign"] = (-1 if s.get("clockwise") else 1) * (-1 if flip_height else 1)
        result.append(seg)
    for i, s in enumerate(result):
        if (i or closed) and s["type"] in ("arc", "line", "spline"):
            _same(s["points"][0], result[i-1]["points"][-1])
    return result


def _dxf(path, shapes, height, unscaled=False):
    import ezdxf

    doc = ezdxf.new("R2010", units=ezdxf.units.MM)
    doc.header["$MEASUREMENT"] = 1
    for name, color in (("OUTER", 7), ("INNER", 4)):
        doc.layers.add(name, color=color)
    if any(layer == "CENTRELINE" for layer, _ in shapes):
        doc.layers.add("CENTRELINE", color=7)
    model = doc.modelspace()
    for layer, segments in shapes:
        for s in segments:
            kind, points = s["type"], s.get("points")
            attrs = {"layer": layer}
            if kind == "polygon":
                model.add_lwpolyline(points, close=True, dxfattribs=attrs)
            elif kind == "line":
                model.add_line(*points, dxfattribs=attrs)
            elif kind == "spline":
                model.add_open_spline([(x, y, 0) for x, y in points], degree=3, dxfattribs=attrs)
            elif kind == "ellipse":
                attrs["extrusion"] = (0, 0, s["sign"])
                model.add_ellipse(s["center"], s["major"], s["ratio"], dxfattribs=attrs)
            else:
                # DXF arcs sweep CCW in object coordinates. A negative normal
                # reflects the local x axis while keeping the directed endpoints.
                if kind == "arc":
                    center, radius, _, sweep = arc_parameters(points)
                    sign = 1 if sweep > 0 else -1
                else:
                    center, radius, sign = s["center"], s["radius"], s["sign"]
                attrs["extrusion"] = (0, 0, sign)
                origin = (sign*center[0], center[1])
                if kind == "circle":
                    model.add_circle(origin, radius, dxfattribs=attrs)
                else:
                    angles = [math.degrees(math.atan2(y, sign*x)) for x, y in points[[0,-1]]-center]
                    model.add_arc(origin, radius, *angles, dxfattribs=attrs)
    if unscaled:
        scale.mark_dxf(doc)
    doc.saveas(path)

    check = ezdxf.readfile(path)
    actual = scale.read_dxf(check,unscaled)
    expected = [(layer, s) for layer, segments in shapes for s in segments]
    _check(len(actual) == len(expected))
    for entity, (layer, s) in zip(actual, expected):
        kind, d = s["type"], entity.dxf
        _check(d.layer == layer and entity.dxftype() == ("LWPOLYLINE" if kind == "polygon" else kind.upper()))
        if kind == "polygon":
            _check(entity.closed)
            _same(entity.get_points("xy"), s["points"])
        elif kind == "circle":
            _same(tuple(entity.ocs().to_wcs(d.center)), [*s["center"], 0])
            _same([d.radius, d.extrusion.z], [s["radius"], s["sign"]])
        elif kind == "ellipse":
            _same(tuple(d.center), [*s["center"], 0])
            _same(tuple(d.major_axis), [*s["major"], 0])
            _same([d.extrusion.z, d.ratio, d.start_param, d.end_param], [s["sign"], s["ratio"], 0, math.tau])
        elif kind == "spline":
            _check(d.degree == 3 and not len(entity.weights))
            _same(entity.knots, [0]*4+[1]*4)
            _same(entity.control_points, [[x, y, 0] for x, y in s["points"]])
        elif kind == "arc":
            center, radius, _, sweep = arc_parameters(s["points"])
            _same(tuple(entity.ocs().to_wcs(d.center)), [*center, 0])
            _same([d.radius, d.extrusion.z], [radius, np.sign(sweep)])
            _same([tuple(entity.start_point), tuple(entity.end_point)],
                  [[x, y, 0] for x, y in s["points"][[0,-1]]])
        else:
            _same([tuple(d.start), tuple(d.end)], [[x, y, 0] for x, y in s["points"]])


def _rhino_segment(r, s):
    kind = s["type"]
    if kind in ("circle", "ellipse"):
        center = r.Point3d(*s["center"], 0)
        if kind == "circle":
            curve = r.ArcCurve(r.Circle(center, s["radius"]))
            if s["sign"] < 0:
                curve.Reverse()
            return curve
        x, y = s["major"]
        plane = r.Plane(center, r.Vector3d(x, y, 0), r.Vector3d(-y*s["sign"], x*s["sign"], 0))
        radius = math.hypot(x, y)
        return r.NurbsCurve.CreateFromEllipse(r.Ellipse(plane, radius, radius*s["ratio"]))
    p = [r.Point3d(x, y, 0) for x, y in s["points"]]
    if kind == "polygon":
        return r.PolylineCurve(p + p[:1])
    if kind == "line":
        return r.LineCurve(*p)
    if kind == "arc":
        return r.ArcCurve(r.Arc(*p))
    return r.NurbsCurve.Create(False, 3, p)


def _rhino(path, shapes, height, unscaled=False):
    import rhino3dm as r

    doc = r.File3dm()
    doc.Settings.ModelUnitSystem = r.UnitSystem.Millimeters
    layers = {
        "OUTER": doc.Layers.AddLayer("OUTER", (0, 0, 0, 255)),
        "INNER": doc.Layers.AddLayer("INNER", (0, 140, 160, 255)),
    }
    if any(layer == "CENTRELINE" for layer, _ in shapes):
        layers["CENTRELINE"] = doc.Layers.AddLayer("CENTRELINE", (0, 0, 0, 255))
    for layer, segments in shapes:
        attrs = r.ObjectAttributes()
        attrs.LayerIndex = layers[layer]
        if len(segments) == 1:
            curve = _rhino_segment(r, segments[0])
        else:
            curve = r.PolyCurve()
            for seg in segments:
                _check(curve.Append(_rhino_segment(r, seg)))
        _check(curve.IsValid and curve.IsClosed == segments[0]["closed"])
        doc.Objects.AddCurve(curve, attrs)
    if unscaled:
        scale.mark_rhino(doc)
    if not doc.Write(str(path), 7):
        raise OSError("Could not write Rhino file")

    check = r.File3dm.Read(str(path))
    objects = scale.read_rhino(check,unscaled)
    _check(len(objects) == len(shapes))
    for obj, (layer, segments) in zip(objects, shapes):
        curve = obj.Geometry
        _check(check.Layers[obj.Attributes.LayerIndex].Name == layer and curve.IsValid)
        _check(curve.IsClosed == segments[0]["closed"])
        pieces = curve.Explode() if isinstance(curve, r.PolyCurve) else [curve]
        _check(len(pieces) == len(segments))
        for piece, seg in zip(pieces, segments):
            expected = _rhino_segment(r, seg)
            _check(type(piece) is type(expected))
            # Homogeneous control vertices and knots uniquely define the curve,
            # including the rational quadratic representation of ellipses.
            def signature(c):
                nc = c.ToNurbsCurve()
                values = [nc.Degree, nc.Points.Count, *nc.Knots]
                for i in range(nc.Points.Count):
                    ok, p = nc.Points.GetPoint4d(i)
                    _check(ok)
                    values.extend([p.X, p.Y, p.Z, p.W])
                return values
            _same(signature(piece), signature(expected))

def _svg_element(group, segments):
    s = segments[0]
    if s["type"] == "circle":
        x, y = s["center"]
        return ET.SubElement(group, "circle", cx=str(x), cy=str(y), r=str(s["radius"]))
    if s["type"] == "ellipse":
        x, y = s["center"]
        radius = np.linalg.norm(s["major"])
        angle = math.degrees(math.atan2(*s["major"][::-1]))
        return ET.SubElement(group, "ellipse", cx=str(x), cy=str(y), rx=str(radius),
                             ry=str(radius*s["ratio"]), transform=f"rotate({angle} {x} {y})")
    if s["type"] == "polygon":
        return ET.SubElement(group, "polygon", points=" ".join(f"{x},{y}" for x, y in s["points"]))
    commands = ["M", *s["points"][0]]
    for seg in segments:
        points = seg["points"]
        if seg["type"] == "arc":
            _, radius, _, sweep = arc_parameters(points)
            commands.extend(["A", radius, radius, 0, int(abs(sweep)>math.pi), int(sweep>0), *points[-1]])
        elif seg["type"] == "line":
            commands.extend(["L", *points[-1]])
        else:
            commands.extend(["C", *points[1:].flatten()])
    if s["closed"]:
        commands.append("Z")
    return ET.SubElement(group, "path", d=" ".join(map(str, commands)))


def _verify_path(shape, segments):
    """Read the emitted absolute SVG command subset back in document units."""
    tokens = iter(shape.get("d", "").split())
    _check(next(tokens, None) == "M")
    start = np.array([float(next(tokens)), float(next(tokens))])
    current = start
    for s in segments:
        points = s["points"]
        _same(current, points[0])
        command = next(tokens, None)
        _check(command == {"line": "L", "arc": "A", "spline": "C"}[s["type"]])
        if command == "A":
            rx, ry, rotation, large, positive = [float(next(tokens)) for _ in range(5)]
            center, radius, _, sweep = arc_parameters(points)
            _same([rx, ry, rotation], [radius, radius, 0])
            _check(large == int(abs(sweep) > math.pi) and positive == int(sweep > 0))
        if command == "C":
            _same([float(next(tokens)) for _ in range(4)], points[1:3].flatten())
        current = np.array([float(next(tokens)), float(next(tokens))])
        _same(current, points[-1])
    if segments[0]["closed"]:
        _same(current, start)
        _check(next(tokens, None) == "Z")
    _check(not list(tokens))


def _svg(path, shapes, height, unscaled=False):
    def right(s):
        if s["type"] == "circle":
            return s["center"][0] + s["radius"]
        if s["type"] == "ellipse":
            x, y = s["major"]
            return s["center"][0]+math.hypot(x, y*s["ratio"])
        if s["type"] == "arc":
            center, radius, first, sweep = arc_parameters(s["points"])
            if (-first*np.sign(sweep)) % math.tau <= abs(sweep):
                return center[0]+radius
        return s["points"][:, 0].max()

    width = max(right(s) for _, segments in shapes for s in segments)+0.1
    root = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", width=f"{width}mm",
                      height=f"{height}mm", viewBox=f"0 0 {width} {height}",
                      fill="none", stroke="black", attrib={"stroke-width": "0.05"})
    groups = {name: ET.SubElement(root, "g", id=name) for name in ("OUTER", "INNER")}
    if any(layer == "CENTRELINE" for layer, _ in shapes):
        groups["CENTRELINE"] = ET.SubElement(root, "g", id="CENTRELINE")
    for layer, segments in shapes:
        _svg_element(groups[layer], segments)
    if unscaled:
        scale.mark_svg(root)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)

    check = ET.parse(path).getroot()
    _check(all(check.get(k) == root.get(k) for k in ("width", "height", "viewBox", "data-units")))
    actual = [(group.get("id"), shape) for group in check for shape in group]
    _check(len(actual) == len(shapes))
    for (layer, shape), (name, segments) in zip(actual, shapes):
        _check(layer == name)
        if segments[0]["type"] in ("line", "arc", "spline"):
            _check(shape.tag.endswith("}path"))
            _verify_path(shape, segments)
        else:
            expected = _svg_element(ET.Element("g"), segments)
            _check(shape.tag.endswith("}"+expected.tag) and shape.attrib == expected.attrib)


def _graph_metadata(edges: list[dict]) -> list[dict]:
    """Record graph topology and widths in file order, including DXF entity counts."""
    from .geometry import segment_metrics
    from .linefit import _mesh, validate_graph
    validate_graph(edges)
    metadata = []
    for edge in edges:
        # Never rely on cached fit flags or display points after a project reload.
        rebuilt = dict(edge)
        spans = [dict(s, metrics=segment_metrics(s, s["source"], edge["tolerance"]))
                 for s in edge["segments"]]
        _mesh(rebuilt, spans)
        if not np.array_equal(rebuilt["points"], edge["points"]):
            raise ValueError("Centreline geometry no longer matches its validated graph.")
        width = float(edge["stroke_width"])
        if not math.isfinite(width) or width <= 0:
            raise ValueError("Centreline stroke width must be positive and finite.")
        metadata.append(dict(start=int(edge["start"]), end=int(edge["end"]),
                             closed=bool(edge["closed"]), stroke_width_mm=width,
                             segment_count=len(edge["segments"])))
    return metadata


def export(path: str | Path, loops: list[dict], height_mm: float, report: dict | None = None, *, source=None) -> Path:
    """Publish validated outlines or graph edges only after reading back the staged file."""
    path,authorization = scale.authorize(path,source,(report or {}).get("mm_per_px"))
    unscaled = authorization["units"]=="unitless"
    report = dict(report or {},scale_source=authorization,units_note=authorization["units_note"])
    writer = {".dxf": _dxf, ".3dm": _rhino, ".svg": _svg}.get(path.suffix.lower())
    if unscaled:
        report["working_grid_note"] = "All mm-labelled diagnostics are provisional grid values only."
        report["mm_per_px"] = None
        report["width_mm"] = None
    if not writer or not loops or not np.isfinite(height_mm) or height_mm <= 0:
        raise ValueError("Choose a DXF, SVG or 3DM file and trace the image first.")
    edges = [loop for loop in loops if "stroke_width" in loop]
    if any(not loop.get("closed", True) and "stroke_width" not in loop for loop in loops):
        raise ValueError("Open centreline requires graph metadata.")
    if edges:
        report = dict(report or {}, centreline_edges=_graph_metadata(edges))
    shapes = []
    for loop in loops:
        segments = _segments(loop, 0 if writer == _svg else height_mm)
        layer = "CENTRELINE" if "stroke_width" in loop else "INNER" if loop["hole"] else "OUTER"
        shapes.append((layer, segments))
    shapes.sort(key=lambda s: s[0], reverse=True)  # Match SVG group order.
    with TemporaryDirectory(dir=path.parent) as folder:
        staged = Path(folder) / path.name
        writer(staged, shapes, height_mm,unscaled)
        if report is not None:
            sidecar = staged.with_name(path.name + ".report.json")
            data = dict(report, units=authorization["units"], round_trip_passed=True,
                        loop_count=sum(bool(loop.get("closed", True)) for loop in loops))
            sidecar.write_text(json.dumps(data, indent=2, allow_nan=False), encoding="utf-8")
        staged.replace(path)
        if report is not None:
            sidecar.replace(path.with_name(sidecar.name))
    return path




