"""Check clean CAD rendering independently of subsequent capture effects."""
import numpy as np
import pytest

from tools.render_cad import cases


def test_cad_inventory_and_scale() -> None:
    designs = list(cases(.08))
    assert len({name for name, _, _ in designs}) == 8
    assert sum(len(truth) for _, _, truth in designs) == 23
    for _, image, truth in designs:
        assert image.shape == (256, 256) and image.dtype == np.uint8
        assert all(not np.array_equal(p[0], p[-1]) for p in truth)
    name, image, truth = next(cases())
    assert name == designs[0][0] and image.shape == (512, 512)
    np.testing.assert_array_equal(truth, designs[0][2])
    np.testing.assert_allclose(np.linalg.norm(truth[0] - 10.24, axis=1), 6.)
    assert image[256, 256] == image[256, 410] == 230
    assert image[256, 400] == 35
    assert np.any((image > 35) & (image < 230))


@pytest.mark.parametrize("pitch", [0., -1., np.inf, np.nan])
def test_invalid_pitch(pitch: float) -> None:
    with pytest.raises(ValueError, match="pitch"):
        next(cases(pitch))
