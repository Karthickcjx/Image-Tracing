import cv2
import numpy as np
import pytest
import shapely as sh

from engine.components import trace_components
from engine.ink_contacts import safe_contacts
from engine.part_edit import History
from engine.parts import Part,PartSet
from test_ink import drawing


@pytest.mark.parametrize("turns",range(4))
def test_repairs_preserve_open_branch_contacts(turns):
    im = drawing()
    cv2.line(im,(160,160),(120,250),0,6)
    data = trace_components(np.rot90(im,turns).copy(),.03)
    detail, = data.open_curves
    branch = sh.LineString(detail["points"])
    def contacts(result):
        return {p.id for p in result.parts if branch.intersects(sh.Polygon(p.displayed["points"]).boundary)}
    original = contacts(data)
    if turns==0:
        assert original=={1,2}
    h = History(data)
    for repair in data.report["ink_repairs"]:
        h.edit("repair ink",[repair["part"]])
        assert contacts(h.result)==original


def test_pending_repair_cannot_cross_redrawn_neighbor():
    im = drawing()
    cv2.circle(im,(220,150),20,0,6)
    h = History(trace_components(im,.03))
    repair, = h.result.report["ink_repairs"]
    assert repair["part"]==3
    h.edit("redraw",[4],(np.array([[203,140],[159,151],[203,160]])*.03).tolist())
    edited = h.result
    with pytest.raises(ValueError,match="contact"):
        h.edit("repair ink",[3])
    assert h.result is edited


@pytest.mark.parametrize("end",[(1,1),(2,1)])
def test_new_or_lost_endpoint_touch_is_not_a_safe_repair(end):
    loop = dict(edge_ids=[1])
    data = PartSet([Part(1,loop,loop)],[dict(points=[end,[1.5,1]])],[],[],{})
    def wall(x):
        return dict(segments=[dict(type="line",points=[[x,0],[x,2]])])
    assert not safe_contacts(data,[wall(1)],[wall(2)],{1:wall(2)["segments"]})


def test_separation_does_not_exempt_a_third_edge():
    def segment(a,b):
        return dict(segments=[dict(type="line",points=[a,b])])
    loop = dict(edge_ids=[1,2,3])
    data = PartSet([Part(1,loop,loop)],[],[],[],{})
    before = [segment((0,0),p) for p in [(1,0),(0,1),(0,-1)]]
    after = [segment((.1,0),(1,0)),*before[1:]]
    changes = {i:e["segments"] for i,e in enumerate(after,1)}
    assert not safe_contacts(data,before,after,changes,(1,2))
    assert safe_contacts(data,before,after,changes,(1,2,3))
