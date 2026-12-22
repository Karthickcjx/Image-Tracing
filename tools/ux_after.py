"""Offline screenshot and interaction measurement for the two workspaces."""
import os
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from PySide6.QtCore import Qt,QSettings,QPointF
from PySide6.QtWidgets import QApplication,QComboBox,QAbstractButton,QWidget,QAbstractSpinBox,QListWidget,QLineEdit
from PySide6.QtTest import QTest
from guided_window import Workflow,STEPS

def wait(w):
    start = time.monotonic()
    QApplication.processEvents()
    while w.busy:
        QApplication.processEvents()
        time.sleep(.01)
        if time.monotonic()-start>100:
            raise TimeoutError

def capture(w,folder):
    for theme in ("Light","Dark"):
        w.settings.setValue("theme",theme)
        w.theme()
        QApplication.processEvents()
        name = theme+"-"+STEPS[w.step]
        image = w.grab()
        image.save(str(folder/(name+".png")))
        image.scaledToWidth(850,Qt.SmoothTransformation).save(str(folder/(name+"-small.png")))
        controls = [x for x in w.findChildren(QWidget) if isinstance(x,(QComboBox,QAbstractButton,QAbstractSpinBox,QListWidget,QLineEdit))
            and not w.stage.isAncestorOf(x) and not isinstance(x.parent(),QAbstractSpinBox)
            and x.isVisible() and not x.visibleRegion().isEmpty()]
        print(name,len(controls),[x.accessibleName() for x in controls],flush=True)

if __name__=="__main__":
    app = QApplication([])
    from tools.ux_metrics import init_fonts,memory
    init_fonts()
    app.setStyle("Fusion")
    folder = Path("build/ux/after")
    folder.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory() as tmp:
        p = Path(tmp)
        t = time.perf_counter()
        w = Workflow(QSettings(str(p/"config.ini"),QSettings.IniFormat),p)
        w.error = lambda exc:print("ERROR",repr(exc),flush=True)
        w.resize(1320,860)
        w.show()
        wait(w)
        print("ready",time.perf_counter()-t,memory())
        capture(w,folder)
        w.next.click()
        app.processEvents()
        for y in (85,1081):
            QTest.mouseClick(w.canvas.viewport(),Qt.LeftButton,pos=w.canvas.mapFromScene(QPointF(700,y)))
        w.length.setValue(86)
        capture(w,folder)
        w.next.click()
        capture(w,folder)
        w.next.click()
        wait(w)
        capture(w,folder)
        assert w.step==3
        w.next.click()
        w.path.setText("Pendant-trace.dxf")
        capture(w,folder)
        w.path.setText(str(p/"pendant.dxf"))
        w.next.click()
        wait(w)
        print(w.toast.text())
        assert (p/"pendant.dxf").exists()
        w.dirty=False
        w.close()
