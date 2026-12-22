"""Default Filigree window. The independent technical workspace remains available."""
import math
from pathlib import Path
from zipfile import ZipFile

from PySide6.QtCore import Qt,QSettings,QTimer,QStandardPaths
from PySide6.QtWidgets import (QMainWindow,QApplication,QFileDialog,QMessageBox,QMenu,QDialog,
                               QDialogButtonBox,QFormLayout,QCheckBox)

from engine import scale
from engine.part_edit import History
from engine.face_data import Corrections
from engine.part_export import export_parts
from engine.sample import pendant
from guided_ui import Layout,PRESETS,STEPS,combo
from guided_review import Review,WEIGHTS
import guided_project as project


class Workflow(Review,Layout,QMainWindow):
    def __init__(self,settings=None,storage=None):
        super().__init__()
        self.settings = settings or QSettings("Filigree","Studio")
        self.storage = storage or Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation))/"Filigree"
        self.recovery = self.storage/"recovery.filigree"
        self.ai = self.settings.value("ai",True,type=bool)
        self.has_weights = all((WEIGHTS/f"mobile-sam-{side}.onnx").is_file() for side in ("encoder","decoder"))
        self.missing_shown = False
        self.busy = self.dirty = False
        self.worker = self.autowork = self.history = self.rgb = None
        self.origin = self.parts_folder = self.scale_source = None
        self.step = 0
        self.points = []
        self.done = set()
        self.past,self.future = [],[]
        self.build()
        self.recents()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.autosave)
        self.timer.start(60000)
        self.go(0)
        QTimer.singleShot(0,self.startup)

    def startup(self):
        if self.recovery.exists():
            if QMessageBox.question(self,"Recover work","Open the last automatic save?")==QMessageBox.Yes:
                return self.load(self.recovery)
            self.recovery.unlink(missing_ok=True)
        self.sample()

    def notify(self,text,undo=False):
        self.toast.setText(text)
        self.undo_toast.setVisible(undo)

    def error(self,exc):
        box = QMessageBox(self)
        box.setWindowTitle("Filigree")
        box.setTextFormat(Qt.PlainText)
        box.setText("What happened\n"+(str(exc)[:240] if isinstance(exc,ValueError)
                      else "This operation could not be completed."))
        box.setInformativeText("What to do\nCheck the drawing, selected parts and folder permissions. Your current work stays open.")
        box.setStandardButtons(QMessageBox.Ok)
        copy = box.addButton("Copy diagnostics",QMessageBox.ActionRole)
        box.exec()
        if box.clickedButton()==copy:
            try:
                self.storage.mkdir(parents=True,exist_ok=True)
                path = self.storage/"diagnostics.zip"
                with ZipFile(path,"w") as z:
                    z.writestr("log.txt",f"{sys.version}\n{STEPS[self.step]}\n{type(exc).__name__} {exc}")
                QApplication.clipboard().setText(str(path))
                self.notify("Local diagnostics saved. Path copied.")
            except OSError:
                self.notify("Cannot write the diagnostics folder.")

    def run(self,message,fn,callback,cancellable=True):
        if self.busy:
            return
        self.busy = True
        self.cancelled = False
        self.notify(message+"…")
        for w in (self.pages,self.stage,self.menu_button,self.next,self.back):
            w.setEnabled(False)
        self.progress.show()
        self.cancel.setVisible(cancellable)
        self.callback = callback
        self.worker = project.Task(fn,self)
        self.worker.finished.connect(self.finished)
        self.worker.start()

    def stop(self):
        self.cancelled = True
        self.worker.requestInterruption()
        self.cancel.hide()
        self.notify("Cancelling…")

    def finished(self):
        job,self.worker = self.worker,None
        self.busy = False
        self.progress.hide()
        self.cancel.hide()
        for w in (self.pages,self.stage,self.menu_button,self.next,self.back):
            w.setEnabled(True)
        self.navigation()
        self.notify("")
        job.deleteLater()
        if self.cancelled:
            return self.notify("Cancelled. Previous work retained.")
        try:
            if job.error:
                raise job.error
            self.callback(job.value)
        except Exception as exc:
            self.error(exc)

    def recents(self,path=None):
        files = self.settings.value("recent",[],type=list)
        if path and path!=self.recovery:
            files = [str(path)]+[p for p in files if p!=str(path)][:7]
            self.settings.setValue("recent",files)
        self.recent.clear()
        self.recent.addItem("Recent files")
        for p in files:
            self.recent.addItem(Path(p).name,p)
        self.recent.setEnabled(bool(files))

    def confirm(self):
        return not self.dirty or QMessageBox.question(self,"Unsaved project",
            "Discard changes to the project? Exported drawings will stay on disk.",
            QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes

    def choose(self):
        if self.busy:
            return
        path,_ = QFileDialog.getOpenFileName(self,"Open drawing or guided project","",
                "Drawings (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp *.filigree);;All files (*)")
        if path:
            self.load(Path(path))

    def dragEnterEvent(self,event):
        if event.mimeData().hasUrls() and event.mimeData().urls()[0].isLocalFile():
            event.acceptProposedAction()

    def dropEvent(self,event):
        self.load(Path(event.mimeData().urls()[0].toLocalFile()))

    def load(self,path):
        if not self.busy and self.confirm():
            self.run("Opening drawing",lambda:project.read(path),lambda data:self.install(data,path))

    def sample(self):
        if self.busy or not self.confirm():
            return
        if self.rgb is not None and self.filename.text().startswith("Sample   /"):
            return self.go(1)
        def make():
            rgb,pitch = pendant()
            return project.inspect(rgb,dict(pitch=pitch))
        self.run("Preparing sample",make,lambda data:self.install(data,None),False)

    def install(self,data,path):
        self.rgb,state,self.height_px,warnings = data
        self.origin = path if path!=self.recovery else None
        self.parts_folder = self.origin.parent if self.origin else None
        self.pitch = state["pitch"]
        self.scale_source = state.get("source")
        self.points = state.get("points",[])
        self.done = set(state.get("done",[]))
        self.ai_only = False
        self.past.clear()
        self.future.clear()
        self.history = None
        if state.get("result"):
            self.new_history(state["result"])
        self.length.setValue(state.get("length",0))
        self.preset.setCurrentText(state.get("preset",self.settings.value("preset","Pendant")))
        self.apply_preset(self.preset.currentText())
        self.adjust.setValue(100)
        self.snap.setChecked(False)
        self.method.setCurrentIndex(0)
        self.smoothness.setCurrentIndex(0)
        self.position.setCurrentIndex(0)
        self.angle.setValue(30)
        if "options" in state:
            self.options(state["options"])
        self.path.clear()
        self.canvas.image(self.rgb)
        self.filename.setText(path.name if path else "Sample   /   Rosette pendant")
        self.filename.setToolTip(self.filename.text())
        self.recents(path)
        self.quality.setText(f"{self.rgb.shape[1]} × {len(self.rgb)} pixels\n"+
            ("\n".join(s for s in warnings if not s[0].isdigit()) or "Clear edges and contrast"))
        self.dirty = path==self.recovery
        if not self.dirty and not self.autowork:
            self.recovery.unlink(missing_ok=True)
        self.go(state.get("step",0))
        if self.ai and not self.has_weights and not self.missing_shown:
            self.notify("Smart pick is unavailable. You can still select parts by hand.")
            self.missing_shown = True

    def new_history(self,result):
        audit = result.report.get("edits",[])
        self.history = History(result,Corrections(self.parts_folder,self.rgb) if self.parts_folder else None)
        self.history.audit.extend(audit)

    def options(self,values=None):
        if values:
            self.adjust.setValue(values[7] if len(values)>7 else 100)
            self.snap.setChecked(bool(values[6]) if len(values)>6 else False)
            self.method.setCurrentText(values[4] if len(values)>4 else "Designer graph")
            self.smoothness.setCurrentText(values[5] if len(values)>5 else "Balanced")
            self.position.setCurrentText(values[0])
            for w,v in zip((self.area,self.gap,self.angle),values[1:]):
                w.setValue(v)
        return [self.position.currentText(),self.area.value(),self.gap.value(),self.angle.value(),self.method.currentText(),self.smoothness.currentText(),self.snap.isChecked(),self.adjust.value()]

    def state(self):
        return dict(step=self.step,pitch=self.pitch,source=self.scale_source,points=self.points.copy(),
                    length=self.length.value(),done=sorted(self.done),preset=self.preset.currentText(),
                    options=self.options())

    def snapshot(self,title):
        return title,self.state(),self.history,self.history.result if self.history else None

    def push(self,snapshot):
        self.past.append(snapshot)
        self.past = self.past[-40:]
        self.future.clear()
        self.dirty = True

    def checkpoint(self,title):
        self.push(self.snapshot(title))

    def undo(self,redo=False):
        src,dst = (self.future,self.past) if redo else (self.past,self.future)
        if not src or self.busy:
            return
        title,s,h,result = src[-1]
        current = self.snapshot(title)
        if h and h.result is not result:
            try:
                while h.result is not result and (h.redo_stack if redo else h.undo_stack):
                    h.restore(redo)
            except OSError as exc:
                return self.error(exc)
        src.pop()
        dst.append(current)
        self.history = h
        self.scale_source,self.pitch,self.points = s["source"],s["pitch"],s["points"]
        self.done = set(s["done"])
        self.length.setValue(s["length"])
        self.preset.setCurrentText(s["preset"])
        self.options(s["options"])
        self.dirty = True
        self.go(s["step"])
        self.notify(("Redid " if redo else "Undid ")+title.lower())

    def save_project(self):
        if self.autowork:
            return self.notify("Automatic save in progress. Try again in a moment.")
        if self.busy or self.rgb is None:
            return
        name,_ = QFileDialog.getSaveFileName(self,"Save project","drawing.filigree","Project (*.filigree)")
        if not name:
            return
        path = Path(name).with_suffix(".filigree")
        def saved(_):
            self.recents(path)
            self.dirty = False
            self.recovery.unlink(missing_ok=True)
            self.notify("Project saved.")
        state = self.state()
        self.run("Saving project",lambda:project.save(path,self.rgb,state,self.history.result if self.history else None),
                 saved,False)

    def autosave(self):
        if not self.dirty or self.busy or self.autowork or QApplication.activeModalWidget():
            return
        _,state,_,result = self.snapshot("Recovery")
        rgb = self.rgb
        self.autowork = project.Task(lambda:project.save(self.recovery,rgb,state,result),self)
        self.autowork.finished.connect(self.autosaved)
        self.autowork.start()

    def autosaved(self):
        if self.autowork.error:
            self.notify("Automatic save failed. Save a project in a writable folder.")
        self.autowork.deleteLater()
        self.autowork = None

    def closeEvent(self,event):
        if self.busy or self.autowork:
            self.notify("Please wait for the current operation to finish.")
            return event.ignore()
        if not self.confirm():
            return event.ignore()
        self.recovery.unlink(missing_ok=True)
        event.accept()

    def navigation(self):
        self.back.setEnabled(self.step>0)
        self.next.setEnabled(self.rgb is not None and (self.step<3 or bool(self.history.result.parts)))
        if self.step==1:
            self.size_hint()

    def go(self,i):
        self.step = i
        self.pages.setCurrentIndex(i)
        for j,l in enumerate(self.tabs):
            l.setObjectName("active" if j==i else "step")
            l.style().unpolish(l)
            l.style().polish(l)
        self.title.setText(["Open a drawing","Set the scale","Trace the drawing","Check the parts","Export drawing"][i])
        self.description.setText(["Drop a drawing here, open a file or try the sample.",
            "Pick two points on the drawing, then enter the distance between them.",
            "Choose the closest match to your design. You can check each part after tracing.",
            "Start with the parts most likely to need attention.",
            "Choose a format and check where the file will be saved."][i])
        self.next.setText(["Next","Next","Next  ·  Trace","Next","Next  ·  Export"][i])
        self.next.setAccessibleName(self.next.text())
        self.next.setToolTip(self.next.text()+"  ·  Alt+Right")
        self.tips.setVisible(self.settings.value("welcome",True,type=bool))
        self.rail.setVisible(i==3)
        self.layers.setVisible(i==3)
        self.zoom_part.setVisible(i==3)
        self.pan.setChecked(False)
        self.canvas.set_pan(False)
        self.tools["Pick"].setEnabled(self.ai and self.has_weights)
        self.navigation()
        self.notify(["Scroll to zoom   ·   Hold Space and drag to pan","Shift + arrows moves 10 pixels. Enter picks a point.",
            "Tracing keeps your original image intact.","",""][i])
        self.canvas.marks = []
        if i==3:
            self.refresh()
            self.set_tool("Select")
            self.queue.setFocus()
        elif i==4:
            self.prepare_export()
        elif i==1:
            self.canvas.setFocus()
        if self.rgb is not None:
            self.canvas.draw()
            if self.canvas.fitting:
                self.canvas.fit()

    def advance(self):
        if self.step==1:
            self.checkpoint("Set scale")
            source = scale.reference(self.points,self.length.value())
            if self.scale_source!=source:
                self.history = None
                self.done.clear()
            self.scale_source = source
            self.pitch = source["mm_per_px"]
        if self.step==2:
            return self.trace()
        if self.step==4:
            return self.export()
        self.go(self.step+1)

    @property
    def unscaled(self):
        return not self.scale_source or self.scale_source["method"]=="Unscaled"

    def clear_points(self):
        self.checkpoint("Clear points")
        self.points = []
        self.canvas.draw()
        self.size_hint()
        self.canvas.setFocus()

    def size_hint(self):
        if self.step!=1:
            return
        valid = len(self.points)==2 and math.dist(*self.points)>=1 and self.length.value()>0
        self.next.setEnabled(valid and not self.busy)
        self.dimensions.setText(f"Overall height ≈ {self.height_px*self.length.value()/math.dist(*self.points):.1f} mm"
                    if valid else f"{len(self.points)} of 2 points selected")

    def skip_scale(self):
        self.checkpoint("Skip scale")
        self.scale_source = dict(method="Unscaled",acknowledged=True)
        self.go(2)

    def apply_preset(self,name):
        area,gap = PRESETS[name]
        self.area.setValue(area)
        self.gap.setValue(gap)
        if name=="Custom":
            self.advanced.setChecked(True)
            self.drawer.show()

    def deep_trial(self):
        from PySide6.QtWidgets import QInputDialog
        from engine.deep import trial
        kind,ok = QInputDialog.getItem(self,"Experimental Deep Vectorization",
            "Export open patch predictions only. No merging or closed parts.\n"
            "Your current trace stays unchanged. Choose the CPU model.",
            ["curve","line"],0,False)
        if not ok:
            return
        filename,_ = QFileDialog.getSaveFileName(self,"Save experimental strokes",
            f"prediction-{kind}.3dm","Rhino (*.3dm);;SVG (*.svg)")
        if not filename:
            return
        self.run("Running local CPU prediction",lambda:trial(Path(filename),kind,self.rgb,self.pitch,self.scale_source),
                 lambda path:self.notify(f"Experimental strokes saved to {path.name}"),cancellable=False)

    def trace(self):
        if self.history and QMessageBox.question(self,"Trace again","Replace the current parts? You can undo this.")!=QMessageBox.Yes:
            return
        options = self.options()
        def compute():
            result = project.trace(self.rgb,self.pitch,*options)
            if result is None:
                return
            result.report.update(calibration=self.scale_source["method"],target_transform=None)
            if not result.parts:
                raise ValueError("No closed parts found. Try a clearer drawing or a different preset.")
            return result
        def ready(result):
            self.checkpoint("Trace")
            self.new_history(result)
            self.done.clear()
            self.ai_only = False
            self.go(3)
        self.run("Tracing parts",compute,ready)

    def prepare_export(self):
        self.badge.setText(self.badge_text())
        data = self.history.result
        self.summary.setText(f"{len(data.parts)} parts · {len(data.open_curves)} detail lines\n"+
            ("UNSCALED · Do not manufacture" if self.unscaled else "Millimetres · Measured from two points")+
            "\nIncludes a separate inspection report.\n"+
            ("Preview edges are excluded until accepted. Review included inferences." if data.report.get("mode")=="Complete components"
             else "Unaccepted hidden edges are excluded."))
        if not self.path.text():
            base = self.origin or Path(QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation))/"Pendant.png"
            dest = base.with_name(base.stem+"-trace."+self.ext.lower())
            i = 1
            while self.conflict(scale.authorize(dest,self.scale_source)[0]):
                i += 1
                dest = base.with_name(f"{base.stem}-trace-{i}."+self.ext.lower())
            self.path.setText(str(dest))
        self.format(self.ext)

    def format(self,ext):
        self.ext = ext
        for name,b in self.formats.items():
            b.setChecked(name==ext)
        if self.path.text():
            self.path.setText(str(Path(self.path.text()).with_suffix("."+ext.lower())))
            self.path.setToolTip(self.path.text())

    def destination(self):
        name,_ = QFileDialog.getSaveFileName(self,"Export location",self.path.text(),f"{self.ext} (*.{self.ext.lower()})")
        if name:
            self.path.setText(name)

    @staticmethod
    def conflict(path):
        return path.exists() or path.with_suffix(path.suffix+".report.json").exists()

    def export(self):
        try:
            self.format(self.ext)
            path = Path(self.path.text())
            if not path.name:
                raise ValueError("Choose a file name.")
            path,_ = scale.authorize(path,self.scale_source,self.pitch)
        except ValueError as exc:
            return self.error(exc)
        if self.unscaled and QMessageBox.question(self,"Unscaled drawing",
              "This drawing has no physical size. Save it marked UNSCALED?",QMessageBox.Yes|QMessageBox.No,
              QMessageBox.No)!=QMessageBox.Yes:
            return
        if self.conflict(path) and QMessageBox.question(self,"Replace files","Replace the drawing and its report?",
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
            return
        self.run("Writing and checking the export",lambda:export_parts(path,self.history.result,len(self.rgb)*self.pitch,
                 source=self.scale_source),lambda p:self.notify(f"Saved and checked {p.name} and report."),False)


    def menu(self):
        if self.busy:
            return
        m = QMenu(self)
        m.addAction("Open…    Ctrl+O",self.choose)
        m.addAction("Save project…    Ctrl+S",self.save_project)
        history = m.addMenu("History")
        history.addAction("Undo    Ctrl+Z",self.undo).setEnabled(bool(self.past))
        history.addAction("Redo    Ctrl+Y",lambda:self.undo(True)).setEnabled(bool(self.future))
        for title,*_ in reversed(self.past[-8:]):
            history.addAction(title).setEnabled(False)
        if self.step==3 and self.ai:
            m.addAction("Show all parts" if self.ai_only else "Show AI labels only",self.filter_ai)
            m.addAction("Suggestions and learning…",self.editor)
        advanced = m.addMenu("Advanced")
        advanced.addAction("Outline workspace and .jewel projects…",self.studio)
        advanced.addAction("Parts editor and model versions…",self.editor).setEnabled(bool(self.history))
        m.addSeparator()
        m.addAction("Settings…",self.preferences)
        m.addAction("Guide and shortcuts    ?",self.help)
        m.addAction("About Filigree",self.about)
        m.exec(self.menu_button.mapToGlobal(self.menu_button.rect().bottomLeft()))

    def filter_ai(self):
        self.ai_only = not self.ai_only
        self.refresh()
        self.notify("AI labels only. Use the menu to show all parts." if self.ai_only else "Showing all parts.")

    def editor(self):
        from part_editor import PartsDialog
        from app import STYLE
        from PySide6.QtWidgets import QTabWidget
        from copy import deepcopy
        old = self.snapshot("Advanced edits")
        self.new_history(deepcopy(self.history.result))
        audit = self.history.audit.copy()
        dialog = PartsDialog(self,self.rgb,self.history.result,self.pitch)
        dialog.setStyleSheet(STYLE)
        dialog.guided = True
        dialog.history = self.history
        self.history.result.report["edits"] = self.history.audit
        dialog.refresh()
        if self.ai:
            dialog.findChild(QTabWidget).setCurrentIndex(1)
        else:
            dialog.assist.setEnabled(False)
            dialog.preview.setEnabled(False)
        dialog.exec()
        self.push(old)
        if self.history.audit!=audit:
            self.done.clear()
        self.go(3)
        dialog.deleteLater()

    def studio(self):
        from app import Studio,STYLE
        window = Studio()
        window.setStyleSheet(STYLE)
        window.setAttribute(Qt.WA_DeleteOnClose)
        window.setWindowTitle("Filigree · Advanced · Separate workspace")
        self.workspaces = getattr(self,"workspaces",[])+[window]
        if self.rgb is not None:
            image,title,pitch,source,folder = self.rgb,self.filename.text(),self.pitch,self.scale_source,self.parts_folder
            def install():
                window.install(image,title,pitch)
                window.parts_folder = folder
                if source:
                    window.reset_scale(pitch,source["method"],source)
            window.job.finished.connect(install)
        window.show()

    def preferences(self):
        d = QDialog(self)
        d.setWindowTitle("Settings")
        form = QFormLayout(d)
        fields = {}
        for key,items,default in [("units",["Millimetres"],"Millimetres"),("theme",["System","Light","Dark"],"System"),
                     ("language",["English"],"English"),("preset",list(PRESETS),"Pendant")]:
            field = combo(key,items)
            field.setCurrentText(self.settings.value(key,default))
            field.setEnabled(len(items)>1)
            form.addRow("Default preset" if key=="preset" else key.title(),field)
            fields[key] = field
        for key,name in (("ai","Enable local AI"),("welcome","Show welcome tips")):
            field = QCheckBox(name)
            field.setChecked(self.settings.value(key,True,type=bool))
            fields[key] = field
            form.addRow(field)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        buttons.accepted.connect(d.accept)
        buttons.rejected.connect(d.reject)
        form.addRow(buttons)
        if d.exec():
            for k,f in fields.items():
                self.settings.setValue(k,f.isChecked() if isinstance(f,QCheckBox) else f.currentText())
            self.ai = fields["ai"].isChecked()
            self.ai_only = False
            self.theme()
            self.go(self.step)

    def help(self):
        QMessageBox.information(self,"Guide and shortcuts",
            "Open a clear drawing. Pick two points a known distance apart. Enter the length in millimetres, trace, check the parts and choose an export format. Verified means you reviewed every part, not that a measurement is certified.\n\n"
            "Ctrl+O open · Ctrl+S save · Ctrl+Z undo · Ctrl+Y redo\nAlt+Left / Right back and next · Alt+M menu\n"
            "Wheel or +/− zoom · 1 actual size · 0 fit · Z zoom to selected parts\n"
            "Pan with Space + drag or middle drag. Click the overview to navigate.\nArrows move the pointer · Shift moves faster · Enter picks\n"
            "Review list · Arrows move · Enter accepts · F fixes · S skips\nV select · P smart pick · M merge · X split · R redraw · D measure · L layers\n"
            "Advanced opens the original tools. Outline projects use .jewel and open in a separate workspace.")

    def about(self):
        QMessageBox.about(self,"About Filigree","Filigree 1.0 · Guided workspace\nOffline jewellery drawing tools\n\n"
            "Qt and PySide6 · LGPL v3\nOpenCV and MobileSAM · Apache 2.0\nONNX Runtime, ezdxf and rhino3dm · MIT\n"
            "NumPy, SciPy and Shapely · BSD\nPillow · HPND\nFiligree icons · CC0 1.0\nLocal correction models · Private local use")
