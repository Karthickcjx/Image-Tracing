import json
import cv2
import numpy as np
import pytest
from engine.designer import trace_parts, close_ends
from engine.part_export import export_parts


def rings():
    image = np.full((200,200),255,np.uint8)
    for radius,width in ((70,5),(30,3)):
        cv2.circle(image,(100,100),radius,0,width)
    return image


def test_position_and_nesting():
    outputs = [trace_parts(rings(),.03,position) for position in ("Inner edge","Centreline","Outer edge")]
    for result in outputs:
        assert len(result.parts)==2
        outer,inner = sorted(result.parts,key=lambda p:-p.area_mm2)
        assert inner.parent_id==outer.id
        assert outer.outline["segments"]
    areas = [max(p.area_mm2 for p in r.parts) for r in outputs]
    assert areas[0]<areas[1]<areas[2]


@pytest.mark.parametrize("ext",["3dm","svg","dxf"])
def test_position_sidecar(tmp_path,ext):
    data = trace_parts(rings(),.03,"Inner edge")
    path = export_parts(tmp_path/f"test.{ext}",data,6,source=dict(method="Synthetic",mm_per_px=.03))
    report = json.loads(path.with_suffix(f".{ext}.report.json").read_text())
    assert report["outline_position"]=="Inner edge" and report["round_trip"]


def test_shared_divider():
    im = np.full((160,160),255,np.uint8)
    cv2.rectangle(im,(20,20),(140,140),0,3)
    cv2.line(im,(80,20),(80,140),0,3)
    r = trace_parts(im,.03)
    assert len(r.parts)==2
    assert r.report["shared_intervals"]>0
    assert all(p.outline.get("shared") for p in r.parts)
    assert len([e for e in r.report["edges"] if np.ptp(np.array(e["points"])[:,0])<3])==1


def test_gap_and_refusal():
    im = np.full((150,150),255,np.uint8)
    cv2.rectangle(im,(20,20),(130,130),0,5)
    im[:35,70:74]=255
    r = trace_parts(im,.03)
    assert len(r.parts)==1
    gap, = r.report["gaps"]
    assert gap["reason"]=="closed" and gap["length_px"]<gap["limit_px"]
    assert max(gap["angles_deg"])<30
    assert not trace_parts(im,.03,factor=0).parts
    im[:35,70:98]=255
    assert not trace_parts(im,.03).parts


def test_orthogonal_and_crossing_refused():
    def line(key,a,b):
        return dict(start=key,end=key+1,width=3.,closed=False,points=[a,b])
    left = line(0,[0,0],[10,0])
    right = line(2,[13,0],[13,12])
    assert close_ends([left,right])[1][0]["reason"]=="incompatible tangents"
    edges = [left,line(2,[13,0],[20,0]),line(4,[11,-10],[11,10])]
    assert close_ends(edges)[1][0]["reason"]=="crossing or overlap"


def test_solid_disc():
    im = np.full((150,150),255,np.uint8)
    cv2.circle(im,(70,70),27,0,-1)
    result = trace_parts(im,.03)
    assert result.report["blobs"][0]["kind"]=="solid"
    assert len(result.parts)==1


def test_hidden_base_requires_support_and_review():
    from engine.designer import mirror_shoulder
    from engine.parts import Part, curve
    from shapely import box
    q = np.array([[20,0],[80,0],[100,20],[100,140],[65,140],[50,105],[35,140],[0,140],[0,20]],float)
    loop = curve(q*.03)
    p = Part(1,loop,loop)
    assert isinstance(mirror_shoulder(p,.03,[]),str)
    assert not p.completed
    info = mirror_shoulder(p,.03,[box(-1,100,101,145)])
    assert info["automatic"] is False
    assert p.completed and p.suggestion and p.displayed is p.visible_outline
    assert info["length_px"]>100
    assert p.visible_outline["observed_run"][0]==p.inferred[-1]
    assert p.visible_outline["observed_run"][-1]==p.inferred[0]
