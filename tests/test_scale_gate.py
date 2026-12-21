"""Shared scale guard and reopened document checks for both CAD workflows."""
import json
import os
import xml.etree.ElementTree as ET

import ezdxf
import numpy as np
import pytest
import rhino3dm as rh

from engine import scale
from engine.export import export
from engine.parts import curve, Part, PartSet
from engine.part_export import export_parts


def write(path,parts,source=None):
    pts = np.array([[20,50],[220,50],[220,130],[20,130]])*.05
    loop = curve(pts)
    if parts:
        data = PartSet([Part(1,loop,loop,name="control")],[],[],[],dict(pitch=.05))
        return export_parts(path,data,10,source=source)
    return export(path,[loop],10,dict(mm_per_px=.05),source=source)


@pytest.mark.parametrize("parts",[True,False])
def test_missing_provenance(tmp_path,parts):
    for source in [None,{},dict(method="Unscaled",acknowledged=False),
                   dict(method="Nominal",mm_per_px=.05),dict(method="Confirmed DPI",mm_per_px=.05),
                   scale.reference([[0,0],[100,0]],10)]:
        with pytest.raises(ValueError):
            write(tmp_path/"drawing.dxf",parts,source)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("parts",[True,False])
@pytest.mark.parametrize("ext",["dxf","3dm","svg"])
def test_scaled_readback(tmp_path,parts,ext):
    source = scale.reference([[0,0],[120,160]],10,"independent length")
    path = write(tmp_path/f"test.{ext}",parts,source)
    info = json.loads(path.with_suffix(path.suffix+".report.json").read_text())
    assert info["scale_source"]["points_px"]==[[0,0],[120,160]]
    assert info["units"]=="mm" and info["scale_source"]["note"]=="independent length"
    if ext=="dxf":
        doc = ezdxf.readfile(path)
        assert doc.units==4
        q = np.array(next(iter(doc.modelspace())).get_points("xy"))
    elif ext=="3dm":
        doc = rh.File3dm.Read(str(path))
        assert doc.Settings.ModelUnitSystem==rh.UnitSystem.Millimeters
        bounds = doc.Objects.GetBoundingBox()
        q = np.array([[bounds.Min.X,bounds.Min.Y],[bounds.Max.X,bounds.Max.Y]])
    else:
        root = ET.parse(path).getroot()
        assert root.get("width").endswith("mm")
        q = np.fromstring(root.find(".//{*}polygon").get("points").replace(","," "),sep=" ").reshape(-1,2)
    np.testing.assert_allclose(np.ptp(q,axis=0),[10,4],rtol=0,atol=.001)


@pytest.mark.parametrize("parts",[True,False])
@pytest.mark.parametrize("ext",["dxf","3dm","svg"])
def test_unscaled_readback(tmp_path,parts,ext):
    requested = tmp_path/f"drawing.{ext}"
    path = write(requested,parts,dict(method="Unscaled",acknowledged=True))
    assert not requested.exists() and path.name==f"drawing_UNSCALED.{ext}"
    info = json.loads(path.with_suffix(path.suffix+".report.json").read_text())
    assert info["units"]=="unitless" and info["units_note"]==scale.NOTE
    if ext=="dxf":
        doc = ezdxf.readfile(path)
        poly,label = list(doc.modelspace())
        assert doc.units==0 and label.dxf.text==scale.NOTE
        assert label.dxf.insert.y>max(p[1] for p in poly.get_points("xy"))
    elif ext=="3dm":
        doc = rh.File3dm.Read(str(path))
        poly,label = list(doc.Objects)
        assert doc.Strings.GetValue("Filigree.Scale")==scale.NOTE
        assert label.Geometry.PlainText==scale.NOTE
        assert label.Geometry.GetBoundingBox(True).Min.Y>poly.Geometry.GetBoundingBox(True).Max.Y
    else:
        root = ET.parse(path).getroot()
        assert root.get("data-units")==scale.NOTE and "mm" not in root.get("width")


def test_crosscheck():
    s = scale.reference([[0,0],[100,0]],10,"bar")
    assert not scale.crosscheck(s,[[0,0],[0,100.5]],10)["crosscheck"]["warning"]
    c = scale.crosscheck(s,[[0,0],[0,99]],10)
    assert c["crosscheck"]["disagreement_pct"]==pytest.approx(-1)
    assert "WARNING" in scale.describe(c)
    assert c["mm_per_px"]==s["mm_per_px"]


def test_ui_scale_and_project(tmp_path,monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
    from app import Studio,QApplication,QInputDialog,QMessageBox,QFileDialog
    from engine.project import load
    app = QApplication.instance() or QApplication([])
    w = Studio()
    w.job.wait()
    app.processEvents()
    image = w.rgb.copy()
    w.install(image,"preview")
    assert not w.scale_source and "Unscaled" in w.statusBar().currentMessage()
    w.mode("Scale")
    monkeypatch.setattr(QInputDialog,"getDouble",lambda *a:(10.,True))
    monkeypatch.setattr(QInputDialog,"getText",lambda *a:("test bar",True))
    monkeypatch.setattr(QMessageBox,"question",lambda *a:QMessageBox.Yes)
    w.pick([(10,20),(210,20)])
    assert w.checking_scale
    w.pick([(10,20),(10,220)])
    assert "second dimension" in w.verification.text()
    w.run_trace()
    w.job.wait()
    app.processEvents()
    assert not w.job.error
    path=tmp_path/"cal.jewel"
    monkeypatch.setattr(QFileDialog,"getSaveFileName",lambda *a:(str(path),""))
    w.save()
    record = load(path)[1]["scale_source"]
    assert record["note"]=="test bar" and record["mm_per_px"]==.05
    assert record["crosscheck"]["disagreement_pct"]==0
    w.hide()
