import json
import os
import socket
import xml.etree.ElementTree as ET

import cv2
import numpy as np
import pytest

from engine.designer import trace_parts
from engine.face_data import Corrections,digest,features
from engine.local_ai import load_preview,probabilities,suggest
from engine.part_edit import History
from engine.part_export import export_parts
from tools.ai_data import build,corrections,hand
from tools.ai_eval import fit,split
from tools.groundtruth_controls import fixture


def example():
    im = np.full((160,160,3),255,np.uint8)
    for r in (50,25):
        cv2.circle(im,(80,80),r,(0,0,0),3)
    return im,trace_parts(im,.03)


def test_logged_labels_undo_and_build(tmp_path):
    im,r = example()
    log = Corrections(tmp_path,im)
    h = History(r,log)
    h.edit("relabel",[1],"pearl")
    first = log.path.read_bytes()
    h.edit("space",[1])
    h.restore()
    rows = list(corrections(log.path))
    assert rows[0]["labels"]["type"]=="pearl"
    assert rows[0]["image_sha256"]==log.key
    h.restore(True)
    assert not list(corrections(log.path))[0]["labels"]["is_part"]
    assert log.path.read_bytes().startswith(first)
    assert build(rows,tmp_path)["sha256"]==build(reversed(rows),tmp_path)["sha256"]


def test_failed_edit_logging_preserves_current_state():
    _,result = example()
    def reject(*args):
        raise OSError("disk full")
    h = History(result,reject)
    with pytest.raises(OSError):
        h.edit("delete",[1])
    assert len(h.result.parts)==2 and not h.undo_stack


def test_split_leak():
    rows = [dict(drawing_id=str(i),image_sha256=str(i)) for i in range(10)]
    train,val,test = split(rows)
    assert sorted(len(s) for s in (train,val,test))==[2,2,6]
    rows[0]["image_sha256"] = "1"
    with pytest.raises(ValueError,match="leakage"):
        split(rows)


def test_import_requires_registered_same_drawing(tmp_path):
    model,png = fixture(tmp_path,0)
    pair = dict(model=model,png=png,annotator="test",timestamp=None,layers=["bead"])
    rows = list(hand(pair))
    assert rows and all(r["labels"]["type"]=="bead" for r in rows)
    with pytest.raises(ValueError,match="Registration"):
        list(hand(dict(pair,cross_version=True)))


def test_verified_preview_export_invariant(tmp_path,monkeypatch):
    def deny(*args,**kwargs):
        pytest.fail("Network attempt")
    monkeypatch.setattr(socket.socket,"connect",deny)
    monkeypatch.setattr(socket,"getaddrinfo",deny)
    im,r = example()
    values = features(r)
    rows = [dict(descriptors=values[i],labels=dict(type=name,is_part=True))
            for _ in range(10) for i,name in [(1,"pearl"),(2,"bead")]]
    forest,names,temp,median = fit(rows,rows)
    xml = tmp_path/"forest.xml"
    forest.save(str(xml))
    registry = tmp_path/"registry.yaml"
    spec = dict(version="test",inputs=names,temperature=temp,median=median,
                bytes=xml.stat().st_size,sha256=digest(xml.read_bytes()))
    registry.write_text(json.dumps({"models":{"face-preview":spec}}))
    model = load_preview(xml,registry)
    x = [[values[1][k] for k in names]]
    assert probabilities(forest,x,.6).max()>=probabilities(forest,x,2.).max()
    def export(name):
        target = export_parts(tmp_path/name,r,4.8,source=dict(method="Synthetic",mm_per_px=.03))
        return {json.loads(e.get("data-part"))["id"]:e.get("points").encode()
                for e in ET.parse(target).iter() if e.tag.endswith("polygon")}
    before = export("before.svg")
    r.report["ai_preview"] = suggest(r,model)
    assert len(r.report["ai_preview"][1]["top2"])==2
    assert export("after.svg")==before
    xml.write_bytes(b"changed")
    with pytest.raises(ValueError,match="hash mismatch"):
        load_preview(xml,registry)
    xml.unlink()
    with pytest.raises(FileNotFoundError):
        load_preview(xml,registry)


def test_editor_records_offline(tmp_path,monkeypatch):
    # Exercise the missing-preview path independently of the designer’s active model.
    from pathlib import Path
    monkeypatch.setattr(Path,"home",lambda:tmp_path)
    os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
    from PySide6.QtWidgets import QApplication,QFileDialog,QWidget
    from part_editor import PartsDialog
    app = QApplication.instance() or QApplication([])
    parent = QWidget()
    parent.parts_folder = tmp_path
    im,r = example()
    widget = PartsDialog(parent,im,r,.03)
    monkeypatch.setattr(QFileDialog,"getOpenFileName",lambda *args:(str(tmp_path/"absent.xml"),""))
    widget.toggle_preview()
    assert "Rules active" in widget.status.text() and widget.preview_model is None
    widget.select(1)
    widget.action("space")
    app.processEvents()
    assert list(corrections(widget.history.record.path))[0]["labels"]["is_part"] is False
    widget.hide()
