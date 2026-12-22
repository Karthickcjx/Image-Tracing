"""Capture original Qt widgets in the retained advanced workspace."""
import os,time
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from pathlib import Path
from app import Studio,STYLE
from PySide6.QtWidgets import (QApplication,QAbstractButton,QAbstractSpinBox,QComboBox,
    QScrollArea,QInputDialog,QMessageBox,QFileDialog,QTabWidget,QLineEdit,QWidget)
from PySide6.QtCore import Qt
from engine.designer import trace_parts
from part_editor import PartsDialog

out=Path("build/ux/before")
out.mkdir(parents=True,exist_ok=True)
app=QApplication([])
from tools.ux_metrics import init_fonts,memory
init_fonts()
app.setStyle("Fusion")
app.setStyleSheet(STYLE)
def capture(w,name):
    w.show()
    app.processEvents()
    w.grab().save(str(out/(name+".png")))
    stage = {"main":"Open","Scale":"Scale","Trace parts":"Trace","parts":"Review","Export CAD":"Export"}.get(name)
    if stage:
        for theme in ("Light","Dark"):
            app.styleHints().setColorScheme(getattr(Qt.ColorScheme,theme))
            app.processEvents()
            w.grab().save(str(out/(theme+"-"+stage+".png")))
        app.styleHints().setColorScheme(Qt.ColorScheme.Unknown)
    buttons=[x for x in w.findChildren(QWidget) if isinstance(x,(QAbstractButton,QAbstractSpinBox,QComboBox)) and x.isVisible() and
             not x.visibleRegion().isEmpty() and x.width()>15]
    return [x.text() if isinstance(x,QAbstractButton) else x.currentText() if isinstance(x,QComboBox) else x.text() for x in buttons]

t=time.perf_counter()
w=Studio()
w.resize(1320,860)
w.show()
w.job.wait()
app.processEvents()
print('load',time.perf_counter()-t,memory())
w.view.fit()
names=capture(w,"main")
print(len(names),names)
scroll=w.findChild(QScrollArea)
for key in ("Scale","Measure","Rectify","Nodes"):
    w.mode(key)
    capture(w,key)
w.fit_mode.setCurrentIndex(1)
w.input_mode.setCurrentIndex(2)
app.processEvents()
for n in range(3):
    scroll.verticalScrollBar().setValue(scroll.verticalScrollBar().maximum()*n//2)
    capture(w,f"advanced{n}")
r=trace_parts(w.rgb,w.scale)
p=PartsDialog(w,w.rgb,r,w.scale)
p.select(r.parts[0].id)
capture(p,"parts")
for btn in p.findChildren(QAbstractButton):
    original = {"Smart pick":"SAM select","Suggestions":"Suggest groups","Learn from my corrections":"Retrain locally"}
    if btn.text() in original:
        btn.setText(original[btn.text()])
p.findChild(QTabWidget).setCurrentIndex(1)
capture(p,"ai")
p.verify_parts()
capture(p,"verify")
for name,prompt in [("Trace parts","Maximum gap in local stroke widths (0 disables)"),("Set scale","Reference length (mm)"),
 ("Reference dimension","Note (optional)"),("Rectify","Width (mm)"),("Rectified grid","Grid spacing (mm/px)"),
 ("Verify scale","Measured overall width (mm)"),("Rename","Name"),("Relabel","Type"),
 ("Group suggestions","Review a group"),("Model versions","Select version or roll back")]:
    dialog=QInputDialog(w)
    dialog.setWindowTitle(name)
    dialog.setLabelText(prompt)
    if "mm" in prompt:
        dialog.setInputMode(QInputDialog.DoubleInput)
    capture(dialog,name)
    dialog.hide()
for title,msg in [("Check the scale","Pick a second known distance to cross-check?"),
 ("Unsaved changes","Discard the current unsaved work?"),("Replace existing export","Replace the drawing and its report?"),
 ("Re-trace","Replace your node edits?"),("Confirm scanner DPI","Use 600 DPI as a known scan resolution?"),
 ("Confirm unscaled export","Save with the _UNSCALED warning?"),("Close Parts","Only exported edits are saved."),
 ("Confirm hidden geometry","Use it as a hidden edge behind the foreground?")]:
    dialog=QMessageBox(QMessageBox.Question,title,msg,QMessageBox.Yes|QMessageBox.No,w)
    capture(dialog,title)
    dialog.hide()
for title in ("Open image or project","Save trace","Export CAD","Verified local forest","Camera profile"):
    dialog=QFileDialog(w,title,str(Path.cwd()))
    dialog.setOption(QFileDialog.DontUseNativeDialog)
    if title in ("Save trace","Export CAD"):
        dialog.setAcceptMode(QFileDialog.AcceptSave)
    capture(dialog,title)
    dialog.hide()
