import json
import xml.etree.ElementTree as ET

import ezdxf
import pytest
import rhino3dm

from engine.export import export


LOOPS = [
    {"hole": True, "circle": [5, 4, 1.3]},
    {"hole": False, "points": [[1, 1], [9, 1], [9, 7], [1, 7]]},
]


@pytest.mark.parametrize("ext", ["dxf", "svg", "3dm"])
def test_export(tmp_path, ext):
    path = tmp_path / f"ring.{ext}"
    export(path, LOOPS, 12, {"tolerance": 0.02}, source=dict(method="Synthetic",mm_per_px=1.))
    report = json.loads((tmp_path / f"ring.{ext}.report.json").read_text())
    assert report["round_trip_passed"] and report["tolerance"] == 0.02
    if ext == "dxf":
        doc = ezdxf.readfile(path)
        assert doc.units == ezdxf.units.MM
        outer, inner = doc.modelspace()
        assert outer.closed and outer.dxf.layer == "OUTER"
        assert inner.dxf.layer == "INNER" and inner.dxf.radius == 1.3
        assert tuple(inner.dxf.center) == (5, 8, 0)
    elif ext == "svg":
        root = ET.parse(path).getroot()
        assert root.get("height") == "12mm"
        assert root[1][0].get("cy") == "4.0"
    else:
        doc = rhino3dm.File3dm.Read(str(path))
        assert doc.Settings.ModelUnitSystem == rhino3dm.UnitSystem.Millimeters
        outer, inner = doc.Objects
        assert outer.Geometry.IsClosed
        ok, circle = inner.Geometry.TryGetCircle()
        assert ok and circle.Center.Y == pytest.approx(8)
        assert circle.Radius == pytest.approx(1.3)


def test_failed_round_trip_preserves_previous_file(tmp_path, monkeypatch):
    path = tmp_path / "previous.dxf"
    path.write_bytes(b"original")
    monkeypatch.setattr(ezdxf, "readfile", lambda path: ezdxf.new(units=ezdxf.units.IN))
    with pytest.raises(ValueError, match="round-trip"):
        export(path, LOOPS, 12, source=dict(method="Synthetic",mm_per_px=1.))
    assert path.read_bytes() == b"original"

