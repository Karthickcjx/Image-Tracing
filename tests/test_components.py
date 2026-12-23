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

def test_split_foreground_is_preview_only_and_depth_is_editable(tmp_path):
    image = np.full((340,390),255,np.uint8)
    cv2.circle(image,(180,185),85,0,5,cv2.LINE_AA)
    cv2.rectangle(image,(70,65),(290,148),255,-1)
    cv2.rectangle(image,(70,65),(290,148),0,5,cv2.LINE_AA)
    cv2.line(image,(180,65),(180,148),0,5,cv2.LINE_AA)
    data = trace_components(image,.02)
    part, = [p for p in data.parts if p.completed]
    assert part.suggestion and part.displayed==part.visible_outline
    assert set(part.outline["front_ids"])=={p.id for p in data.parts if p!=part}
    assert not data.report["completions"][part.id]["automatic"]
    history = History(data)
    for accepted in (False,True):
        if accepted:
            history.edit("accept",[part.id])
            back = next(p for p in history.result.parts if p.id==part.id)
            assert all(p.z_order>back.z_order for p in history.result.parts if p.id!=back.id)
        file = export_parts(tmp_path/f"{accepted}.dxf",history.result,6.8,
                            source=dict(method="Synthetic",mm_per_px=.02))
        meta = json.loads(file.with_suffix(".dxf.report.json").read_bytes())["exported_objects"]
        assert len(meta)==3
        obj = next(m for m in meta if m["id"]==part.id)
        assert obj["suggestion_excluded"]!=accepted and obj["completed"]==accepted
    history.restore()
    assert next(p for p in history.result.parts if p.id==part.id).suggestion


def test_isolated_tip_stays_attached_until_review():
    image = np.full((300,320),255,np.uint8)
    cv2.rectangle(image,(20,20),(300,280),0,6)
    cv2.line(image,(160,20),(160,280),0,6)
    cv2.polylines(image,[np.int32([[100,120],[130,120],[156,150],[130,180],[100,180]])],True,0,6)
    data = trace_components(image,.03)
    assert len(data.parts)==3
    key, = data.report["tip_clearance"]
    info = data.report["tip_clearance"][key]
    assert info["before_px"]<.1 and info["proposed_px"]>1
    part = next(p for p in data.parts if p.id==key)
    edge = data.report["edges_fitted"][abs(part.displayed["edge_ids"][0])-1]
    assert edge["deviation_mm"]<=data.report["tolerances"]["smoothing_mm"]
    band,neighbour = [sh.Polygon(p.displayed["points"]) for p in data.parts if p.id!=key]
    assert band.boundary.intersection(neighbour.boundary).length>6
    tip = sh.Polygon(part.displayed["points"]).boundary
    assert all(tip.intersects(poly.boundary) for poly in (band,neighbour))
    h = History(data)
    h.edit("keep ink",[key])
    assert [p.displayed for p in h.result.parts]==[p.displayed for p in data.parts]


def test_paired_cubics_reduce_curvature_jump_without_opening_join():
    from engine.strokes import balance_joins,dense
    from engine.join_review import endpoint
    edges = []
    for points in ([[0,0],[10,0],[20,3],[30,6]],[[0,0],[-10,0],[-20,1],[-30,5]]):
        seq = [dict(type="spline",points=points,metrics={})]
        edges.append(dict(segments=seq,estimate_px=dense(seq)))
    def install(edge,seq):
        edge.update(segments=seq,deviation_mm=0.)
    def jump():
        return abs(sum(endpoint(edge,0)[2] for edge in edges))
    before = jump()
    limits = {}
    balance_joins(edges,[dict(pairs=[[[1,0],[2,0]]])],1,2.,install,[],limits)
    assert jump()<before*.01
    (p,u,_),(q,v,_) = (endpoint(e,0) for e in edges)
    assert np.array_equal(p,q) and np.allclose(u,-v)
    assert np.allclose(limits[1,0],u) and np.allclose(limits[2,0],v)

def test_rotated_oval_behind_band_and_square_with_unknown_depth_extent():
    for oval in (True,False):
        image = np.full((360,360),255,np.uint8)
        if oval:
            cv2.ellipse(image,(180,185),(67,85),0,0,360,0,5,cv2.LINE_AA)
        else:
            cv2.rectangle(image,(94,100),(266,270),0,5,cv2.LINE_AA)
        cv2.rectangle(image,(70,65),(290,148),255,-1)
        cv2.rectangle(image,(70,65),(290,148),0,5,cv2.LINE_AA)
        data = trace_components(np.ascontiguousarray(np.rot90(image)),.02)
        back,front = sorted(data.parts,key=lambda p:p.z_order)
        assert data.overlap==[[back.id,front.id]]
        assert not front.completed
        if oval:
            assert back.displayed["front_ids"]==[front.id]
            assert abs(back.area_mm2-np.pi*67*85*.02**2)<.1
        else:
            assert not back.completed


def test_curve_reversal_count_distinguishes_arch_from_s_bend():
    from engine.strokes import _reversals
    assert _reversals([[0,0],[1,1],[2,1],[3,0]])==0
    assert _reversals([[0,0],[1,1],[2,-1],[3,0]])==1

def test_near_tangent_third_branch_keeps_cusp_clear():
    from engine.strokes import balance_joins,dense
    edges = []
    for points in ([[0,0],[10,0],[20,3],[30,6]],[[0,0],[-10,0],[-20,1],[-30,5]]):
        seq = [dict(type="spline",points=points)]
        edges.append(dict(segments=seq,estimate_px=dense(seq)))
    edges.append(dict(segments=[dict(type="line",points=[[0,0],[10,.2]])]))
    node = dict(pairs=[[[1,0],[2,0]]],ends=[[1,0],[2,0],[3,0]])
    changes = []
    balance_joins(edges,[node],1,2.,lambda *args:changes.append(args),[],{})
    assert not changes
