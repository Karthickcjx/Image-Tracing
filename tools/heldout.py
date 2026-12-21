"""Frozen validation images. Pixel units and fit settings match tools.designs."""
import hashlib
import json
from collections.abc import Iterator
from pathlib import Path

import cv2
import numpy as np

from engine.trace import trace
from tools import distances
from tools.designs import LIMIT, MIN_AREA, MODES, rasterize

SEED = 20261220
OUTPUT = Path("build/diagnosis/heldout")


def cases() -> Iterator[tuple[str, np.ndarray, np.ndarray, int, int]]:
    """Yield image, independent clean mask and expected outer and hole counts by name."""
    rng = np.random.default_rng(SEED)
    y, x = (np.indices((768, 768)) + .5) / 4 - 96
    r = np.hypot(x, y)
    angle = np.arctan2(y, x)
    pierced = (r < 74 + 6*np.cos(6*angle)) & (r > 14)
    for a in np.arange(6)*np.pi/3:
        u = x*np.cos(a) + y*np.sin(a)
        v = y*np.cos(a) - x*np.sin(a)
        pierced &= ((u-46)/23)**2 + (v/10)**2 > 1
    bands = (abs(r-70) < 6) | (abs(r-46) < 3) | (abs(r-21) < 1.5)
    for name, shape, outer, holes in [
        ("weights_3_6_12", bands, 3, 3),
        ("pierced", pierced, 1, 7),
        ("touching", (x < -4) & (abs(y) < 40), 1, 0),
        ("low_contrast", pierced, 1, 7),
        ("inverted", pierced, 1, 7),
        ("rotated", pierced, 1, 7),
        ("noisy", pierced, 1, 7),
        ("thin_1", abs(r-61) < .5, 1, 1),
    ]:
        if name == "rotated":
            matrix = cv2.getRotationMatrix2D((383.5, 383.5), 23, 1)
            shape = cv2.warpAffine(pierced.astype(np.uint8), matrix, pierced.shape,
                                   flags=cv2.INTER_NEAREST)
        coverage = shape.reshape(192, 4, 192, 4).mean(axis=(1, 3))
        image = 235 - 215*coverage
        if name == "low_contrast":
            image = 158 - 19*coverage
        if name == "inverted":
            image = 255 - image
        if name == "noisy":
            image += rng.normal(0, 14, image.shape)
        yield name, np.rint(image).clip(0, 255).astype(np.uint8), coverage >= .5, outer, holes


def stress_cases() -> Iterator[tuple[str, np.ndarray, np.ndarray, int, int]]:
    """Independent exposure stresses with the original clean topology labels."""
    from tools.attribution import encode
    _, gray, truth, outer, holes = next(row for row in cases() if row[0]=="pierced")
    y,x = np.indices(gray.shape, dtype=float)-95.5
    values = gray.astype(float)
    for name, image in [
        ("heavy_blur", cv2.GaussianBlur(values,(0,0),3)),
        ("very_low_contrast", 124+6*(values-20)/215),
        ("strong_gradient", values*(1+.5*x/96)),
        ("edge_glare", values+185*np.exp(-.5*((x-80)**2+y*y)/12**2)),
        ("gamma_inverted", 255*encode(1-values/255)),
    ]:
        yield name, np.clip(np.rint(image),0,255).astype("uint8"), truth, outer, holes
    y,x = (np.indices((768,768))+.5)/4-96
    t = np.arctan2(y,x)-np.deg2rad(31)
    band = abs(np.hypot(x,y)-60-10*np.sin(4*t)-5*np.cos(10*t))<3.25
    coverage = band.reshape(192,4,192,4).mean(axis=(1,3))
    yield "rotated_filigree", np.rint(235-215*coverage).astype("uint8"), coverage>=.5, 1, 1


def benchmark(stress: bool = False, **kwargs) -> dict:
    """Compare traces with clean coverage masks. Reject missing or excess loops."""
    rows = {}
    for name, image, truth, outer, holes in (stress_cases() if stress else cases()):
        rows[name] = {}
        outline = distances.mask_paths(truth)
        for mode in MODES:
            row = rows[name][mode] = dict(valid=False, sha256=hashlib.sha256(image).hexdigest(),
                                          reference="clean coverage mask boundary",
                                          expected_outer=outer, expected_holes=holes)
            try:
                result = trace(image.copy(), 1., LIMIT, min_area=MIN_AREA, mode=mode, **kwargs)
            except ValueError as exc:
                row["failure"] = str(exc)
                row["distances"] = {"unavailable": str(exc)}
                continue
            loops = result["loops"]
            row["distances"], _, _ = distances.measure(distances.paths(loops), outline, unit="px")
            mask = rasterize(loops, image.shape)
            count = sum(int(l["hole"]) for l in loops)
            nodes = sum(1 if l["circle"] else len(l.get("handles", l["points"])) for l in loops)
            row.update(loops=len(loops), holes=count, nodes=nodes, fit_max_px=result["max_error"],
                       iou=int((truth & mask).sum()) / int((truth | mask).sum()))
            if "preprocess" in result:
                row["preprocess"] = result["preprocess"]
            if (len(loops)-count, count) != (outer, holes):
                row["failure"] = "Incorrect outer or hole count"
            elif any(not s["metrics"]["passed"] for l in loops for s in l.get("segments", [])):
                row["failure"] = "Failed segment"
            else:
                row["valid"] = True
    return rows


if __name__ == "__main__":
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for name, image, *_ in cases():
        if not cv2.imwrite(str(OUTPUT / f"{name}.png"), image):
            raise OSError(name)
    results = benchmark()
    (OUTPUT / "results.json").write_text(json.dumps(results, indent=2), encoding="utf8")
    for name, pair in results.items():
        print(name, *(pair[m].get("failure", "pass") for m in MODES))

