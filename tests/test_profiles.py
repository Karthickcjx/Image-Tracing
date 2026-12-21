"""Source-grid profile evidence and conservative interpolation."""
import json

import cv2
import numpy as np
import pytest

from app import TraceJob
from engine.profiles import bridge, paired, review
from engine.trace import trace
from engine.verification import assess
from tools.heldout import cases, stress_cases
from tools.profile_study import bar, control


@pytest.mark.parametrize("sigma",[2.4,3.,3.5])
def test_subcontrast_pair(sigma):
    for phase in (-.4,0.,.35):
        row = control(sigma,phase)
        assert not row["half_crossing"] and row["measured"] and not row["rejected"]
        assert row["centre_max_px"]<.03 and row["width_max_px"]<.04


def test_unknown_contrast_and_competing_peaks():
    image = bar(3,.3,False)
    result = trace(image,1.,.5,mode="advanced")
    review(result,image,1.,{})
    rows = result["profiles"]["thin"]
    assert rows and all(r["low_confidence"] and "width_mm" not in r for r in rows)
    signal = np.zeros(25)
    signal[[10,14]] = 80
    assert paired(signal,195)["low_confidence"]
    assert paired(signal,None)["low_confidence"]


def test_gap_needs_real_support_and_no_corner():
    p = np.column_stack([np.arange(20),np.full(20,10.)])
    p[5,1] += .25
    bad = np.zeros(len(p),bool)
    bad[5] = True
    n = np.tile([0.,1.],(len(p),1))
    image = np.zeros((20,20),np.float32)
    def run(corners):
        return bridge(p,bad,n,corners,.5,image,200)
    assert np.array_equal(run(set()),p)
    image[11:] = 200
    assert run(set())[5,1]==10
    assert np.array_equal(run({4}),p)
    bad[5:9] = True
    assert np.array_equal(run(set()),p)


def test_glare_is_not_a_new_opening():
    image = next(r[1] for r in stress_cases() if r[0]=="edge_glare")
    params = dict(tolerance=.5,mode="advanced",min_area=4,preprocess=True,corners=True)
    old = trace(image,1.,**params)
    job = TraceJob(cv2.cvtColor(image,cv2.COLOR_GRAY2RGB),1.,dict(params,profile_review=True))
    job.run()
    assert not job.error
    result = job.result
    json.dumps(result["profiles"],allow_nan=False)
    assert result["profiles"]["glare"] and result["profiles"]["unresolved"]
    assert sum(l["hole"] for l in result["loops"])==6
    assert any(min(l["strength"])<.5 for l in result["loops"])
    assert [l["original"] for l in old["loops"]]==[l["original"] for l in result["loops"]]
    check = assess(result["loops"],1.,.5,None,profiles=result["profiles"])
    assert any("glare" in reason for reason in check["reasons"])


def test_clean_and_uniform_white_background():
    image = next(r[1] for r in cases() if r[0]=="pierced")
    for bg in (235,255):
        src = np.where(image==235,bg,image).astype("uint8")
        result = trace(src,1.,.5,mode="advanced")
        before = json.dumps(result["loops"])
        review(result,src,1.,{})
        assert not result["profiles"]["unresolved"]
        assert json.dumps(result["loops"])==before
