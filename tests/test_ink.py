import json

import cv2
import ezdxf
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
    for idx in repair["changes"]:
        if len(edges[idx-1]["owners"])!=2:
            continue
        before = data.report["edges_fitted"][idx-1]["segments"]
        after = edges[idx-1]["segments"]
        for side in (0,-1):
            if before[side]["points"][side]==after[side]["points"][side]:
                assert np.allclose(_tangent(before[side],side),_tangent(after[side],side))
        for a,b in zip(after,after[1:]):
            assert np.allclose(_tangent(a,-1),_tangent(b,0))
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
    curves = {}
    for obj in ezdxf.readfile(path).modelspace():
        meta = json.loads("".join(t.value for t in obj.get_xdata("FILIGREE")))
        curves[meta["id"]] = sh.LineString([tuple(v)[:2] for v in obj.flattening(.00005)])
    assert all(line.is_ring for line in curves.values())
    exported_tip = curves.pop(key)
    assert min(exported_tip.distance(line) for line in curves.values())>.03
    assert sh.intersection(*curves.values(),grid_size=1e-7).length>6
    history.restore()
    assert pending(history.result,key) and [p.displayed for p in history.result.parts]==original


@pytest.mark.parametrize("tip",[None,160])
@pytest.mark.parametrize("angle",[0,5,35,45,80])
def test_genuine_tee_and_join_stay_connected(tip,angle):
    image = drawing(tip)
    if angle:
        image = cv2.warpAffine(image,cv2.getRotationMatrix2D((160,150),angle,.75),
                               (320,300),borderValue=255)
    data = trace_components(image,.03)
    assert not data.report["ink_repairs"]
    assert not data.report["tip_clearance"]
    assert len(data.parts)==3
    assert any(len(n["ends"])>=3 for n in data.report["nodes"])
    boundaries = [sh.Polygon(part.displayed["points"]).boundary for part in data.parts]
    assert all(a.intersects(b) for i,a in enumerate(boundaries) for b in boundaries[:i])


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


@pytest.mark.parametrize("rotation",[0,37,123])
def test_band_cannot_transfer_a_kink_to_the_other_owner(rotation):
    from types import SimpleNamespace
    from engine.parts import Part,PartSet,curve

    # A curved band shares its short middle seam with the top of a drop.
    # The drop starts tangent to that seam, as on the pendant.
    pitch = .03
    matrix = cv2.getRotationMatrix2D((0,0),rotation,1)[:,:2]
    def edge(points,owners):
        xy = (np.asarray(points)@matrix.T+100)*pitch
        kind = "spline" if len(xy)==4 else "line"
        return dict(owners=owners,segments=[dict(type=kind,points=xy.tolist())],
                    estimate_px=(xy/pitch).tolist())
    edges = [
        edge([[-17,-30],[0,0]],[1]),
        edge([[0,0],[3.4,1.2],[7.3,3.3],[9,7]],[1,2]),
        edge([[9,7],[19,10],[30,17],[39,24]],[1]),
        edge([[39,24],[36,-25],[12,-34],[-17,-30]],[1]),
        edge([[0,0],[-42.5,-15],[-6,63],[9,7]],[2]),
    ]
    for i,e in enumerate(edges,1):
        e["id"] = i
    def part(key,ids):
        outline = dict(curve(sample_loop(resolve(edges,ids))),edge_ids=ids)
        return Part(key,outline,outline)
    data = PartSet([part(1,[1,2,3,4]),part(2,[5,-2])],[],[],[],
                   dict(nodes=[],edges_fitted=edges,pitch=pitch,stroke_px=7.5))
    mask = np.zeros((200,200),np.uint8)
    cv2.circle(mask,(100,100),15,255,-1)
    proposals(data,SimpleNamespace(base_mask=mask,report=dict(pad=0)))
    assert not data.report["ink_repairs"]

    # Previously saved proposals must pass the same check at acceptance.
    changes = _band(edges,[1,2,3])
    assert changes
    data.report["ink_repairs"].append(dict(part=2,owners=[1,2],status="pending",
                                          changes=changes,kind="Smooth shared band"))
    h = History(data)
    with pytest.raises(ValueError,match="sharpen"):
        h.edit("repair ink",[2])
    assert h.result is data and pending(data,2)
