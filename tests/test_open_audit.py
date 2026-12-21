import json
from pathlib import Path
import cv2
import numpy as np
from engine.parts import segment


def test_open_ledger():
    a = json.loads(Path("docs/open_curves_audit.json").read_text())
    assert a["closed_before"]==a["closed_after"]==152 and not a["changed_closed"]
    assert len(a["sources"])==54
    ids = [i for e in a["outputs"] for i in e["sources"]]
    assert sorted(ids+[r["id"] for r in a["sources"] if r["action"]=="suppress"])==list(range(1,55))
    assert all(g<=.24 for e in a["outputs"] for g in e["joins_mm"])


def test_straight_stroke_is_not_a_facet():
    im = np.full((120,120),255,np.uint8)
    cv2.line(im,(20,50),(100,50),0,2)
    r = segment(im,.03)
    assert r.report["open_audit"][0]["cause"]=="open stroke"
    assert r.open_curves[0]["review"]
    assert r.open_curves[0]["part_id"] is None


def test_no_gap_across_blank_ink():
    from engine.open_detail import join
    from shapely import box
    mask = np.zeros((30,30),np.uint8)
    args = ([[2.,10.],[10.,10.]],[[12.,10.],[19.,10.]],box(0,0,29,29),mask,0,1.,3.)
    assert join(*args) is None
    mask[10] = 255
    assert join(*args)[1]==2.
