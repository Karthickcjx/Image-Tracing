"""Resolution and verification gates must be independent of apparent precision."""
from copy import deepcopy

from engine.verification import K, assess, label
from tools.resolution import derive


def fixture():
    loops = [dict(points=[[0,0],[1,0],[1,1],[0,1]],confidence=[1]*4,hole=False)]
    plane = dict(path="ChArUco",axis_pitch=[.01,.01],grid_mm_per_px=.01,check_count=12,
                 check_rms_mm=.003,limit_mm=.02)
    return loops,plane


def test_factor_reproduced() -> None:
    assert K==derive()["k"]


def test_floor_and_sampling() -> None:
    loops,plane = fixture()
    boundary = K*.01
    assert assess(loops,.01,boundary,plane,dict(allocated=True))["status"]=="Verified"
    coarse = assess(loops,.01,boundary-1e-10,plane,dict(allocated=True))
    assert coarse["status"]=="Needs review" and "DPI" in label(coarse)
    plane["axis_pitch"] = [.04,.04]
    assert assess(loops,.01,.035,plane,dict(allocated=True))["status"]=="Needs review"


def test_uncalibrated_and_low_confidence() -> None:
    loops,plane = fixture()
    budget = dict(allocated=True)
    data = assess(loops,.01,.035,None,budget)
    assert data["status"]=="Needs review" and "fiducial" in label(data)
    assert "DPI" not in label(data)
    assert assess(loops,.01,.035,plane,budget,True)["status"]=="Needs review"
    assert assess([], .01,.035,plane,budget)["status"]=="Needs review"
    weak = deepcopy(loops)
    weak[0]["confidence"][0] = .1
    assert assess(weak,.01,.035,plane,budget)["status"]=="Needs review"
    loops[0]["tips"]=[dict(low_confidence=True)]
    assert assess(loops,.01,.035,plane,budget)["status"]=="Needs review"
