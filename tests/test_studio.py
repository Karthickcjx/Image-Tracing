import json
import os
import socket
import sys

if sys.platform != "win32":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from app import QApplication, QFileDialog, QMessageBox, Qt, Studio


def test_offline_studio(tmp_path, monkeypatch):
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
        assert w.job.wait(15000)
        app.processEvents()
        assert not errors and not w.busy
        assert w.view.loops

    finish()
    assert len(w.view.loops) == 51
    w.layer("Edge strength", True)
    w.mode("Nodes")
    assert not w.grab().isNull()
    x, y = w.view.loops[0]["points"][0]
    w.move_node(0, 0, x+.001, y)
    assert w.index == 1
    w.undo_button.click()
    assert w.view.loops[0]["points"][0] == [x, y]
    w.redo_button.click()
    target = tmp_path / "ring.jewel"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(target), ""))
    w.save()
    assert not errors and target.is_file()
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.No)
    w.apply_dpi()
    assert w.result is not None
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.Yes)
    w.apply_dpi()
    assert w.result is None
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(target), ""))
    w.open_file()
    assert not errors
    assert w.view.loops[0]["points"][0] == [x+.001, y]
    for suffix in ("svg", "dxf", "3dm"):
        target = tmp_path / ("out." + suffix)
        w.write()
        assert not errors
        assert target.is_file()
        report = json.loads((tmp_path / (target.name+".report.json")).read_text())
        assert report["round_trip_passed"] and report["manual_edits"] == 1
        assert report["max_fit_error_mm"] is None
    w.close()


def test_frame_contact_on_new_image(tmp_path, monkeypatch):
    """Opening a raster enables recovery even after a project with recovery off."""
    import numpy as np
    from PIL import Image

    image = np.full((160, 120), 255, np.uint8)
    image[:125, 57:63] = 0
    path = tmp_path / "chain.png"
    Image.fromarray(image).save(path)
    app = QApplication.instance() or QApplication([])
    window = Studio()
    errors = []
    monkeypatch.setattr(window, "warn", errors.append)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))

    def finish():
        assert window.job.wait(15000)
        app.processEvents()
        assert not window.busy

    finish()
    window.automatic.setChecked(False)
    window.open_file()
    assert window.automatic.isChecked()
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.Yes)
    window.apply_dpi()
    window.run_button.click()
    finish()
    assert not errors and len(window.view.loops) == 1
    assert window.result["preprocess"]["applied_pad"] >= 16
    original = window.result
    window.automatic.setChecked(False)
    window.run_button.click()
    finish()
    assert "Automatic preprocessing" in errors[0]
    assert window.result is original
    window.dirty = False
    window.close()

