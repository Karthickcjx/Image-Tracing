"""Exercise the editor with outbound Python connections denied."""
import ctypes
import json
import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
import time


def memory():
    if os.name!="nt":
        return None
    values = (ctypes.c_size_t*12)()
    if not ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(-1),values,ctypes.sizeof(values)):
        raise OSError("Could not read working set")
    return round(values[2]/1024/1024,2)


def run(folder):
    attempts = []
    def deny(*args,**kwargs):
        attempts.append(1)
        raise RuntimeError("Network disabled")
    socket.socket.connect = socket.socket.connect_ex = socket.getaddrinfo = deny
    start = time.perf_counter()
    os.environ["QT_QPA_PLATFORM"]="offscreen"
    from app import QApplication,Studio
    from engine.designer import trace_parts
    from engine.part_export import export_parts,records
    from engine.retrain import train
    from part_editor import PartsDialog
    import cv2
    import numpy as np
    app = QApplication([])
    Path.home = classmethod(lambda cls:folder)
    window = Studio()
    window.job.wait()
    app.processEvents()
    stats = dict(startup_s=time.perf_counter()-start,rules_mib=memory())
    im = np.full((150,150,3),255,np.uint8)
    for radius in (55,22):
        cv2.circle(im,(75,75),radius,(0,0,0),3)
    data = trace_parts(im,.03)
    window.parts_folder = folder
    dlg = PartsDialog(window,im,data,.03)
    def coordinates():
        return {r[3]["id"]:r[2].tobytes() for r in records(dlg.history.result,4.5) if r[1]}
    original = coordinates()
    t = time.perf_counter()
    dlg.assist.activate("forest")
    assert dlg.preview_model is not None
    stats.update(forest_s=time.perf_counter()-t,forest_mib=memory())
    dlg.assist.sam.click()
    dlg.assist.click((75,75),None,False,False)
    stats.update(sam_mib=memory(),ready_with_ai_s=time.perf_counter()-start)
    assert dlg.ids()
    dlg.apply("relabel",dlg.ids(),"pearl")
    dlg.apply("group",[1,2],"group_1_2")
    met = train(folder,dlg.assist.root)
    Path("docs/assist_retrain.json").write_text(json.dumps(met,indent=2))
    dlg.assist.activate(met["version"])
    for state in ("on","off"):
        if state=="off":
            dlg.assist.activate("base")
        assert coordinates()==original
        for ext in ("svg","dxf","3dm"):
            export_parts(folder/f"{state}.{ext}",dlg.history.result,4.5,
                         source=dict(method="Synthetic",mm_per_px=.03))
    stats["connection_attempts"] = len(attempts)
    assert not attempts
    print(stats)
    Path("docs/assist_offline.json").write_text(json.dumps(stats,indent=2))


if __name__=="__main__":
    with TemporaryDirectory() as root:
        run(Path(root))
