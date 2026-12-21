"""Integration checks for self-referenced reports in both interpretations."""
import json
import numpy as np
import pytest

from tools.designs import evaluate, overlay
from tools.design_report import Report


@pytest.mark.parametrize("kind", ["centreline", "region"])
def test_line_panel(kind: str, tmp_path) -> None:
    """A closed ink stroke has both a skeleton and an enclosed background."""
    y, x = np.mgrid[:96,:96]
    ink = np.abs(np.hypot(x-48,y-48)-26) < 2
    gray = np.where(ink,0,255).astype("uint8")
    row = dict(name="Ring", file="local.png", variant=kind)
    masks, overlays = {}, {}
    for mode in ("classic", "advanced"):
        row[mode], masks[mode] = evaluate(gray,1,mode,ink,overlays,interpretation=kind)
        assert row[mode]["reference"] == "self-referenced " + kind
        distances = row[mode]["distances"]
        assert [b["t"] for b in distances["bands"]] == [1,2,3]
        assert distances["hd95"] <= distances["hausdorff"]
        json.dumps(row[mode],allow_nan=False)
    report = Report()
    report.add(row,gray,ink,masks,overlays)
    output = tmp_path/"preview.html"
    report.save(output, dict(tolerance_px=.5,min_area_px2=4,summary={}))
    text = output.read_text(encoding="utf8")
    assert text.count("<dt>Chamfer</dt>") == 2
    assert text.count("Tolerance overlay") == 4
    assert "Metrics unavailable" not in text


def test_outside_band_only() -> None:
    """A raster difference receives no error colour without an out-of-band sample."""
    mask = np.eye(4,dtype=bool)
    pixels = overlay(mask,np.array([[2.2,.5]]),np.array([[.5,3.1]]))
    assert pixels[0,2,2] > pixels[0,2,0]
    assert pixels[3,0,0] > pixels[3,0,2]
    assert (pixels[0,1] == 255).all()

