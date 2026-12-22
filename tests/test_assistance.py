import json
import os
import socket
from pathlib import Path
from xml.etree import ElementTree as ET

import cv2
import numpy as np
import pytest

from engine.assistance import Prompts,clusters,snap
from engine.designer import trace_parts
from engine.face_data import Corrections
from engine.part_edit import History
from engine.part_export import export_parts
from engine.retrain import train,version_model
from engine.local_ai import suggest


def sample():
    im = np.full((150,150,3),255,np.uint8)
    for radius in (55,22):
        cv2.circle(im,(75,75),radius,(0,0,0),3)
    return im,trace_parts(im,.03)


def test_mask_threshold():
    mask = np.zeros((30,30),bool)
    faces = {1:(0,0,np.ones((10,10),np.uint8)),2:(15,15,np.ones((10,10),np.uint8))}
    mask[:5,:10]=True
    assert snap(mask,faces)==[]
    mask[5,:5]=True
    assert snap(mask,faces)==[1]
    mask[15:,15:]=True
    assert snap(mask,faces)==[2,1]


def test_group_no_geometry_edits(tmp_path):
    im,data = sample()
    result = clusters(data,[10]+[0]*19,"test")
    assert result[0]["ids"]==[1,2]
    hist = History(data,Corrections(tmp_path,im))
    hist.edit("group",[1,2],"group_1_2")
    assert hist.result.parts==data.parts
    assert hist.result.report["groups"]=={1:"group_1_2",2:"group_1_2"}
    hist.restore()
    assert "groups" not in hist.result.report
    hist.restore(True)
    hist.edit("ungroup",[1,2])
    assert not hist.result.report["groups"]


def test_retraining_and_offline_rollback(tmp_path,monkeypatch):
    def deny(*args,**kwargs):
        pytest.fail("unexpected socket")
    monkeypatch.setattr(socket.socket,"connect",deny)
    monkeypatch.setattr(socket,"getaddrinfo",deny)
    im,data = sample()
    hist = History(data,Corrections(tmp_path,im))
    hist.edit("group",[1,2],"group_1_2")
    hist.edit("relabel",[1],"pearl")
    root = tmp_path/"models"
    report = train(tmp_path,root)
    assert not report["adopt"] and not (root/"active.txt").exists()
    assert report["project_rows"]==1 and report["pair_labels"]==1
    assert train(tmp_path,root)["version"]==report["version"]
    version = root/report["version"]
    model = version_model(version)
    paths = []
    for state in ("off","on"):
        if state=="on":
            data.report["ai_preview"] = suggest(data,model)
        paths.append(export_parts(tmp_path/(state+".svg"),data,4.5,source=dict(method="Synthetic",mm_per_px=.03)))
    def geometry(path):
        return {json.loads(e.get("data-part"))["id"]:e.get("points").encode()
                for e in ET.parse(path).iter() if e.tag.endswith("polygon")}
    assert geometry(paths[0])==geometry(paths[1])
    os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
    from PySide6.QtWidgets import QApplication
    from part_editor import PartsDialog
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(Path,"home",lambda:tmp_path)
    dlg = PartsDialog(None,im,data,.03)
    dlg.assist.root = root
    dlg.assist.activate(report["version"])
    assert dlg.preview_model is not None
    dlg.assist.activate("base")
    assert dlg.preview_model is None
    app.processEvents()
    dlg.hide()


@pytest.mark.skipif(not Path("build/ai/sam/mobile-sam-encoder.onnx").exists(),reason="optional MobileSAM files absent")
def test_sam_cache_click_box_undo(tmp_path,monkeypatch):
    im,data = sample()
    directory=Path("build/ai/sam")
    sam = Prompts(im,data,tmp_path,directory)
    first = sam.apply((75,75))
    assert first
    sam.apply((140,140),negative=True)
    sam.undo()
    assert sam.selected==set(first)
    assert sam.apply((50,50),(100,100))
    from engine import assistance
    original = assistance.session
    def cached(folder,side):
        assert side=="decoder"
        return original(folder,side)
    monkeypatch.setattr(assistance,"session",cached)
    again = Prompts(im,data,tmp_path,directory)
    assert np.array_equal(again.embedding,sam.embedding)
