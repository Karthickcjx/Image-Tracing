"""Topology and dimensional invariants for centreline fitting."""
import copy
import json

import numpy as np
import pytest

from engine.linefit import fit_graph, validate_graph


def edge(start: int, end: int, points: list) -> dict:
    """Graph fixture in original pixel coordinates."""
    return dict(start=start, end=end, points=points, width=3., closed=start == end)


@pytest.mark.parametrize("mode", ["classic", "advanced"])
def test_junction(mode: str) -> None:
    graph = dict(edges=[edge(0,1,[[0,0],[1,0],[2,0]]), edge(1,2,[[2,0],[3,0]]),
                        edge(1,3,[[2,0],[2,3]])])
    curves = fit_graph(graph, .1, .02, mode)
    assert json.loads(json.dumps(curves)) == fit_graph(graph, .1, .02, mode)
    assert curves[0]["points"][-1] == curves[1]["points"][0] == curves[2]["points"][0] == [.2,0]
    assert all(not c["closed"] and c["stroke_width"] == pytest.approx(.3) for c in curves)
    bad = copy.deepcopy(curves)
    bad[2]["points"][0][1] += .01
    with pytest.raises(ValueError):
        validate_graph(bad)
    with pytest.raises(ValueError):
        fit_graph(dict(edges=graph["edges"]+[edge(4,5,[[1,-1],[1,1]])]), .1, .02)


def test_loop_with_join_and_free_ring() -> None:
    t = np.arange(96)*np.pi/48
    circle = np.column_stack((np.cos(t),np.sin(t)))
    graph = dict(edges=[edge(0,0,circle.tolist()), edge(0,1,[[1.,0],[2.,0]]),
                        edge(2,2,(circle+4).tolist())])
    curves = fit_graph(graph, 1., .01)
    assert curves[0]["closed"] and curves[0]["points"][0] == [1.,0]
    assert curves[0]["segments"][-1]["points"][-1] == [1.,0]
    assert curves[2]["circle"] == pytest.approx([4,4,1])
    assert curves[0]["points"][0] != curves[0]["points"][-1]


def test_open_arc() -> None:
    t = np.linspace(0, np.pi/2, 80)
    points = np.column_stack((np.cos(t),np.sin(t)))
    curve, = fit_graph(dict(edges=[edge(1,2,points.tolist())]), 1., .01)
    segment, = curve["segments"]
    assert segment["type"] == "arc" and segment["metrics"]["upper_bound"] <= .01
    assert segment["edges"] + 1 == len(curve["points"])
    segment["metrics"]["passed"] = False
    with pytest.raises(ValueError):
        validate_graph([curve])


def test_conflicting_simplification_reverts_to_checked_source() -> None:
    """A line shortcut through a neighbouring stroke must never survive."""
    graph = dict(edges=[edge(0,1,[[0.,0.],[1.,.2],[2.,0.]]),
                        edge(2,3,[[1.,-.5],[1.,.1]])])
    curves = fit_graph(graph, 1., .25)
    assert curves[0]["fallback"] == "source spans"
    assert curves[0]["points"] == graph["edges"][0]["points"]
    assert all(s["metrics"]["passed"] for c in curves for s in c["segments"])
