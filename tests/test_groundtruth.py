"""Registration, one-to-one identities, independent checks and region reporting."""
import json
import numpy as np
import pytest
import shapely as sh

from tools.groundtruth import register, project, read_model, run, page, compare, boundary
from tools.groundtruth_controls import fixture


@pytest.mark.parametrize("index",range(4))
def test_auto_region_repeatable(tmp_path,index):
    model,png = fixture(tmp_path,index)
    before = model.read_bytes()
    first = run(model,png,layers=["bead"],synthetic=True)
    second = run(model,png,layers=["bead"],synthetic=True)
    assert before==model.read_bytes()
    assert first["registration"]["check_max_px"]==0
    assert first["recall"]==first["precision"]==1
    assert not first["eligible_for_hand_accuracy"]
    assert json.dumps(first,allow_nan=False)==json.dumps(second,allow_nan=False)
    assert page(first,png)==page(second,png)
    assert first["classification"]["scored"]==first["reference_count"]


def test_rotated_and_withheld():
    a = [[0,0,7,9],[1,0,7,19],[1,2,27,19]]
    r = register(a)
    assert r["check_max_px"]==0
    assert np.allclose(project([[2,3]],r),[[37,29]])
    for delta in (1.,1.01):
        b = register(a+[[2,3,37+delta,29]])
        assert r["matrix"]==b["matrix"]
        assert b["check_max_mm"]==pytest.approx(delta/10)
        assert ("unreliable" in b["status"])==(delta>1)
    with pytest.raises(ValueError):
        register(a[:2])
    with pytest.raises(ValueError):
        register(a+[a[0]])


def test_csv_roi_and_manual(tmp_path):
    model,png = fixture(tmp_path,0)
    labels = tmp_path/"labels.csv"
    labels.write_text("part_id,type\n0,pearl\n")
    pairs = [[0,20,0,0],[30,20,600,0],[0,0,0,402]]
    data = run(model,png,pairs=pairs,labels=labels,roi=[(0,0),(190,0),(190,200),(0,200)])
    assert data["reference_count"]==data["part_count"]==1
    assert not data["eligible_for_hand_accuracy"]
    assert data["matches"][0]["expected"]=="pearl"
    assert "REGISTRATION UNRELIABLE" in page(data,png)
    assert data["classification"]["accuracy"]==0
    assert len(data["curves"])==4 and not data["curves"][-1]["closed"]


def test_no_mismatched_plane(tmp_path):
    model,png = fixture(tmp_path,1)
    moved = tmp_path/"different.png"
    png.rename(moved)
    with pytest.raises(ValueError,match="unique picture"):
        run(model,moved)
    _,_,rows = read_model(model,["bead"])
    assert len(rows)==3 and rows[1]["parent_id"]==0
    assert rows[0]["area_mm2"]==pytest.approx(np.pi*(115/20)**2,rel=.001)


def test_shift_and_one_to_one():
    a = sh.box(0,0,10,10)
    b = sh.box(1,0,11,10)
    exact = compare({3:a},{1:a},.1)
    assert exact["matches"][0]["iou"]==1
    assert exact["matches"][0]["visible"]["pooled"]["mm"]["maximum"]==0
    shifted = compare({3:a},{1:b},.1)
    assert shifted["matches"][0]["iou"]==pytest.approx(9/11)
    assert shifted["matches"][0]["visible"]["pooled"]["mm"]["maximum"]==pytest.approx(.1)
    duplicate = compare({3:a,4:a},{1:a},.1)
    assert duplicate["recall"]==.5 and len(duplicate["unmatched_reference"])==1
    assert compare({3:a},{},.1)["unmatched_reference"]==[3]


def test_split_merge_and_nesting():
    pieces = {1:sh.box(0,0,5,10),2:sh.box(5,0,10,10)}
    full = {8:sh.box(0,0,10,10)}
    assert compare(pieces,full,.01)["merged"]==[dict(id=8,covers=[1,2])]
    assert compare(full,pieces,.01)["split"]==[dict(id=8,covers=[1,2])]
    assert not compare({**full,9:sh.box(1,1,3,3)},full,.01)["merged"]


def test_declared_hidden_portions_excluded():
    a = sh.box(0,0,10,10)
    b = sh.box(0,0,8,10)
    visible = compare({1:a},{2:b},.02,exclusions={1:sh.box(7,-1,13,12)})
    assert visible["matches"][0]["visible"]["pooled"]["px"]["maximum"]<1e-10
    assert boundary(a.exterior,b.exterior,.02)["pooled"]["px"]["maximum"]==2
