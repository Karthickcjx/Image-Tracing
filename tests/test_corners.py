"""Verify corner evidence against held-out analytic shapes."""
import numpy as np
from engine.corners import candidates, recover
from engine.trace import trace
from tools.corner_cases import cases, benchmark
from tools.cusp_diagnosis import stages, metrics
from tools.jewellery import outline


def test_corner_controls() -> None:
    """No control may pay for reconstruction with worse mean, tail or complexity."""
    for name,row in benchmark().items():
        a,b = row["before"], row["after"]
        assert b["mean_mm"] <= a["mean_mm"] and b["p95_mm"] <= a["p95_mm"], name
        assert b["nodes"] <= a["nodes"]*1.02 and not b["failed_segments"]
        if name in ("circle","ellipse"):
            assert not b["corners"]
        elif name.startswith("cusp"):
            assert b["corner_mm"] <= a["corner_mm"]
        else:
            assert b["corner_mm"] < a["corner_mm"]


def test_noise_and_cap() -> None:
    """Noise reduces confidence and a tight sanity cap keeps the raw tip."""
    clean, noisy = list(cases())[:2]
    t = clean[2]
    points = np.vstack([np.linspace(t[i-1],p,200,endpoint=False) for i,p in enumerate(t)])
    a,b = [candidates(points, row[1]) for row in (clean,noisy)]
    assert np.mean([r["confidence"] for r in a]) > np.mean([r["confidence"] for r in b])
    output = recover(points,points+1.,a,max_shift_px=.05)
    assert a and all(r["fallback"] for r in a)
    for r in a:
        np.testing.assert_array_equal(output[r["index"]],points[r["index"]])


def test_heart_truth() -> None:
    """The restored notch must meet the CAD target and every independent fit gate."""
    gray, truth, paths = stages()
    result = trace(gray,.04,.035,mode="advanced",corners=True)
    loop, = result["loops"]
    assert all(s["metrics"]["passed"] for s in loop["segments"])
    assert len(loop["corners"]) == 2
    before = metrics(paths["Advanced fit"],truth)
    after = metrics(outline(loop),truth)
    assert after["max_mm"] < .05
    assert after["mean_mm"] < before["mean_mm"]
    assert after["p95_mm"] < before["p95_mm"]

