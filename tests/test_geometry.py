import json
import numpy as np
import pytest
import shapely as sh

from engine.geometry import fit_contour, sample_segment, segment_metrics

T = np.arange(480)*np.pi/240
UNIT = np.column_stack([np.cos(T), np.sin(T)])


def check(segments, tolerance):
    json.dumps(segments, allow_nan=False)
    for i, seg in enumerate(segments):
        metrics = seg["metrics"]
        assert 0 <= metrics["mean"] <= metrics["max"] + 1e-12
        assert 0 <= metrics["p95"] <= metrics["max"] + 1e-12
        assert metrics["max"] <= metrics["hausdorff"] <= metrics["upper_bound"] <= tolerance
        assert metrics["passed"] and 0 <= metrics["confidence"] <= 1
        assert metrics["nodes"] >= 1
        q = sample_segment(seg, tolerance*.01)
        np.testing.assert_allclose(q[0], sample_segment(segments[i-1], tolerance*.01)[-1])
        reference = sh.LineString(seg["source"])
        assert sh.hausdorff_distance(sh.LineString(q), reference, densify=.2) <= tolerance


def test_circle_ellipse_winding_and_duplicate_cleanup():
    for scale, kind in [([3,3], "circle"), ([5,2], "ellipse")]:
        points = UNIT*scale @ np.array([[.8, -.6],[.6,.8]]) + [5,6]
        points = np.vstack([points, points[0], points[0]])[::-1]
        curves = fit_contour(points, .02)
        assert len(curves) == 1 and curves[0]["type"] == kind and curves[0]["clockwise"]
        assert fit_contour(points, .02) == curves
        check(curves, .02)


def test_arc_and_sparse_chord():
    segments = fit_contour(UNIT[:241]*5, .02)
    assert sorted(s["type"] for s in segments) == ["arc", "line"]
    check(segments, .02)
    with pytest.raises(ValueError, match="Collinear"):
        sample_segment(dict(type="arc", points=[[1,0],[2,0],[3,0]]), .01)


def test_noisy_facets():
    corners = np.array([[0,0],[7,0],[7,3],[0,3]])
    p = np.vstack([np.linspace(corners[i-1], corner, 80, endpoint=False)
                   for i, corner in enumerate(corners)])
    p += np.random.default_rng(7).normal(0,.002,p.shape)
    segments = fit_contour(p, .02)
    assert [s["type"] for s in segments] == ["line"]*4
    check(segments, .02)


def test_periodic_curvature_continuity():
    shape = UNIT*(4+.3*np.sin(3*T))[:,None]
    curves = fit_contour(shape, .025, g2=True)
    check(curves, .025)
    for i, seg in enumerate(curves):
        assert seg["type"] == "spline"
        def jet(points):
            a, b, c = np.array(points)[:3]
            v = 3*(b-a)
            acceleration = 6*(c-2*b+a)
            return np.r_[v/np.linalg.norm(v), np.linalg.det([v, acceleration])/np.linalg.norm(v)**3]
        np.testing.assert_allclose(jet(seg["points"]), -jet(curves[i-1]["points"][::-1]), atol=1e-10)


def test_unsatisfied_reference_and_reverse_distance():
    points = np.array([[0,0],[1,0],[1,1],[0,1]])
    segments = fit_contour(points, .01, reference=points+1)
    assert not any(s["metrics"]["passed"] for s in segments)
    # Both source vertices lie on the arc. Its midpoint is 1 mm off the chord.
    arc = dict(type="arc", points=[[-1,0],[0,1],[1,0]])
    metrics = segment_metrics(arc, [[-1,0],[1,0]], .1)
    assert metrics["hausdorff"] > .99 and not metrics["passed"]
    with pytest.raises(ValueError, match="Degenerate"):
        fit_contour([[0,0],[1,0],[1,0]], .01)


def test_adaptive_spline_tangent_matching():
    from engine.geometry import _tangent
    segments = fit_contour(UNIT*(4+.4*np.sin(3*T))[:,None], .02)
    check(segments, .02)
    joins = [_tangent(segments[i-1], -1) @ _tangent(s, 0)
             for i, s in enumerate(segments) if s["type"] == "spline"]
    assert joins and min(joins) > 1-1e-10
