"""Independent controls for the Parts workspace."""
import json
import os

import cv2
import numpy as np
import pytest
from shapely import Polygon

from engine.parts import segment, close_gaps, Part, PartSet, curve, hierarchy
from engine.part_edit import History
from engine.part_export import export_parts
from tools.synth_parts import compose, score, summary


def test_reference_inventory():
    from pathlib import Path
    doc = json.loads(Path("docs/reference_tikka_parts.json").read_text())
    assert doc["units"]=="mm"
    assert doc["summary"]["closed"]==144 and doc["summary"]["open"]==17
    assert doc["summary"]["start_depths"]=={"0":91,"1":40,"2":8,"3":5}
    assert sum(bool(p["closed"]) for p in doc["curves"])==144


def test_gap_distance_is_a_hard_limit():
    mask = np.zeros((50,50),np.uint8)
    cv2.rectangle(mask,(5,5),(40,40),255,1)
    mask[5,20:24] = 0
    assert not close_gaps(mask,4.99)[1]
    _,log = close_gaps(mask,5)
    assert len(log)==1 and log[0]["distance_px"]==5
    result = segment(255-mask,.1,gap_mm=.5)
    assert len(result.parts)==1 and result.report["gaps"][0]["distance_mm"]==.5
    with pytest.raises(ValueError):
        close_gaps(mask,-1)


def test_cell_hierarchy_and_thin_divider():
    im = np.full((200,300),255,np.uint8)
    cv2.circle(im,(70,90),60,0,2)
    cv2.circle(im,(70,90),20,0,2)
    cv2.rectangle(im,(150,20),(280,170),0,2)
    cv2.line(im,(215,20),(215,170),0,2)
    r = segment(im,.03)
    assert len(r.parts)==4 and sum(p.parent_id is not None for p in r.parts)==1
    assert r.report["bodies"]==0


def test_wide_body_and_open_axis():
    im = np.full((240,300),255,np.uint8)
    cv2.circle(im,(65,65),50,0,2)
    cv2.line(im,(110,180),(270,180),0,20)
    cv2.line(im,(135,90),(260,90),0,1)
    r = segment(im,.02)
    assert any(p.descriptors.get("body") for p in r.parts)
    assert any(e["layer"]=="centrelines" for e in r.open_curves)


def test_deterministic_descriptors():
    image,_,_ = compose(6)
    first = segment(image,.01)
    assert all(p.name.startswith(p.type+"_") and p.descriptors["aspect"]>=1 for p in first.parts)
    assert json.dumps(first.data(),allow_nan=False)==json.dumps(segment(image,.01).data())


def test_completion_is_explicit_and_tangent():
    image,_,_ = compose(6)
    result = segment(image,.01)
    p = next(p for p in result.parts if p.completed)
    assert any(a==p.id for a,b in result.overlap)
    assert p.visible_outline!=p.outline and p.completed_ranges[0][1]>p.completed_ranges[0][0]
    a,b,c,d = np.array(p.outline["bridge"]["points"])
    q = np.array(p.outline["points"])
    k = np.linalg.norm(q-a,axis=1).argmin()
    for x,y in ((a-q[k-1],b-a),(q[1]-d,d-c)):
        assert x@y>0 and abs(x[0]*y[1]-x[1]*y[0])<1e-8
    assert Polygon(q).is_valid


def test_fragment_and_occlusion_accounting():
    rows = []
    for i in range(36):
        image,truth,case = compose(i)
        assert abs(case["target"]-case["hidden_fraction"])<1e-6
        rows.append(score(segment(image,.01),truth,case))
    totals = summary(rows[:24])
    assert totals["recall"]>.95 and totals["precision"]>.95
    assert totals["inferred_count"]>0 and totals["false_completions"]==0
    assert totals["visible_max_mm"]>0 and totals["inferred_max_mm"]>0
    assert len(rows)==36 and rows[-1]["target"]==.6


def test_stone_retains_facet_ownership():
    im = np.full((260,260),255,np.uint8)
    cv2.rectangle(im,(25,25),(235,235),0,10)
    cv2.rectangle(im,(85,85),(175,175),0,2)
    for x in (25,235):
        for y in (25,235):
            cv2.line(im,(x,y),(85 if x==25 else 175,85 if y==25 else 175),0,2)
    r = segment(im,.02)
    assert len(r.parts)==1 and r.parts[0].type=="stone"
    assert len(r.open_curves)>=4
    assert all(e["part_id"]==r.parts[0].id and not e["closed"] for e in r.open_curves)


def fixture():
    loop = curve([(1,1),(9,1),(9,9),(1,9)])
    p = Part(1,loop,loop,name="box")
    hierarchy([p])
    return PartSet([p],[],[],[],dict(pitch=.01))


@pytest.mark.parametrize("suffix",["svg","3dm","dxf"])
def test_roundtrip_and_invalid_nesting(tmp_path,suffix):
    result = segment(compose(6)[0],.01)
    result.open_curves.append(dict(part_id=result.parts[0].id,layer="facets",closed=False,
                                   points=[[1,1],[2,2],[3,2]]))
    result.parts[0].name = "A & B"
    path = tmp_path/("out."+suffix)
    export_parts(path,result,6, source=dict(method="Synthetic",mm_per_px=.01))
    data = json.loads((tmp_path/(path.name+".report.json")).read_text())
    assert data["round_trip"] and data["units"]=="mm" and any(p["completed"] for p in data["parts"])
    before = path.read_bytes()
    result.parts[0].parent_id = 999
    with pytest.raises(ValueError):
        export_parts(path,result,6, source=dict(method="Synthetic",mm_per_px=.01))
    assert before==path.read_bytes()


def test_editor_transaction_and_history():
    h = History(fixture())
    with pytest.raises(ValueError):
        h.edit("split",[1],[[0,0],[0,2]])
    assert not h.audit
    h.edit("split",[1],[[5,0],[5,10]])
    assert len(h.result.parts)==2
    h.edit("merge",[1,2])
    assert len(h.result.parts)==1
    h.edit("redraw",[1],[[1,2],[.5,3],[1,4]])
    assert h.result.parts[0].area_mm2>64
    for cmd,val in [("rename","new"),("relabel","petal"),("visibility",None),("front",None)]:
        h.edit(cmd,[1],val)
    assert h.result.parts[0].layer=="petal" and not h.result.parts[0].visible
    h.edit("delete",[1])
    h.restore()
    assert h.result.parts[0].name=="new"
    h.restore(True)
    assert not h.result.parts and len(h.audit)==10


def test_accept_reject_and_undo():
    h = History(segment(compose(6)[0],.01))
    key = next(p.id for p in h.result.parts if p.completed)
    h.edit("accept",[key])
    assert "accepted" in next(p.flags for p in h.result.parts if p.id==key)
    h.edit("reject",[key])
    assert not any(p.completed for p in h.result.parts)
    h.restore()
    assert any(p.completed for p in h.result.parts)


def test_qt_workspace():
    os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt
    from part_editor import PartsDialog
    app = QApplication.instance() or QApplication([])
    w = PartsDialog(None,np.zeros((100,100,3),np.uint8),fixture(),.1)
    w.show()
    app.processEvents()
    w.select(1)
    w.action("front")
    assert w.history.result.parts[0].z_order==1
    w.action("undo")
    w.list.item(0).setCheckState(Qt.Unchecked)
    assert not w.history.result.parts[0].visible
    assert not w.grab().isNull()
    w.hide()
