"""Validate the immutable held-out fixture and its known topology."""
import hashlib

import cv2
import numpy as np

from tools.heldout import cases


def test_inputs_frozen():
    images = {name: im for name, im, *_ in cases()}
    assert len(images) == 8
    digest = hashlib.sha256(b"".join(im.tobytes() for im in images.values())).hexdigest()
    assert digest == "04db0c0aac0841509ef60322e092a81fd8ab9b3d2176c13498a0ac9d534dd671"
    # Inversion precedes quantisation. Both 127.5 samples round to 128.
    expected = 255-images["pierced"]
    expected[images["pierced"] == 128] = 128
    np.testing.assert_array_equal(images["inverted"], expected)
    assert np.ptp(images["low_contrast"]) == 19


def test_reference_topology():
    for name, _, mask, outer, holes in cases():
        # Foreground is eight-connected, background four-connected.
        assert cv2.connectedComponents(mask.astype("uint8"), connectivity=8)[0]-1 == outer, name
        background = np.pad(~mask, 1, constant_values=True).astype("uint8")
        assert cv2.connectedComponents(background, connectivity=4)[0]-2 == holes, name

