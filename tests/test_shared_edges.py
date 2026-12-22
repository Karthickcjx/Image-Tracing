import json

import ezdxf
import numpy as np
import pytest
import rhino3dm

from engine.part_export import export_parts
from engine.strokes import trace_shared,reverse,resolve
from tools.dxf_quality import analyse
from tools.smooth import synthetic
from tools.smooth_report import corners


@pytest.fixture(scope="module")
def shared():
    return trace_shared(synthetic(),.03)


def test_single_fit(shared):
    r = shared.report
    assert len(shared.parts)==5
    edge, = [e for e in r["edges_fitted"] if len(e["owners"])==2]
    ids = [i for p in shared.parts for i in p.displayed["edge_ids"] if abs(i)==edge["id"]]
    assert len(ids)==2 and sum(ids)==0
    assert resolve(r["edges_fitted"],ids[:1])==reverse(resolve(r["edges_fitted"],ids[1:]))
    assert max(n["gap_mm"] for n in r["nodes"])==0
    assert all(j["angle_deg"]<.01 for n in r["nodes"] for j in n["joins"] if j["g1_expected"])
    assert all(e["deviation_mm"]<=r["tolerances"]["smoothing_mm"] for e in r["edges_fitted"])
    assert corners([np.array(p.displayed["points"])/.03 for p in shared.parts])["maximum"]<.0049


def test_files(shared,tmp_path):
    for ext in ("dxf","svg","3dm"):
        path = export_parts(tmp_path/("parts."+ext),shared,13.2,source=dict(method="Synthetic",mm_per_px=.03))
        report = json.loads(path.with_suffix(path.suffix+".report.json").read_bytes())
        assert report["round_trip"] and all(obj["edge_ids"] for obj in report["exported_objects"])
    assert all(c.Geometry.IsClosed for c in rhino3dm.File3dm.Read(str(path)).Objects)
    assert " C " in (tmp_path/"parts.svg").read_text()
    doc = ezdxf.readfile(tmp_path/"parts.dxf")
    assert all(e.dxftype() in ("SPLINE","ELLIPSE","CIRCLE") for e in doc.modelspace())
    assert analyse(tmp_path/"parts.dxf")[0]["closed"]==5


def test_stale_cache(shared,tmp_path):
    from copy import deepcopy
    result = deepcopy(shared)
    del result.parts[0].displayed["edge_ids"]
    with pytest.raises(ValueError,match="shared edges"):
        export_parts(tmp_path/"edited.dxf",result,13.2,source=dict(method="Synthetic",mm_per_px=.03))
    assert not (tmp_path/"edited.dxf").exists()

