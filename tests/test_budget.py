"""Budget gates preserve Classic behaviour and explicitly account for missing scale."""
import numpy as np
import pytest

from engine.budget import allocate, apply, describe
from engine.trace import trace
from tools.jewellery import cases


def test_linear_allocation() -> None:
    b = allocate(.035,.01,.008,.007)
    assert b["fit_mm"]==pytest.approx(.020)
    assert b["rss_mm"]<b["linear_mm"] and b["allocated"]
    assert allocate(.035,.01,.008,.007,cap=.010)["fit_mm"]==.010
    assert allocate(.035,.1,.012,.007)["fit_mm"]==.005
    assert not allocate(.035,.1,.012,.007)["allocated"]
    unknown = allocate(.035,.01,.005,None)
    assert not unknown["allocated"] and "unknown" in describe(unknown)


def test_measured_contour_fixed() -> None:
    _,gray,*_ = next(cases())
    opts = dict(mode="advanced",tolerance=.035)
    result = trace(gray,.04,**opts)
    source = [loop["original"] for loop in result["loops"]]
    apply(result,gray,.04,opts,dict(request_mm=.035,sensor_pitch=.04,calibration_mm=.003,cap_mm=.015))
    for old,loop in zip(source,result["loops"]):
        np.testing.assert_array_equal(loop["original"],old)
    assert result["max_error"]<=opts["tolerance"]<=.015
    assert result["budget"]["profile_p95_mm"]>0


def test_reject_bad_inputs() -> None:
    with pytest.raises(ValueError):
        allocate(.035,.04,0.,float("nan"))
    with pytest.raises(ValueError):
        allocate(.035,.04,0.,0.,cap=.001)
