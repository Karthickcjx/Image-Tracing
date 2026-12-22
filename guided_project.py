"""Local guided project archives. No executable project content."""
import json
import multiprocessing
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile, ZIP_DEFLATED

import cv2
import numpy as np
from PySide6.QtCore import QThread

from engine import capture
from engine.parts import Part, PartSet


class Task(QThread):
    def __init__(self,fn,parent):
        super().__init__(parent)
        self.fn = fn
        self.error = None

    def run(self):
        try:
            self.value = self.fn()
        except Exception as exc:
            self.error = exc


def _trace_child(channel):
    from engine.designer import trace_parts
    with channel:
        channel.send("ready")
        rgb,pitch,position,area,gap,angle,method,smoothness,snap,adjust = channel.recv()
        try:
            if method in ("Shared centreline","Components + overlaps"):
                from engine.strokes import trace_shared
                if method=="Components + overlaps":
                    from engine.components import trace_components as trace_shared
                result = trace_shared(rgb,pitch,smoothness,adjust,factor=gap,angle=angle,min_area=area)
            elif method=="Inner border":
                from engine.smooth import trace_border
                result = trace_border(rgb,pitch,position,gap,angle,min_area=area,smoothness=smoothness,snap=snap)
            else:
                result = trace_parts(rgb,pitch,position,gap,angle,min_area=area)
        except Exception as exc:
            channel.send((False,str(exc)))
        else:
            channel.send((True,result))


def trace(rgb,pitch,position,area,gap,angle,method="Designer graph",smoothness="Balanced",snap=False,adjust=100):
    """Only the pure computation runs in the disposable child, never file writes."""
    task = QThread.currentThread()
    if task.isInterruptionRequested():
        return None
    ctx = multiprocessing.get_context("spawn")
    parent,child = ctx.Pipe()
    def receive():
        while not task.isInterruptionRequested():
            if parent.poll(.05):
                return parent.recv()
        return None

    with parent,child:
        process = ctx.Process(target=_trace_child,args=(child,),daemon=True)
        process.start()
        child.close()
        try:
            # Wait for imports before sending the potentially large drawing.
            if receive() is None:
                return None
            parent.send((rgb,pitch,position,area,gap,angle,method,smoothness,snap,adjust))
            response = receive()
            if response is None:
                return None
            ok,result = response
            process.join(1)
            if not ok:
                raise ValueError(result)
            return result
        finally:
            if process.is_alive():
                process.terminate()
            process.join()
            process.close()


def save(path,rgb,state,result):
    path.parent.mkdir(parents=True,exist_ok=True)
    with NamedTemporaryFile(dir=path.parent,delete=False) as temp:
        stage = Path(temp.name)
    try:
        with ZipFile(stage,"w") as archive:
            ok,png = cv2.imencode(".png",cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR))
            if not ok:
                raise ValueError("Could not store the drawing.")
            archive.writestr("drawing.png",png.tobytes())
            archive.writestr("project.json",json.dumps(dict(state,result=result.data() if result else None),
                              allow_nan=False),compress_type=ZIP_DEFLATED)
        stage.replace(path)
    finally:
        stage.unlink(missing_ok=True)


def read(path):
    if path.suffix.lower()==".filigree":
        with ZipFile(path) as archive:
            rgb = cv2.cvtColor(cv2.imdecode(np.frombuffer(archive.read("drawing.png"),np.uint8),
                                          cv2.IMREAD_COLOR),cv2.COLOR_BGR2RGB)
            state = json.loads(archive.read("project.json"))
            raw = state.pop("result")
            if raw:
                raw["parts"] = [Part(**p) for p in raw["parts"]]
                for key in ("groups","completions","ai_preview","accepted_ai"):
                    if key in raw["report"]:
                        raw["report"][key] = {int(k):v for k,v in raw["report"][key].items()}
                state["result"] = PartSet(**raw)
    else:
        rgb,dpi = capture.load_image(path)
        state = dict(pitch=25.4/(dpi or 600))
    return inspect(rgb,state)


def inspect(rgb,state):
    warnings = capture.quality(rgb)
    gray = cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    _,mask = cv2.threshold(gray,0,255,cv2.THRESH_OTSU)
    if np.median(np.concatenate([mask[0],mask[-1],mask[:,0],mask[:,-1]])):
        mask = cv2.bitwise_not(mask)
    return rgb,state,cv2.boundingRect(mask)[3],warnings
