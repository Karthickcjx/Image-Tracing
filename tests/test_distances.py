"""Independent checks of directed samples and spatial units."""
import json

import numpy as np
import pytest

from tools.distances import mask_paths, measure, paths, samples


LINE = np.array([[0., 0.], [100., 0.]])


def test_identity_and_spacing() -> None:
    """Closed loops omit the duplicate seam, open paths include both ends."""
    square = np.array([[0,0],[1,0],[1,1],[0,1],[0,0]])
    assert len(samples([square], .5)) == 8
    result, missed, extra = measure([LINE, square], [LINE, square])
    assert result["hausdorff"] == result["hd95"] == result["chamfer"] == 0
    assert all(b["precision"] == b["recall"] == b["f_score"] == 1 for b in result["bands"])
    assert not len(missed) and not len(extra)
    json.dumps(result, allow_nan=False)


@pytest.mark.parametrize("unit,offset", [("px", 2), ("mm", .035)])
def test_offset(unit: str, offset: float) -> None:
    """An inclusive tolerance accepts a line exactly on the band edge."""
    result, missed, extra = measure([LINE+[0, offset]], [LINE], unit)
    for key in ("hausdorff","hd95","chamfer"):
        assert result[key] == pytest.approx(offset)
    assert [b["f_score"] for b in result["bands"]] == [0.,1.,1.]
    assert len(missed) == len(extra) > 0
    assert np.all(missed[:,1] == 0) and np.all(extra[:,1] == offset)


def test_missing_and_extra() -> None:
    """Missing half drops recall. Reversing the arguments drops precision."""
    result, missed, extra = measure([LINE/2], [LINE])
    band = result["bands"][0]
    assert band["precision"] == 1 and band["recall"] == pytest.approx(.5, abs=.015)
    assert len(missed) and not len(extra)
    reversed_result, missed, extra = measure([LINE], [LINE/2])
    other = reversed_result["bands"][0]
    assert other["recall"] == 1 and other["precision"] == band["recall"]
    assert other["f_score"] == band["f_score"]
    assert len(extra) and not len(missed)


def test_mask_boundaries_and_holes() -> None:
    """Exact cell boundaries include border contacts and enclosed voids."""
    image = np.ones((8,11), bool)
    image[2:5,3:7] = False
    outlines = mask_paths(image)
    assert len(outlines) == 2
    assert len(samples(outlines, 1)) == 2*(8+11+3+4)
    hole, = mask_paths(image, "region")
    np.testing.assert_array_equal(hole.min(0), [3,2])
    np.testing.assert_array_equal(hole.max(0), [7,5])
    wire, = mask_paths(image[:1], "centreline")
    np.testing.assert_array_equal(wire[[0,-1]], [[.5,.5],[10.5,.5]])
    assert "unavailable" in measure([LINE], mask_paths(~image, "region"))[0]


def test_native_paths() -> None:
    """Do not close open strokes or substitute coarse display vertices."""
    open_stroke, circle = paths([dict(closed=False, segments=[dict(type="line", points=LINE)]),
                                 dict(circle=[2,3,4])])
    np.testing.assert_array_equal(open_stroke, LINE)
    assert len(circle)>100 and np.array_equal(circle[0],circle[-1])
    assert 4*(1-np.cos(np.pi/(len(circle)-1))) <= .0005
