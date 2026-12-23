import json

import cv2
import numpy as np
import pytest
import shapely as sh

from engine.components import trace_components
from engine.geometry import _tangent
from engine.ink import _band, _line, pending, proposals
from engine.part_edit import History
from engine.part_export import export_parts
from engine.preprocess import preprocess
from engine.strokes import resolve, sample_loop


def drawing(tip=156):
    image = np.full((300,320),255,np.uint8)
    cv2.rectangle(image,(20,20),(300,280),0,6)
    cv2.line(image,(160,20),(160,280),0,6)
    if tip is None:
        cv2.line(image,(20,150),(160,150),0,6)
    else:
        q = [[100,120],[130,120],[tip,150],[130,180],[100,180]]
        cv2.polylines(image,[np.int32(q)],True,0,6)
    return image


@pytest.mark.parametrize("rotation",[0,7])
def test_tip_repair_is_optional_and_shared_after_export(tmp_path,rotation):
    image = cv2.warpAffine(drawing(),cv2.getRotationMatrix2D((160,150),rotation,1),
                           (320,300),borderValue=255)
    data = trace_components(image,.03)
    repair, = data.report["ink_repairs"]
    key = repair["part"]
    assert repair["kind"]=="Straighten band at tip"
    assert repair["peak_radius_px"]>.5*data.report["stroke_px"]
    original = [p.displayed for p in data.parts]
    history = History(data)
    history.edit("keep ink",[key])
    assert not pending(history.result,key)
    assert [p.displayed for p in history.result.parts]==original
    history.restore()
    history.edit("repair ink",[key])
    changed = history.result
    assert [p.displayed for p in changed.parts]!=original
    edges = changed.report["edges_fitted"]
    for part in changed.parts:
        assert np.array_equal(sample_loop(resolve(edges,part.displayed["edge_ids"])),part.displayed["points"])
    band,other = [sh.Polygon(p.displayed["points"]).boundary for p in changed.parts if p.id!=key]
    assert band.intersection(other).length>6
    tip = next(sh.Polygon(p.displayed["points"]).boundary for p in changed.parts if p.id==key)
    assert min(tip.distance(band),tip.distance(other))>.03
    path = export_parts(tmp_path/"repair.dxf",changed,9.,source=dict(method="Synthetic",mm_per_px=.03))
    info = json.loads(path.with_suffix(".dxf.report.json").read_bytes())
    assert info["report"]["ink_repairs"][0]["status"]=="applied"
    assert len(info["exported_objects"])==3
    history.restore()
    assert pending(history.result,key) and [p.displayed for p in history.result.parts]==original


@pytest.mark.parametrize("tip",[None,160])
def test_genuine_tee_and_join_stay_connected(tip):
    data = trace_components(drawing(tip),.03)
    assert not data.report["ink_repairs"]
    assert not data.report["tip_clearance"]
    assert len(data.parts)==3
    assert any(len(n["ends"])>=3 for n in data.report["nodes"])


def test_no_separation_without_merged_foreground():
    data = trace_components(drawing(),.03)
    clean = drawing()
    clean[120:180,140:175] = 255
    prep = preprocess(clean,.03,min_area_mm2=0,stroke_percentile=50,max_upscale=1)
    proposals(data,prep)
    assert not data.report["ink_repairs"]


def test_pinched_beads_stay_joined_until_explicit_acceptance():
    image = np.full((280,260),255,np.uint8)
    cv2.circle(image,(130,184),32,0,7,cv2.LINE_AA)
    cv2.ellipse(image,(130,110),(28,34),0,0,360,0,7,cv2.LINE_AA)
    cv2.line(image,(130,139),(130,158),0,8)
    data = trace_components(image,.03)
    repair, = data.report["ink_repairs"]
    assert repair["kind"]=="Separate pinched loops"
    def gap(result):
        a,b = [sh.Polygon(p.displayed["points"]) for p in result.parts]
        return a.distance(b)
    assert gap(data)==0
    history = History(data)
    history.edit("repair ink",[repair["part"]])
    assert 0<gap(history.result)<1.25*data.report["stroke_px"]*.03
    history.restore()
    assert gap(history.result)==0


def test_band_repair_preserves_nodes_and_matches_slopes():
    points = [[0,0],[25,10],[36,13],[60,11]]
    edges = [dict(segments=[dict(type="line",points=[a,b])]) for a,b in zip(points,points[1:])]
    edges[1]["segments"][0]["points"].reverse()
    changes = _band(edges,[1,-2,3])
    for i,e in enumerate(edges,1):
        assert _line(e["segments"]).boundary.equals(_line(changes[i]).boundary)
        e["segments"] = changes[i]
    seq = resolve(edges,[1,-2,3])
    for a,b in zip(seq,seq[1:]):
        assert np.allclose(_tangent(a,-1),_tangent(b,0))
    edges[1]["segments"] = [dict(type="line",points=[[25,35],[25,10]])]
    edges[2]["segments"] = [dict(type="line",points=[[25,35],[60,35]])]
    assert _band(edges,[1,-2,3]) is None
