from pathlib import Path
import json

import cv2
import numpy as np
import pytest
import rhino3dm

from engine.part_export import export_parts
from engine.smooth import trace_border,trace_parts
from tools.smooth import synthetic


def grid():
    image = np.full((240,410),255,np.uint8)
    cv2.rectangle(image,(30,30),(380,210),0,7,cv2.LINE_AA)
    cv2.line(image,(205,30),(205,210),0,7,cv2.LINE_AA)
    return image


def test_exact_keeps_graph():
    assert trace_border(grid(),.03,smoothness="Exact").data()==trace_parts(grid(),.03).data()


def test_position_and_join():
    results = [trace_border(grid(),.03,pos) for pos in ("Inner edge","Centreline","Outer edge")]
    assert all(len(r.parts)==2 for r in results)
    for a,b in zip(results,results[1:]):
        assert all(p.area_mm2<q.area_mm2 for p,q in zip(a.parts,b.parts))
    assert results[1].report["neighbours"]["gap_mm"]["maximum"]<.045
    assert any(r["unreliable_indices"] for r in results[1].report["cell_log"])


@pytest.mark.parametrize("mode",["Smooth","Balanced"])
def test_budget_and_rhino(tmp_path,mode):
    result = trace_border(synthetic(),.03,smoothness=mode)
    tolerances = result.report["tolerances"]
    assert tolerances["smoothing_px"]>=tolerances["noise_px"]>0
    assert len(result.parts)==5
    for entry in result.report["cell_log"]:
        for k in ("border_error_px","offset_error_px"):
            assert entry[k]["maximum"]<=tolerances["smoothing_px"]
    file = export_parts(tmp_path/"sample.3dm",result,13.2,source=dict(method="Synthetic",mm_per_px=.03))
    doc = rhino3dm.File3dm.Read(str(file))
    assert len(doc.Objects)==5
    assert all(o.Geometry.IsValid and o.Geometry.IsClosed for o in doc.Objects)
    assert any(isinstance(o.Geometry,rhino3dm.PolyCurve) for o in doc.Objects)
    assert json.loads(Path(str(file)+".report.json").read_text())["round_trip"]
    result.parts[0].displayed["points"][0][0] += .001
    with pytest.raises(ValueError):
        export_parts(file,result,13.2,source=dict(method="Synthetic",mm_per_px=.03))



def test_shared_seam_is_reused_and_logged():
    from engine.shared_border import constrain
    from engine.parts import Part,curve
    original = {1:np.array([[0.,0],[20,0],[20,20],[0,20]]),
                2:np.array([[20.,0],[40,0],[40,20],[20,20]])}
    parts = []
    for i,q in original.items():
        shifted = q+[(-1 if i==1 else 1),0]
        loop = curve(shifted*.03)
        parts.append(Part(i,loop,loop))
    report = {"actions":[]}
    constrain(parts,original,.03,1.5,.045,report)
    assert len(report["shared_seams"])==1
    assert len(report["shared_adjustments"])==2
    segments = [p.displayed["fair_segments"] for p in parts]
    assert any(a["points"]==b["points"][::-1] for a in segments[0] for b in segments[1])
