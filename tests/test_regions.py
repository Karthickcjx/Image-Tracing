"""Region hierarchy, suggestions and optional gap diagnostics."""
import numpy as np
import pytest
from shapely.geometry import Polygon

from engine.trace import trace
from engine.preprocess import preprocess
from engine.regions import suggest


def test_nested_cells() -> None:
    """Three drawn rings enclose two annuli and a central disc."""
    y,x = np.indices((170,170)) + .5
    r = np.hypot(x-85,y-85)
    drawing = np.where((abs(r-60)<3)|(abs(r-40)<3)|(abs(r-20)<3),0,255).astype("uint8")
    result = trace(drawing,.1,.05,mode="advanced",interpretation="region",gap_mm=.8)
    assert result["regions"]["enclosed"] == 3
    assert len(result["regions"]["close_pairs"]) == 2
    assert sum(l["hole"] for l in result["loops"]) == 2
    for loop in result["loops"]:
        assert Polygon(loop["points"]).exterior.is_ccw == loop["hole"]


def test_intent() -> None:
    """A thin open wire and a pierced solid have different interpretations."""
    a = np.full((160,160),255,np.uint8)
    a[80,30:130] = 0
    assert suggest(preprocess(a))["suggested"] == "centreline"
    with pytest.raises(ValueError,match="No enclosed"):
        trace(a,.1,.05,interpretation="region")
    a[30:130,30:130] = 0
    a[55:90,55:90] = 255
    assert suggest(preprocess(a))["suggested"] == "region"
    assert trace(a,.1,.05,interpretation="auto")["preprocess"]["used"] == "region"

