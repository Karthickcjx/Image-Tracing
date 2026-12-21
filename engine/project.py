"""Portable project snapshots. Read only fixed ZIP members, never extract paths."""
import json
import math
import os
from tempfile import NamedTemporaryFile
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

import cv2
from .trace import validate
from .capture import load_image


def save(path, rgb, state):
    ok, png = cv2.imencode(".png", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
    if not ok:
        raise ValueError("Cannot encode project image.")
    with NamedTemporaryFile(dir=Path(path).parent, delete=False) as temp:
        staging = Path(temp.name)
    try:
        with ZipFile(staging, "w") as archive:
            archive.writestr("source.png", png.tobytes())
            archive.writestr("project.json", json.dumps(dict(state, version=1),
                                                       allow_nan=False), ZIP_DEFLATED)
        os.replace(staging, path)
    finally:
        staging.unlink(missing_ok=True)


def load(path):
    with ZipFile(path) as archive:
        if archive.getinfo("project.json").file_size > 100_000_000:
            raise ValueError("Project geometry too large.")
        state = json.loads(archive.read("project.json"))
        with archive.open("source.png") as stream:
            rgb, _ = load_image(stream)
    if state["version"] != 1 or not math.isfinite(state["scale"]) or state["scale"] <= 0:
        raise ValueError("Unsupported project or scale.")
    result = state["result"]
    # Saved display vertices and pass flags are caches, never the CAD authority.
    for loop in result["loops"]:
        if "segments" in loop:
            from .geometry import segment_metrics
            from .topology import rebuild
            loop["tolerance"] = state["params"]["tolerance"]
            for seg in loop["segments"]:
                seg["metrics"] = segment_metrics(seg, seg["source"], loop["tolerance"])
            if "stroke_width" not in loop:
                rebuild(loop)
    validate(result["loops"])
    for loop in result["loops"]:
        if len(loop["confidence"]) != len(loop["points"]) or not all(
                0 <= x <= 1 for x in loop["confidence"]):
            raise ValueError("Invalid edge values.")
    return rgb, state
