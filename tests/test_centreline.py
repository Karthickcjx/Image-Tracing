"""Known topology, dimensions and antialiased offsets of synthetic strokes."""
import cv2
import numpy as np
import pytest

from engine.preprocess import preprocess
from engine.centreline import graph


def blank() -> np.ndarray:
    return np.full((160,200),255,np.uint8)


def test_correction_backtracking() -> None:
    """A local correction must not swap the order of two nearby paths."""
    from engine.centreline import _safe_corrections
    from engine.linefit import _conflicts
    raw = [np.array([[0.,y],[1.,y],[2.,y]]) for y in (0,1,3)]
    edges = [dict(points=p.tolist(),start=2*i,end=2*i+1,closed=False) for i,p in enumerate(raw)]
    edges[0]["points"][1][1] = .6
    edges[1]["points"][1][1] = .4
    edges[2]["points"][1][1] = 3.1
    assert _conflicts(edges) == {0,1}
    assert _safe_corrections(edges,raw) == {0:.5,1:.5}
    assert not _conflicts(edges)
    assert edges[2]["points"][1][1] == 3.1


@pytest.mark.parametrize('width',[1,3,6,12])
def test_bar(width: int) -> None:
    im = blank()
    im[65:65+width,20:180] = 0
    data = graph(preprocess(im))
    edge, = data["edges"]
    p = np.asarray(edge["points"])
    assert edge["width"] == pytest.approx(width, abs=.5)
    assert data["report"]["endpoints"] == 2 and not edge["closed"]
    assert p[:,0].min() <= 20 + width/2 + 1e-6
    assert p[:,0].max() >= 180 - width/2 - 1e-6


@pytest.mark.parametrize("offset", [-.42, -.21, .17, .37])
def test_subpixel(offset: float) -> None:
    im = blank()
    y = np.arange(len(im))+.5
    center = 70.5+offset
    im[:,20:180] = np.rint(255*np.clip(abs(y-center)-2,0,1))[:,None]
    edge, = graph(preprocess(im))["edges"]
    assert np.max(abs(np.array(edge["points"])[:,1]-center)) < .15


@pytest.mark.parametrize("kind,ends,junctions,cycles", [
    ("tee",3,1,0), ("cross",4,1,0), ("ring",0,0,1),
    ("eight",0,1,2), ("spiral",2,0,0),
])
def test_topology(kind: str, ends: int, junctions: int, cycles: int) -> None:
    im = blank()
    if kind == "tee":
        cv2.line(im,(100,80),(100,144),0,3)
        cv2.line(im,(25,80),(175,80),0,3)
    elif kind == "cross":
        cv2.line(im,(40,20),(160,140),0,3)
        cv2.line(im,(40,140),(160,20),0,3)
    elif kind == "ring":
        cv2.circle(im,(100,80),55,0,3)
    elif kind == "eight":
        angle = np.linspace(0,2*np.pi,500)
        p = np.stack([65*np.sin(angle),35*np.sin(2*angle)],axis=1)
        cv2.polylines(im,[np.rint(p+[100,80]).astype(np.int32)],True,0,3)
    else:
        angle = np.linspace(0,4*np.pi,500)
        p = np.stack([np.cos(angle),np.sin(angle)],axis=1)*(10+4*angle[:,None])
        cv2.polylines(im,[np.rint(p+[100,80]).astype(np.int32)],False,0,3)
    data = graph(preprocess(im))
    report = data["report"]
    assert (report["endpoints"],report["junctions"]) == (ends,junctions)
    assert sum(e["closed"] for e in data["edges"]) == cycles
    if kind in ("tee","cross"):
        for edge in data["edges"]:
            p = np.array(edge["points"])
            assert np.linalg.norm(p[[0,-1]]-[100.5,80.5],axis=1).min() < 1.5


def test_comb() -> None:
    im = blank()
    for x in range(40,170,20):
        im[74:81,x-2:x+3] = 0
    im[78:83,10:190] = 0
    prepared = preprocess(im)
    assert len(graph(prepared,0)["edges"]) > 1
    data = graph(prepared)
    assert len(data["edges"]) == 1
    assert data["report"]["pruned"]
    assert not data["report"]["remaining_candidates"]
    assert np.ptp(np.array(data["edges"][0]["points"])[:,0]) >= 175

def test_junction_correction_restores_arm_order() -> None:
    from engine.centreline import _safe_corrections
    original = [np.array([[0., y], [1., y], [2., .5]]) for y in (0., 1.)]
    edges = [dict(start=i, end=2, closed=False, points=p.tolist()) for i, p in enumerate(original)]
    edges[0]["points"][1][1] = .6
    edges[1]["points"][1][1] = .4
    assert _safe_corrections(edges, original) == {0: 0., 1: 0.}
    for edge, points in zip(edges, original):
        np.testing.assert_array_equal(edge["points"], points)


def test_circle_crossing_between_mesh_vertices() -> None:
    """An analytic circle would cross the line even though its chords miss it."""
    from engine.linefit import fit_graph
    t = np.arange(31) * (2*np.pi/31)
    circle = np.column_stack((np.cos(t), np.sin(t)))
    edges = [dict(start=0, end=0, closed=True, width=1., points=circle),
             dict(start=1, end=2, closed=False, width=1., points=[[-.9995,-1],[-.9995,1]])]
    loops = fit_graph({"edges": edges}, 1., .035, smoothing=0.)
    assert loops[0]["fallback"] == "source spans"
    assert min(x for x, y in loops[0]["points"]) > -.9995

