import numpy as np
import pytest

from tools.jewellery import benchmark, directed, gaps, statistics


def test_known_bidirectional_distance():
    square = np.array([[0, 0], [1, 0], [1, 1], [0, 1]])
    moved = square + [.02, 0]
    samples = np.vstack((directed([square], [moved]), directed([moved], [square])))
    result = statistics(samples)
    assert result["max_mm"] == pytest.approx(.02)
    assert result["mean_mm"] == pytest.approx(.01, abs=.0002)
    assert result["p95_mm"] == pytest.approx(.02)


def test_missing_section_is_not_invented():
    result = gaps()
    assert result["small_gap"]["closed"]
    assert not result["missing_section"]["closed"]
    assert "exceeds" in result["missing_section"]["reason"]


def test_jewellery_regression():
    result = benchmark("advanced")
    summary = result["summary"]
    assert summary["valid_designs"] == summary["designs"] == 7, result["cases"]
    assert summary["valid_loops"] == 21
    # The sharp heart cusp is under-resolved in the raster. Measure its
    # ground-truth error separately from the contour fitting tolerance.
    assert summary["max_mm"] < .26
    assert summary["mean_mm"] < .016
    assert summary["p95_mm"] < .042
    assert summary["max_diameter_error_mm"] < .12
    assert summary["max_symmetry_mm"] < .09
    assert result["cases"]["oval_seat"]["nodes"] == 6
