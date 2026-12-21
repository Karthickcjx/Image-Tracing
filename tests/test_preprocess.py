"""Preprocessing invariants measured independently of the supplied artwork."""
import json
from pathlib import Path

import ezdxf
import numpy as np
import pytest

from engine.export import export
from engine.preprocess import preprocess
from engine.trace import trace


def bar(width: int) -> np.ndarray:
    """A flat-ended stripe of known pixel width, away from all borders."""
    gray = np.full((128, 192), 255, np.uint8)
    gray[60:60+width, 24:168] = 0
    return gray


def band(size: int) -> np.ndarray:
    """Pixel coverage approximation of an 8 mm ring on a 16 mm square."""
    y, x = np.mgrid[:size, :size] + .5 - size/2
    radius = np.hypot(x, y)
    return np.uint8(255*np.clip(abs(radius - size*3.5/16) - size*.5/16 + .5, 0, 1))


@pytest.mark.parametrize("width", [1, 2, 3, 6, 12])
def test_stroke_scale_and_threshold(width: int) -> None:
    result = preprocess(bar(width))
    assert result.report["stroke_px"] == pytest.approx(width, abs=.5)
    assert result.transform.scale == int(np.ceil(3/width))
    assert not result.report["capped"]


def test_scale_cap_and_transform() -> None:
    result = preprocess(bar(1), .1, min_stroke_px=6., max_upscale=2)
    transform = result.transform
    assert transform.scale == 2
    assert result.report["capped"] and result.report["warnings"]
    xy = np.array([[0., 0.], [24.5, 60.5], [192., 128.]])
    scaled = (xy + transform.pad)*transform.scale
    np.testing.assert_allclose(transform.to_original(scaled), xy, atol=1e-12)
    np.testing.assert_allclose(transform.to_mm(scaled), xy*.1, atol=1e-12)


def test_polarity_and_determinism() -> None:
    rgb = np.repeat(bar(6)[:, :, None], 3, axis=2)
    before = rgb.copy()
    dark = preprocess(rgb)
    light = preprocess(255-rgb)
    again = preprocess(rgb)
    np.testing.assert_array_equal(rgb, before)
    assert dark.report["method"] == "otsu"
    assert dark.report["polarity"] == "dark" and light.report["polarity"] == "light"
    assert dark.binary_mask.dtype == np.uint8
    assert set(np.unique(dark.binary_mask)) == {0,255}
    np.testing.assert_array_equal(dark.binary_mask, light.binary_mask)
    np.testing.assert_array_equal(dark.binary_mask, again.binary_mask)
    np.testing.assert_array_equal(dark.grayscale, again.grayscale)
    assert json.dumps(dark.report, allow_nan=False) == json.dumps(again.report, allow_nan=False)


def test_uneven_background() -> None:
    gray = np.tile(np.linspace(95,250,192,dtype=np.uint8), (128,1))
    gray[60:66,24:168] -= 80
    result = preprocess(gray, polarity="dark")
    assert result.report["method"] == "adaptive"
    assert result.report["uniformity"] < preprocess(bar(6)).report["uniformity"]


def test_speckles_and_enclosed_hole() -> None:
    gray = band(256)
    gray[2,2] = 0
    result = preprocess(gray, 16/256, min_area_mm2=.05)
    assert result.report["removed_components"] == 1
    mask = result.binary_mask
    assert mask[mask.shape[0]//2, mask.shape[1]//2] == 0
    assert mask.any()


@pytest.mark.parametrize("mode", ["classic", "advanced"])
def test_border_contact(mode: str) -> None:
    gray = bar(6)
    gray[60:66,:24] = 0
    prepared = preprocess(gray, .1)
    y,x = np.nonzero(prepared.binary_mask)
    h,w = prepared.binary_mask.shape
    assert min(y.min(),x.min(),h-1-y.max(),w-1-x.max()) >= 24
    loop, = trace(gray, .1, .05, mode=mode, preprocess=True)["loops"]
    assert np.min(loop["points"],axis=0) == pytest.approx([0,6], abs=.05)
    assert np.max(loop["points"],axis=0) == pytest.approx([16.8,6.6], abs=.05)


@pytest.mark.parametrize("mode", ["classic", "advanced"])
def test_export_without_resampling(tmp_path: Path, mode: str) -> None:
    """Physically identical circles must survive two independent DXF reads."""
    dimensions = []
    for enabled in [False, True]:
        loops = trace(band(512), 16/512, .035, mode=mode, preprocess=enabled)["loops"]
        path = tmp_path / f"{enabled}.dxf"
        export(path, loops, 16, source=dict(method="Synthetic",mm_per_px=16/512))
        circles = list(ezdxf.readfile(path).modelspace())
        assert len(circles) == 2 and all(e.dxftype() == "CIRCLE" for e in circles)
        dimensions.append(sorted((*e.ocs().to_wcs(e.dxf.center), e.dxf.radius) for e in circles))
    np.testing.assert_allclose(*dimensions, atol=.001, rtol=0)


@pytest.mark.parametrize("mode", ["classic", "advanced"])
def test_scale_invariance(mode: str) -> None:
    radii = []
    for size in [256,512,1024]:
        loops = trace(band(size), 16/size, .035, mode=mode, preprocess=True)["loops"]
        radii.append(sorted(loop["circle"][2] for loop in loops))
    np.testing.assert_allclose(radii, [[3.,4.]]*3, rtol=0, atol=.035/2)
    assert np.max(np.ptp(radii, axis=0))*2 <= .035
