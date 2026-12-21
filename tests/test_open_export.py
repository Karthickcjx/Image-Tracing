"""Read native graph curves back without adding a closing edge."""
import json
import xml.etree.ElementTree as ET

import ezdxf
import numpy as np
import pytest
import rhino3dm as r

from engine.linefit import fit_graph
from engine.export import export


def edges() -> list[dict]:
    """Three coincident T arms plus one isolated closed cycle at a known pitch."""
    paths = [dict(start=0, end=i, points=[[10, 10], endpoint], width=2., closed=False)
             for i, endpoint in enumerate([[1,10],[19,10],[10,1]], start=1)]
    angles = np.linspace(0., np.pi*2, 120, endpoint=False)
    ring = np.column_stack([np.cos(angles), np.sin(angles)]) * 4 + [30,10]
    paths.append(dict(start=4, end=4, points=ring.tolist(), width=1., closed=True))
    return fit_graph(dict(edges=paths), .25, .05)


@pytest.mark.parametrize("extension", ["dxf", "svg", "3dm"])
def test_open_graph_roundtrip(tmp_path, extension):
    path = tmp_path / f"graph.{extension}"
    export(path, edges(), 8., source=dict(method="Synthetic",mm_per_px=.25))
    report = json.loads((tmp_path / f"graph.{extension}.report.json").read_text())
    assert report["loop_count"] == 1 and report["units"] == "mm"
    assert report["centreline_edges"][0] == dict(start=0, end=1, closed=False,
                                                 stroke_width_mm=.5, segment_count=1)
    assert report["centreline_edges"][3]["closed"]
    if extension == "svg":
        layer = ET.parse(path).find(".//{*}g[@id='CENTRELINE']")
        assert len(layer) == 4
        for line in layer[:3]:
            assert line.get("d").startswith("M 2.5 2.5 L ")
            assert "Z" not in line.get("d")
        assert layer[3].tag.endswith("}circle")
    elif extension == "dxf":
        entities = list(ezdxf.readfile(path).modelspace())
        assert [e.dxftype() for e in entities] == ["LINE"]*3 + ["CIRCLE"]
        assert all(e.dxf.layer == "CENTRELINE" for e in entities)
        assert all(tuple(e.dxf.start) == (2.5,5.5,0) for e in entities[:3])
    else:
        doc = r.File3dm.Read(str(path))
        assert [o.Geometry.IsClosed for o in doc.Objects] == [False]*3 + [True]
        assert all(o.Geometry.PointAtStart.Y == 5.5 for o in list(doc.Objects)[:3])


def test_graph_validation_precedes_publish(tmp_path):
    path = tmp_path / "invalid.svg"
    loops = edges()
    loops[0]["segments"][0]["metrics"]["passed"] = False
    with pytest.raises(ValueError):
        export(path, loops, 8., source=dict(method="Synthetic",mm_per_px=.25))
    assert not path.exists()


def test_stale_graph_controls_rejected(tmp_path):
    curves = edges()
    curves[0]["segments"][0]["points"][0][0] += .25
    with pytest.raises(ValueError, match="centreline"):
        export(tmp_path / "stale.dxf", curves, 8., source=dict(method="Synthetic",mm_per_px=.25))

