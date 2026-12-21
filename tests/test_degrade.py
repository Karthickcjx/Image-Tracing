"""Synthetic camera repeatability and individual controls."""
import json

import numpy as np
import pytest

from tools.degrade import EFFECTS, degrade


def test_capture_replay() -> None:
    """PNG pixels and metadata must replay from JSON-safe parameters."""
    clean = np.arange(137*91, dtype=np.uint8).reshape(137, 91)
    original = clean.copy()
    assert np.array_equal(degrade(clean, 0., 53)[0], clean)
    assert np.array_equal(degrade(clean, 1., 53, **{k: 1e-10 if k == "shot" else 0.
                                                for k in EFFECTS})[0], clean)
    image, params = degrade(clean, .65, 53, glare=.47, gaussian=0)
    p = json.loads(json.dumps(params, allow_nan=False))
    repeat, metadata = degrade(clean, p["severity"], p["seed"], **p["controls"])
    assert metadata == p
    assert np.array_equal(image, repeat)
    assert not np.array_equal(image, degrade(clean, .65, 54, glare=.47, gaussian=0)[0])
    assert np.array_equal(original, clean)


@pytest.mark.parametrize("effect", EFFECTS)
def test_isolated_effect(effect: str) -> None:
    """Every camera effect can act alone."""
    clean = np.random.default_rng(8).integers(0, 256, (97, 117), dtype=np.uint8)
    controls = dict.fromkeys(EFFECTS, 0.)
    controls[effect] = 1.
    image, _ = degrade(clean, 1., 12, **controls)
    assert image.dtype == clean.dtype and image.shape == clean.shape
    assert not np.array_equal(clean, image)
