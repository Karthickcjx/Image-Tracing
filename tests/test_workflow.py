import os
import socket
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest
from PySide6.QtCore import Qt,QSettings,QPointF
from PySide6.QtWidgets import QApplication,QMessageBox
from guided_window import Workflow,STEPS


def finish(w):
    QApplication.processEvents()
    if w.worker:
        assert w.worker.wait(60000)
        QApplication.processEvents()
    assert not w.busy
    assert not w.errors


@pytest.fixture
def window(qtbot,tmp_path,monkeypatch):
    def offline(*args):
        raise AssertionError("Unexpected network access")
    monkeypatch.setattr(socket.socket,"connect",offline)
    monkeypatch.setattr(socket,"getaddrinfo",offline)
    w = Workflow(QSettings(str(tmp_path/"ux.ini"),QSettings.IniFormat),tmp_path)
    w.confirm = lambda:True
    monkeypatch.setattr(QMessageBox,"question",lambda *args:QMessageBox.No)
    w.errors = []
    w.error = w.errors.append
    qtbot.addWidget(w)
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.show()
    finish(w)
    rgb = np.full((150,150,3),255,np.uint8)
    cv2.circle(rgb,(75,75),55,(0,0,0),3)
    cv2.circle(rgb,(75,75),22,(0,0,0),3)
    path = tmp_path/"ring.png"
    cv2.imwrite(str(path),rgb)
    w.load(path)
    finish(w)
    yield w
    w.dirty = False


def test_seven_click_export(qtbot,window,tmp_path):
    w = window
    def click(b):
        qtbot.mouseClick(b,Qt.LeftButton)
        finish(w)
    click(w.next)
    for y in (20,130):
        qtbot.mouseClick(w.canvas.viewport(),Qt.LeftButton,pos=w.canvas.mapFromScene(QPointF(75,y)))
    w.length.selectAll()
    qtbot.keyClicks(w.length,"86")
    assert w.length.value()==86
    click(w.next)
    assert w.step==2
    click(w.next)
    assert w.step==3 and w.queue.count()==2
    click(w.next)
    assert w.step==4
    click(w.next)
    assert (tmp_path/"ring-trace.dxf.report.json").is_file()


def test_keyboard_and_recovery(qtbot,window,tmp_path):
    w = window
    def press(target,key,mod=Qt.NoModifier):
        qtbot.keyClick(target,key,mod)
        finish(w)
    press(w.next,Qt.Key_Space)
    press(w.canvas,Qt.Key_Return)
    for _ in range(5):
        press(w.canvas,Qt.Key_Down,Qt.ShiftModifier)
    press(w.canvas,Qt.Key_Return)
    qtbot.keyClicks(w.length,"2")
    press(w.next,Qt.Key_Space)
    press(w.next,Qt.Key_Space)
    assert w.step==3
    press(w.queue,Qt.Key_S)
    press(w.queue,Qt.Key_Return)
    assert len(w.done)==1
    w.undo()
    assert not w.done
    w.undo(True)
    assert len(w.done)==1
    w.autosave()
    assert w.autowork.wait(5000)
    QApplication.processEvents()
    assert w.recovery.exists()
    w.dirty = False
    w.load(w.recovery)
    finish(w)
    assert len(w.done)==1 and w.queue.count()==2
    w.path.setText(str(tmp_path/"keyboard.dxf"))
    press(w.next,Qt.Key_Space)
    press(w.next,Qt.Key_Space)
    assert (tmp_path/"keyboard.dxf").exists()


def test_unscaled_and_edits(window,tmp_path,monkeypatch):
    w = window
    w.next.click()
    w.skip.click()
    w.next.click()
    finish(w)
    old = w.lookup[w.ids[0]].name
    w.edit("rename","Rose")
    finish(w)
    assert w.lookup[w.ids[0]].name=="Rose"
    w.undo()
    assert old in [p.name for p in w.history.result.parts]
    w.undo(True)
    assert "Rose" in [p.name for p in w.history.result.parts]
    w.next.click()
    w.formats["SVG"].click()
    monkeypatch.setattr(QMessageBox,"question",lambda *args:QMessageBox.Yes)
    w.next.click()
    finish(w)
    assert (tmp_path/"ring-trace_UNSCALED.svg").exists()


def test_cancel_and_theme(window):
    w = window
    w.settings.setValue("theme","Light")
    w.theme()
    light = w.styleSheet()
    w.settings.setValue("theme","Dark")
    w.theme()
    assert light!=w.styleSheet()
    w.next.click()
    w.skip.click()
    w.next.click()
    w.cancel.click()
    finish(w)
    assert w.step==2 and w.history is None


def test_cancel_running_retrace(window,qtbot,monkeypatch):
    import multiprocessing
    w = window
    w.next.click()
    w.skip.click()
    w.next.click()
    finish(w)
    original = w.history.result
    w.back.click()
    monkeypatch.setattr(QMessageBox,"question",lambda *args:QMessageBox.Yes)
    existing = set(multiprocessing.active_children())
    w.next.click()
    qtbot.waitUntil(lambda:bool(set(multiprocessing.active_children())-existing),timeout=5000)
    w.cancel.click()
    assert w.worker.wait(3000)
    finish(w)
    assert not set(multiprocessing.active_children())-existing
    assert w.step==2 and w.history.result is original and w.next.isEnabled()


def test_dpi():
    subprocess.run([sys.executable,"-c","""
from guided_window import *
from tools.ux_metrics import init_fonts
from tempfile import TemporaryDirectory
a=QApplication([])
init_fonts()
with TemporaryDirectory() as folder:
    w=Workflow(QSettings(folder+'/test.ini',QSettings.IniFormat),Path(folder))
    w.show()
    a.processEvents()
    if w.worker:
        w.worker.wait()
    a.processEvents()
    assert w.grab().devicePixelRatio()>=1.49 and w.next.height()>=32
    assert w.next.font().pointSize()>=12
"""],env=dict(os.environ,QT_QPA_PLATFORM="offscreen",QT_SCALE_FACTOR="1.5"),check=True,timeout=40)


@pytest.mark.skipif(sys.platform!="win32",reason="Windows Segoe UI reference images")
def test_step_screenshots():
    subprocess.run([sys.executable,"-m","tools.ux_after"],check=True,timeout=150,
                   env=dict(os.environ,QT_QPA_PLATFORM="offscreen",QT_SCALE_FACTOR="1"))
    for theme in ("Light","Dark"):
        for step in STEPS:
            name = f"{theme}-{step}-small.png"
            expected = cv2.imread(str(Path("tests/ux")/name))
            actual = cv2.imread(str(Path("build/ux/after")/name))
            assert actual.shape==expected.shape
            diff = cv2.absdiff(actual,expected)
            assert diff.mean()<3 and diff[:,590:].mean()<5,name

def test_shared_controls_and_trace(window):
    w = window
    w.next.click()
    w.skip.click()
    finish(w)
    w.method.setCurrentText("Shared centreline")
    assert w.adjust.isEnabled() and not w.position.isEnabled()
    assert w.smoothness.currentText()=="Balanced"
    w.adjust.setValue(110)
    options = w.options()
    w.options(options[:7])
    assert w.adjust.value()==100
    w.options(options)
    assert w.adjust.value()==110
    w.next.click()
    finish(w)
    assert w.history.result.report["slider"]==110

def test_components_mode(window):
    w = window
    w.next.click()
    w.skip.click()
    finish(w)
    w.method.setCurrentText("Components + overlaps")
    assert w.adjust.isEnabled() and not w.position.isEnabled()
    w.next.click()
    finish(w)
    assert w.history.result.report["mode"]=="Complete components"
    assert "inferred outlines" in w.status.text()

def wheel(canvas,pos,mod=Qt.NoModifier,pixels=False):
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QWheelEvent
    delta = QPoint(0,120)
    event = QWheelEvent(QPointF(pos),QPointF(canvas.viewport().mapToGlobal(pos)),
                        delta if pixels else QPoint(),QPoint() if pixels else delta,
                        Qt.NoButton,mod,Qt.ScrollUpdate,False)
    QApplication.sendEvent(canvas.viewport(),event)
    QApplication.processEvents()
    assert event.isAccepted()


def test_zoom_anchor_fit_and_resize(qtbot,window):
    w = window
    v = w.canvas
    v.image(np.full((2854,1344,3),255,np.uint8))
    v.draw()
    v.setFocus()
    finish(w)
    fitted = v.transform().m11()
    pos = v.mapFromScene(QPointF(630,1900))
    for mod,pixels in ((Qt.NoModifier,False),(Qt.ControlModifier,False),(Qt.NoModifier,True)):
        scale = v.transform().m11()
        before = v.mapToScene(pos)
        wheel(v,pos,mod,pixels)
        assert v.transform().m11()==pytest.approx(scale*1.25)
        assert (v.mapFromScene(before)-pos).manhattanLength()<=2
    qtbot.keyClick(v,Qt.Key_Equal)
    qtbot.keyClick(v,Qt.Key_Plus)
    qtbot.keyClick(v,Qt.Key_Minus)
    assert v.transform().m11()==pytest.approx(fitted*1.25**4)
    w.zoom_level.click()
    assert w.zoom_level.text()=="100%"
    w.resize(965,675)
    finish(w)
    assert v.transform().m11()==pytest.approx(1)
    qtbot.keyClick(v,Qt.Key_0)
    assert v.fitting and v.mapToScene(v.viewport().rect()).boundingRect().contains(QPointF(0,0))
    w.zoom_in.click()
    assert not v.fitting
    w.fit.click()
    assert v.fitting and not w.dirty


def test_zoom_selection_pan_edit_and_undo(qtbot,window):
    from PySide6.QtCore import QPoint
    w = window
    w.next.click()
    w.skip.click()
    w.next.click()
    finish(w)
    v = w.canvas
    qtbot.keyClick(w.queue,Qt.Key_Plus)
    assert not v.fitting
    inner = min(w.lookup,key=lambda k:w.lookup[k].area_mm2)
    w.select_ids([inner])
    w.zoom_part.click()
    finish(w)
    center = v.viewport().rect().center()
    assert (v.mapFromScene(QPointF(75,75))-center).manhattanLength()<20
    scale = v.transform().m11()
    qtbot.mouseClick(v.viewport(),Qt.LeftButton,pos=center)
    assert w.ids==[inner]
    w.set_tool("Redraw")
    qtbot.mouseClick(v.viewport(),Qt.LeftButton,pos=center)
    marks = list(v.marks)
    for mode in ("middle","space","button"):
        if mode=="space":
            qtbot.keyPress(v,Qt.Key_Space)
        if mode=="button":
            w.pan.click()
        button = Qt.MiddleButton if mode=="middle" else Qt.LeftButton
        old = v.mapToScene(center)
        delta = QPoint(26,20)
        qtbot.mousePress(v.viewport(),button,pos=center)
        qtbot.mouseMove(v.viewport(),center+delta)
        qtbot.mouseRelease(v.viewport(),button,pos=center+delta)
        if mode=="space":
            qtbot.keyRelease(v,Qt.Key_Space)
        assert v.mapFromScene(old)==center+delta
        assert v.marks==marks and w.ids==[inner]
    w.set_tool("Measure")
    assert not w.pan.isChecked()
    qtbot.mouseClick(v.viewport(),Qt.LeftButton,pos=center)
    first = QPointF(*v.marks[0])
    w.zoom_in.click()
    end = v.mapFromScene(first+QPointF(10,0))
    qtbot.mouseClick(v.viewport(),Qt.LeftButton,pos=end)
    assert w.toast.text()=="10.0 pixels"
    w.toggle_layer("Image",False)
    w.toggle_layer("Image",True)
    assert v.transform().m11()==pytest.approx(scale*1.25)
    w.edit("rename","Zoomed part")
    finish(w)
    assert w.lookup[inner].name=="Zoomed part"
    w.undo()
    finish(w)
    assert w.lookup[inner].name!="Zoomed part"
    assert v.transform().m11()==pytest.approx(scale*1.25)

def test_split_across_zoom_and_recenter(qtbot,window):
    w = window
    w.next.click()
    w.skip.click()
    w.next.click()
    finish(w)
    v = w.canvas
    inner = min(w.lookup,key=lambda k:w.lookup[k].area_mm2)
    w.select_ids([inner])
    qtbot.keyClick(w.queue,Qt.Key_Z)
    finish(w)
    assert not v.overview.isEmpty()
    w.set_tool("Split")
    qtbot.mouseClick(v.viewport(),Qt.LeftButton,pos=v.overview.center().toPoint())
    assert not v.marks
    for x in (47,103):
        w.zoom_out.click()
        point = v.mapFromScene(QPointF(x,75))
        assert v.viewport().rect().contains(point)
        qtbot.mouseClick(v.viewport(),Qt.LeftButton,pos=point)
        finish(w)
    assert len(w.lookup)==3
    for p in w.lookup.values():
        if "manual boundary" in p.flags:
            coords = np.array(p.displayed["points"])/w.pitch
            assert np.sum(abs(coords[:,1]-75)<.15)>=2
    w.undo()
    finish(w)
    assert len(w.lookup)==2
