import json
import socket

import numpy as np
import pytest
from shapely.geometry import Polygon

from app import QApplication, QFileDialog, Studio, Qt
from engine.topology import advanced_loop, move_handle, symmetry_fit
from engine.trace import validate
from tools.bench import benchmark


def test_advanced_ring_regression():
    result = benchmark("advanced")
    assert result["valid_loops"] == result["circles"] == 48
    assert result["max_px"] < .5
    assert result["max_diameter_error_percent"] < .1


@pytest.mark.parametrize("mode", ["mirror x", "mirror y", "rotate 180"])
def test_symmetry_gates_and_winding(mode):
    rectangle = np.array([[0.,0.],[7,0],[7,3],[.01,3]])
    loop = advanced_loop(rectangle, np.ones(4), False, .02, .5, .5, False, mode)
    assert loop["symmetry"]["applied"]
    assert loop["symmetry"]["max_change_mm"] == pytest.approx(.005)
    assert not Polygon(loop["points"]).exterior.is_ccw
    for s in loop["segments"]:
        assert s["metrics"]["passed"]
    unchanged, report = symmetry_fit(rectangle, mode, .001)
    assert not report["applied"]
    np.testing.assert_array_equal(unchanged, rectangle)


def test_shared_controls_and_crossings():
    square = np.array([[0.,0.],[4,0],[4,4],[0,4]])
    loop = advanced_loop(square, np.ones(4), False, .02, .5, .5, False, "off")
    move_handle(loop, 0, .005, 4.)
    segs = loop["segments"]
    assert segs[0]["points"][0] == segs[-1]["points"][-1] == [.005,4.]
    assert all(s["metrics"]["passed"] for s in segs)
    inner = advanced_loop(square*.25+1, np.ones(4), True, .02, .5, .5, False, "off")
    assert Polygon(inner["points"]).exterior.is_ccw
    validate([loop, inner])
    move_handle(inner, 0, 1., -.1)
    with pytest.raises(ValueError):
        validate([loop, inner])


def test_advanced_workflow(tmp_path, monkeypatch):
    def deny(*args):
        raise AssertionError("Unexpected network access")

    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(socket, "getaddrinfo", deny)
    app = QApplication.instance() or QApplication([])
    w = Studio()
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.show()
    errors = []
    monkeypatch.setattr(w, "warn", errors.append)

    def finish():
        assert w.job.wait(30000)
        app.processEvents()
        assert not errors and not w.busy

    finish()
    w.fit_mode.setCurrentText("Advanced")
    w.run_button.click()
    finish()
    assert w.records and w.export_button.isEnabled()
    w.undo_button.click()
    assert not w.records
    w.redo_button.click()
    assert w.records
    w.mode("Nodes")
    w.overlays["Original"].setChecked(True)
    i = next(i for i,l in enumerate(w.view.loops) if l["circle"])
    loop = w.view.loops[i]
    x,y = loop["handles"][0]
    w.move_node(i, 0, x+.06, y)
    assert not errors and not w.export_button.isEnabled()
    assert "FAIL" in w.review.itemText(1)
    w.review_segment(1)
    assert "Hausdorff" in w.hint.text() and not w.grab().isNull()
    w.undo_button.click()
    assert w.export_button.isEnabled()
    w.redo_button.click()
    assert not w.export_button.isEnabled()
    w.undo_button.click()
    w.move_node(i, 0, x+.001, y)
    assert w.export_button.isEnabled() and not w.redo_button.isEnabled()
    target = tmp_path / "test.jewel"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(target), ""))
    w.save()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(target), ""))
    w.open_file()
    assert not errors
    assert w.view.loops[i]["original"] == loop["original"]
    assert w.view.loops[i]["circle"][0] == pytest.approx(x+.001)
    for ext in ("dxf","svg","3dm"):
        target = tmp_path / ("advanced."+ext)
        w.write()
        assert not errors
        report = json.loads((tmp_path/(target.name+".report.json")).read_text())
        assert report["round_trip_passed"] and report["engine"] == "advanced"
        assert all(s["passed"] and s["upper_bound"] <= .04 for s in report["curves"])
    w.close()

