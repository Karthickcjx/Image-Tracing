import numpy as np
import pytest
from PIL import Image

from engine.capture import load_image, quality, rectify
from tools.calibrate import rectify_sheet, sheet


def test_orientation_alpha_and_dpi(tmp_path):
    path = tmp_path / "scan.png"
    image = Image.new("RGBA", (4, 2))
    image.putpixel((0, 0), (10, 20, 30, 255))
    exif = image.getexif()
    exif[274] = 6
    image.save(path, exif=exif, dpi=(600, 600))
    rgb, dpi = load_image(path)
    assert rgb.shape == (4, 2, 3)
    assert rgb[0, 1].tolist() == [10, 20, 30]
    assert rgb[0, 0].tolist() == [255, 255, 255]
    assert dpi == pytest.approx(600, abs=0.02)


def test_anisotropic_scan(tmp_path):
    path = tmp_path / "sketch.png"
    Image.new("L", (100, 100)).save(path, dpi=(600, 300))
    rgb, dpi = load_image(path)
    assert dpi is None
    assert any("contrast" in warning for warning in quality(rgb))


def test_rectify():
    rgb = np.zeros((201, 301, 3), np.uint8)
    rgb[10, 30] = [200, 100, 40]
    corners = [[30, 10], [270, 10], [300, 200], [0, 200]]
    image, pitch = rectify(rgb, corners, 27, 20)
    assert image.shape == (201, 271, 3)
    assert image[0, 0].tolist() == [200, 100, 40]
    assert pitch == pytest.approx(0.1)
    with pytest.raises(ValueError):
        rectify(rgb, corners[::-1], 27, 20)
    with pytest.raises(ValueError):
        rectify(rgb, corners, 0, 20)


def test_charuco_window():
    rgb = np.array(sheet(True).convert("RGB"))
    rgb[1000:1200, 1200:1400] = 0
    image, pitch, rms = rectify_sheet(rgb)
    assert rms < 0.05
    assert pitch == pytest.approx(0.05, abs=0.0002)
    width = (image[len(image) // 2, :, 0] < 128).sum()
    assert width * pitch == pytest.approx(10, abs=0.1)
