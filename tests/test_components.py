import json

import cv2
import numpy as np
import rhino3dm
import shapely as sh

from engine.components import trace_components
from engine.part_edit import History
from engine.part_export import export_parts


def test_adaptive_detail_preserves_holes_and_ignores_specks():
    image = np.full((350,440),255,np.uint8)
    for i in range(3):
        cv2.circle(image,(50+i*60,65),17,0,4,cv2.LINE_AA)
    cv2.rectangle(image,(15,115),(400,310),0,5)
    image[30:32,340:342] = 0
    cv2.line(image,(198,0),(198,85),0,4)
    data = trace_components(image,.02,min_area=1.)
    assert len(data.parts)==4
    assert sum(p.area_mm2<1 for p in data.parts)==3
    assert all(not p.completed for p in data.parts)
    assert data.report["min_area"]<data.report["requested_min_area"]
    wire, = data.open_curves
    assert wire["layer"]=="centrelines" and wire["edge_ids"]
    assert len(wire["segments"])==1


def test_interrupted_circle_is_editable_and_reversible(tmp_path):
    image = np.full((340,390),255,np.uint8)
    cv2.circle(image,(180,185),85,0,5,cv2.LINE_AA)
    cv2.rectangle(image,(70,65),(290,148),255,-1)
    cv2.rectangle(image,(70,65),(290,148),0,5,cv2.LINE_AA)
    result = trace_components(image,.02,min_area=1.)
    assert len(result.parts)==2
    part, = [p for p in result.parts if p.completed]
    assert part.displayed["component_fit"]=="exposed ellipse"
    target = sh.Point(180.5*.02,185.5*.02).buffer(85*.02,quad_segs=100)
    assert sh.hausdorff_distance(sh.Polygon(part.displayed["points"]),target)<.04
    assert sh.Polygon(part.visible_outline["points"]).area<target.area*.9
    kwargs = dict(source=dict(method="Synthetic",mm_per_px=.02))
    for ext in ("3dm","dxf","svg"):
        file = export_parts(tmp_path/("test."+ext),result,6.8,**kwargs)
        report = json.loads(file.with_suffix(file.suffix+".report.json").read_bytes())
        meta, = [m for m in report["exported_objects"] if m.get("inference")]
        assert not meta["reviewed"] and meta["ranges_mm"]
        if ext=="3dm":
            doc = rhino3dm.File3dm.Read(str(file))
            assert all(obj.Geometry.IsClosed for obj in doc.Objects)
    history = History(result)
    history.edit("reject",[part.id])
    reverted = next(x for x in history.result.parts if x.id==part.id)
    assert not reverted.completed
    assert reverted.displayed==part.visible_outline
    export_parts(tmp_path/"rejected.3dm",history.result,6.8,**kwargs)
    history.restore()
    assert next(x for x in history.result.parts if x.id==part.id).completed

def test_flattened_lens_is_refitted_before_polygon_construction():
    from engine.parts import Part,PartSet,curve
    from engine.strokes import trace_shared

    image = np.full((130,160),255,np.uint8)
    top = np.array([[30,40],[80,41.8],[130,40],[80,38.2]])
    base = np.array([[30,40],[80,41.8],[130,40],[130,105],[30,105]])
    parts = []
    for pts in (top,base):
        cv2.polylines(image,[np.int32(pts)],True,0,1)
        loop = curve(pts*.03)
        parts.append(Part(len(parts)+1,loop,loop))
    graph = PartSet(parts,[],[],[],dict(min_area=.01,pitch=.03,polarity="auto",threshold=None,
                                        stroke_px=6.,outline_position="Centreline"))
    result = trace_shared(image,.03,baseline=graph)
    assert any(i["reason"]=="Collapsed loop" and i["resolved"] for i in result.report["join_issues"])
    assert all(sh.Polygon(p.displayed["points"]).is_valid for p in result.parts)


def test_interrupted_single_pixel_strokes_respect_manual_threshold():
    image = np.full((175,280),255,np.uint8)
    for x in [15,110]:
        cv2.rectangle(image,(x,20),(x+70,120),0,1)
    y,x = np.where(image==0)
    gap = (x+y)%4==0
    image[y[gap],x[gap]] = 138
    auto = trace_components(image,.02)
    assert len(auto.parts)==2 and "reconnected_hairlines" in auto.report
    manual = trace_components(image,.02,threshold=150)
    assert len(manual.parts)==2 and "reconnected_hairlines" not in manual.report
