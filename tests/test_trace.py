import json

import numpy as np
import pytest

from engine.trace import trace, validate
from tools.bench import benchmark


def test_synthetic_ring_benchmark():
    report = benchmark()
    assert report["valid_loops"] == 48
    assert report["max_px"] < 0.5
    assert report["max_diameter_error_percent"] < 0.1


def ring():
    y, x = np.mgrid[:512, :512] + 0.5
    radius = np.hypot(x - 256.3, y - 255.8)
    return (np.clip(abs(radius - 160) - 19.5, 0, 1) * 255).astype(np.uint8)


@pytest.mark.parametrize("light", [False, True])
def test_circle_accuracy_and_determinism(light):
    image = 255 - ring() if light else ring()
    result = trace(image, 0.05, 0.02)
    assert json.loads(json.dumps(result)) == trace(image, 0.05, 0.02)
    assert result["max_error"] <= 0.02
    hole, outer = sorted(result["loops"], key=lambda loop: not loop["hole"])
    assert hole["hole"] and not outer["hole"]
    for loop, radius in [(hole, 7), (outer, 9)]:
        assert loop["circle"] == pytest.approx([12.815, 12.79, radius], abs=0.005)
        assert len(loop["confidence"]) == len(loop["points"])
        assert 0 <= min(loop["confidence"]) <= max(loop["confidence"]) <= 1


def test_rectangle_and_weak_edges():
    image = np.full((100, 200), 180, dtype=np.uint8)
    image[10:90, 20:180] = 155
    result = trace(image, 0.1, 0.02, threshold=166)
    loop, = result["loops"]
    assert loop["circle"] is None
    assert max(loop["confidence"]) < 0.5
    assert result["max_error"] <= 0.02
    assert np.ptp(loop["points"], axis=0) == pytest.approx([16, 8], abs=0.03)


def test_invalid_input():
    with pytest.raises(ValueError, match="scale"):
        trace(ring(), -1, 0.01)
    with pytest.raises(ValueError, match="No outlines"):
        trace(np.zeros((50, 50), dtype=np.uint8), 1, 0.01)
    with pytest.raises(ValueError, match="frame"):
        trace(ring()[:256], 0.05, 0.02)


def test_invalid_topology():
    with pytest.raises(ValueError, match="crosses"):
        validate([dict(points=[[0, 0], [1, 0], [0, 1], [1, 1]], hole=False)])
    with pytest.raises(ValueError, match="misplaced"):
        validate([dict(points=[[0, 0], [1, 0], [0, 1]], hole=True)])
    result = trace(ring(), 0.05, 0.02)
    result["loops"][0]["circle"][0] += 3
    with pytest.raises(ValueError, match="overlap"):
        validate(result["loops"])
