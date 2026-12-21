import numpy as np
import pytest

from tools.designs import CHARTS, SIZES, cases, evaluate, rasterize, summarize


def test_sheet_layout():
    for file, boxes in CHARTS.items():
        w, h = SIZES[file]
        assert len(dict(boxes)) == 12
        for _, (x,y,right,bottom) in boxes:
            assert 0 <= x < right <= w and 0 <= y < bottom <= h


def test_raster_holes_and_island():
    square = dict(points=[[0,0],[7,0],[7,7],[0,7]])
    cutout = dict(circle=[3.5,3.5,1.1])
    island = dict(circle=[3.5,3.5,.2])
    mask = rasterize([square, cutout, island], (7,7))
    assert mask.sum() == 45 and mask[3,3] and not mask[3,4]


def test_pairing_does_not_reward_failures():
    valid = dict(nodes=7, iou=.75)
    failed = {"failure": "Gap"}
    stats = summarize([dict(classic=valid, advanced=failed), dict(classic=valid, advanced=valid)])
    assert stats["paired"] == 1 and stats["classic"]["valid"] == 2
    assert stats["advanced"]["valid"] == 1 and stats["classic"]["paired_nodes"] == 7
    assert summarize([dict(classic=failed, advanced=failed)])["advanced"]["paired_mean_iou"] is None


@pytest.mark.parametrize("mode", ["classic", "advanced"])
def test_pendant_retry_uses_source_coordinates(mode):
    image = np.full((48,48), 255, np.uint8)
    image[0:32, 8:40] = 0
    raw, retry = cases("team shared .png", image)
    assert "failure" in evaluate(raw[2], 1, mode, image == 0)[0]
    ref = np.pad(image == 0, 10)
    result, mask = evaluate(retry[2], retry[3], mode, ref)
    assert mask.shape == ref.shape and result["iou"] > .98

