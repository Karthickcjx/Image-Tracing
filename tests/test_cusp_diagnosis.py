"""Regression tests for stage attribution on the unmodified heart benchmark."""
import numpy as np
import pytest
import shapely as sh

from tools.cusp_diagnosis import metrics, stages
from tools.jewellery import SCALE, TOL, outline
from engine.trace import trace


def test_heart_instrumentation() -> None:
    """Instrumentation must preserve the real trace and expose the missing notch."""
    gray, truth, paths = stages()
    loop, = trace(gray, SCALE, TOL, mode="advanced")["loops"]
    np.testing.assert_array_equal(paths["Advanced fit"], outline(loop))
    np.testing.assert_array_equal(paths["Refined contour"], loop["original"])
    notch = sh.Point(truth[0])
    assert notch.distance(sh.LinearRing(paths["Raw input Otsu"])) > .20
    assert notch.distance(sh.LinearRing(paths["Engine blur and Otsu"])) == pytest.approx(.25)
    result = metrics(paths["Advanced fit"], truth)
    assert result["max_mm"] == pytest.approx(.2317539786454295)
    assert result["worst_xy_mm"] == pytest.approx(truth[0])
    assert result["direction"] == "truth_to_trace"
