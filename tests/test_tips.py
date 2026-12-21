"""Tip review exercises subpixel phase, rotations, and sharpness limits."""
import json
import numpy as np
import pytest

from engine.tips import depth
from engine.trace import trace
from tools.phase_study import fixture, measure


def test_wedge_half_contrast() -> None:
    # A 90 degree wedge is the product of two orthogonal Gaussian CDFs.
    from scipy.special import ndtri
    assert depth(90)==pytest.approx(np.sqrt(2)*ndtri(1/np.sqrt(2)),abs=1e-5)
    assert depth(12)>depth(30)>depth(60)>depth(120)


def test_intersection_requires_multiscale_agreement() -> None:
    frame,truth,_ = fixture("90",43,3,.04)
    result = trace(frame,.04,.035,mode="advanced",stable_tips=True)
    corners = result["loops"][0]["tips"]
    t = min(corners,key=lambda t:np.linalg.norm(truth[0]-t["position_mm"]))
    assert len(t["alternatives"])>=2 and t["method"]=="intersection"
    json.dumps(result,allow_nan=False)


@pytest.mark.parametrize("shape,rotation",[("12",0),("30",19),("cusp",19),("150",72)])
def test_phase_stability(shape: str, rotation: int) -> None:
    rows = measure((shape,rotation,.04))
    assert all(r["detected"] for r in rows)
    assert np.ptp([r["after"] for r in rows])<=.035
    if shape=="12":
        assert all(r["flag"] and r["method"]!="intersection" for r in rows)
