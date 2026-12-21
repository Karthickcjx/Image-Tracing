import xml.etree.ElementTree as ET

import ezdxf
import pytest
import rhino3dm as r

from engine.export import export


def mixed():
    pieces = [dict(type="line", points=[[1, 1], [1, 9]]),
              dict(type="spline", points=[[1, 9], [3, 12], [7, 12], [9, 9]]),
              dict(type="arc", points=[[9, 9], [13, 5], [9, 1]]),
              dict(type="line", points=[[9, 1], [1, 1]])]
    oval = dict(type="ellipse", center=[4, 4], major=[1.5, .5], ratio=.45, clockwise=False)
    circle = dict(type="circle", center=[7, 6], radius=.8, clockwise=False)
    for s in [*pieces, oval, circle]:
        s["metrics"] = {"passed": True}
    return [dict(hole=False, segments=pieces), dict(hole=True, segments=[oval]),
            dict(hole=True, segments=[circle]), dict(hole=True, points=[[2,7],[3,7],[3,8]])]


@pytest.mark.parametrize("ext", ["dxf","svg","3dm"])
def test_native_curves(tmp_path, ext):
    path = tmp_path / ("mixed."+ext)
    export(path, mixed(), 15, source=dict(method="Synthetic",mm_per_px=1.))
    if ext == "dxf":
        pieces = list(ezdxf.readfile(path).modelspace())
        assert [e.dxftype() for e in pieces] == ["LINE","SPLINE","ARC","LINE","ELLIPSE","CIRCLE","LWPOLYLINE"]
        assert tuple(pieces[2].start_point) == pytest.approx((9, 6, 0))
        assert pieces[2].dxf.radius == pytest.approx(4)
        assert pieces[4].dxf.extrusion.z == -1
    elif ext == "3dm":
        doc = r.File3dm.Read(str(path))
        pieces = list(doc.Objects)[0].Geometry.Explode()
        assert isinstance(pieces[2], r.ArcCurve) and pieces[2].Radius == pytest.approx(4)
        assert pieces[1].Degree == 3
        oval = list(doc.Objects)[1].Geometry
        assert oval.Degree == 2 and oval.IsRational
        assert oval.PointAtStart.X == pytest.approx(5.5)
        assert oval.PointAtStart.Y == pytest.approx(10.5)
    else:
        root = ET.parse(path).getroot()
        d = root[0][0].get("d")
        assert " C " in d and " A 4.0 4.0 0 0 0 9.0 1.0 " in d and d.endswith(" Z")
        assert root[1][0].tag.endswith("ellipse")


def test_reject_unapproved_or_open_curves(tmp_path):
    loops = mixed()
    loops[0]["segments"][0]["metrics"]["passed"] = False
    with pytest.raises(ValueError, match="failed"):
        export(tmp_path/"bad.svg", loops, 15, source=dict(method="Synthetic",mm_per_px=1.))
    loops = mixed()
    loops[0]["segments"][0]["points"][0][0] += 1
    with pytest.raises(ValueError, match="closure"):
        export(tmp_path/"bad.dxf", loops, 15, source=dict(method="Synthetic",mm_per_px=1.))


@pytest.mark.parametrize("ext", ["dxf", "svg", "3dm"])
def test_large_arc_reverse_direction(tmp_path, ext):
    curves = [dict(type="arc", points=[[7,5],[3,5],[5,3]], metrics=dict(passed=True)),
              dict(type="line", points=[[5,3],[7,5]], metrics=dict(passed=True))]
    path = tmp_path / ("large."+ext)
    export(path, [dict(hole=False, segments=curves)], 10, source=dict(method="Synthetic",mm_per_px=1.))
    if ext == "dxf":
        arc = next(iter(ezdxf.readfile(path).modelspace()))
        assert arc.dxf.extrusion.z == -1
        assert tuple(arc.start_point) == pytest.approx((7,5,0))
        assert tuple(arc.end_point) == pytest.approx((5,7,0))
    elif ext == "svg":
        assert " A 2.0 2.0 0 1 1 " in ET.parse(path).getroot()[0][0].get("d")
    else:
        doc = r.File3dm.Read(str(path))
        arc = list(doc.Objects)[0].Geometry.Explode()[0]
        assert arc.AngleDegrees == pytest.approx(270)
