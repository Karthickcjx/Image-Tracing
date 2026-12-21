"""Independent corner and smooth controls, measured in millimetres.

The first vertex of each polygon is its test tip. The cusp is a 12°
convex spike. Rasterization uses 8x supersampling followed by a 0.65 px
Gaussian point spread. Noisy pairs use the same geometry and sigma 12
greyscale noise. Smooth references use 4096 parametric samples.
"""
from collections.abc import Iterator
import json

import cv2
import numpy as np
import shapely as sh

from engine.trace import trace
from tools.jewellery import directed, outline, statistics

PITCH = .04
TOLERANCE = .035
SEED = 20261221


def _render(points: np.ndarray) -> np.ndarray:
    """Rasterize continuous pixel-edge coordinates into a 512-square image."""
    scale = 8
    image = np.full((512*scale, 512*scale), 230, np.uint8)
    cv2.fillPoly(image, [np.rint(points*scale-.5).astype(np.int32)], 35)
    down = cv2.resize(image, (512,512), interpolation=cv2.INTER_AREA)
    return cv2.GaussianBlur(down, (7,7), .65)


def cases() -> Iterator[tuple[str, np.ndarray, np.ndarray, int | None]]:
    """Yield case name, uint8 image, exact design in pixels and test vertex."""
    rng = np.random.default_rng(SEED)
    for name, angle in [("acute",30), ("right",90), ("obtuse",150), ("cusp",12)]:
        half = np.radians(angle/2)
        x, y = 211*np.array([np.sin(half), np.cos(half)])
        polygon = np.array([[0.,0.], [x,y], [x,350.], [-x,350.], [-x,y]])
        skew = np.radians(7)
        rotation = [[np.cos(skew), np.sin(skew)], [-np.sin(skew), np.cos(skew)]]
        truth = (polygon-[0,175]) @ rotation + [256.23,255.69]
        gray = _render(truth)
        yield name, gray, truth, 0
        noisy = gray + rng.normal(0, 12, gray.shape)
        yield name+"_noisy", np.clip(np.rint(noisy), 0, 255).astype(np.uint8), truth, 0
    theta = np.linspace(0, 2*np.pi, 4096, endpoint=False)
    unit = np.column_stack([np.cos(theta), np.sin(theta)])
    for name, radii in [("circle",(164,164)), ("ellipse",(190,106))]:
        truth = unit*radii + [256.23,255.69]
        yield name, _render(truth), truth, None


def _measure(image: np.ndarray, truth: np.ndarray, tip: int | None, enabled: bool) -> dict:
    """Measure tip-to-boundary error independently from the global sampled distances."""
    result = trace(image, PITCH, TOLERANCE, mode="advanced", corners=enabled)
    loop, = result["loops"]
    fitted = outline(loop)
    design = truth*PITCH
    samples = np.vstack([directed([design],[fitted]), directed([fitted],[design])])
    failed = sum(not s["metrics"]["passed"] for s in loop.get("segments", []))
    return dict(**statistics(samples),
                corner_mm=None if tip is None else sh.Point(design[tip]).distance(sh.LinearRing(fitted)),
                corners=len(loop.get("corners", [])), failed_segments=failed,
                nodes=1 if loop["circle"] else len(loop.get("handles", loop["points"])))


def benchmark() -> dict:
    """Compare advanced tracing with and without corner-aware refinement."""
    output = {}
    for name, image, truth, tip in cases():
        row = output[name] = {}
        for enabled, label in [(False, "before"), (True, "after")]:
            try:
                row[label] = _measure(image, truth, tip, enabled)
            except ValueError as exc:
                row[label] = {"failure": str(exc)}
    return output


if __name__ == "__main__":
    print(json.dumps(benchmark(), indent=2, allow_nan=False))
