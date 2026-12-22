"""Dedicated Parts workspace. The host trace remains untouched."""
from pathlib import Path
from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QDialog, QGraphicsScene,QGraphicsView,QVBoxLayout,QHBoxLayout,
    QPushButton,QListWidget,QListWidgetItem,QAbstractItemView,QInputDialog,QMessageBox,
    QLabel,QFileDialog,QGridLayout,QWidget,QTabWidget)

from engine.part_export import export_parts
from scale_dialog import destination
from engine.scale import describe
from engine.part_edit import History
from engine.parts import TYPES


class Diagram(QGraphicsView):
    def wheelEvent(self,event):
        factor = 1.25 if event.angleDelta().y()>0 else .8
        self.scale(factor,factor)

    def mousePressEvent(self,event):
        pos = self.mapToScene(event.position().toPoint())
        editor = self.window()
        if editor.assist.sam.isChecked() and not editor.tool:
            self.anchor = pos
            return
        if editor.tool:
            if event.button()==Qt.RightButton:
                editor.finish()
            else:
                editor.marks.append([pos.x()*editor.pitch,pos.y()*editor.pitch])
                if editor.tool=="split" and len(editor.marks)==2:
                    editor.finish()
                else:
                    editor.paint()
            return
        for item in self.scene().items(pos):
            if item.data(0):
                editor.select(item.data(0))
                return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self,event):
        if getattr(self,"anchor",None) is not None:
            start,self.anchor = self.anchor,None
            pos = self.mapToScene(event.position().toPoint())
            end = (pos.x(),pos.y()) if (pos-start).manhattanLength()>6 else None
            self.window().assist.click((start.x(),start.y()),end,event.button()==Qt.RightButton,
                                       bool(event.modifiers() & Qt.ShiftModifier))
            return
        super().mouseReleaseEvent(event)


class PartsDialog(QDialog):
    def __init__(self,parent,image,result,pitch):
        super().__init__(parent)
        self.setWindowTitle("Filigree   /   Parts")
        self.resize(1130,780)
        self.image = image
        from engine.face_data import Corrections
        folder = getattr(parent,"parts_folder",None)
        self.history = History(result,Corrections(folder,image) if folder else None)
        self.preview_model = None
        self.pitch = pitch
        self.tool,self.marks = None,[]
        h,w = image.shape[:2]
        self.source = QPixmap.fromImage(QImage(image.data,w,h,image.strides[0],QImage.Format_RGB888))
        self.scene = QGraphicsScene(self)
        self.view = Diagram(self.scene,self)
        self.view.setRenderHint(QPainter.Antialiasing)
        self.view.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.view.setDragMode(QGraphicsView.ScrollHandDrag)
        self.view.setBackgroundBrush(QColor("#202629"))
        layout = QHBoxLayout(self)
        layout.addWidget(self.view,1)
        side = QWidget()
        side.setFixedWidth(350)
        layout.addWidget(side)
        panel = QVBoxLayout(side)
        self.heading = QLabel()
        panel.addWidget(self.heading)
        self.scale_source = getattr(parent,"scale_source",None)
        scale_info = QLabel(describe(self.scale_source))
        scale_info.setWordWrap(True)
        panel.addWidget(scale_info)
        legend = QLabel("Teal   visible      Red   review\nAmber dashes   do not trust      Blue   selected")
        panel.addWidget(legend)
        self.preview = QPushButton("Load AI preview (synthetic)")
        self.preview.clicked.connect(self.toggle_preview)
        panel.addWidget(self.preview)
        self.gap_overlay = QPushButton("Show closed gaps")
        self.blob_overlay = QPushButton("Show unexplained ink")
        for control in (self.gap_overlay,self.blob_overlay):
            control.setCheckable(True)
            control.toggled.connect(self.paint)
            panel.addWidget(control)
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.itemSelectionChanged.connect(self.paint)
        self.list.itemChanged.connect(self.toggle)
        panel.addWidget(self.list,1)
        self.status = QLabel()
        self.status.setWordWrap(True)
        panel.addWidget(self.status)
        from parts_assist import Assist
        tabs = QTabWidget()
        editing = QWidget()
        grid = QGridLayout(editing)
        self.assist = Assist(self,folder)
        tabs.addTab(editing,"Edit")
        tabs.addTab(self.assist,"AI and selection")
        panel.addWidget(tabs)
        for i,key in enumerate(("rename","relabel","delete","merge","split","redraw","accept",
                                "reject","front","back","undo","redo","fit","export","space")):
            b = QPushButton("Mark as space" if key=="space" else key.title())
            b.clicked.connect(lambda checked=False,k=key:self.action(k))
            grid.addWidget(b,i//2,i%2)
        for seq,key in (("Ctrl+Z","undo"),("Ctrl+Y","redo"),("Return","finish")):
            QShortcut(seq,self,activated=lambda k=key:self.action(k))
        verify = QPushButton("Verify measured parts")
        verify.clicked.connect(self.verify_parts)
        panel.addWidget(verify)
        self.refresh()
        active = self.assist.root/"active.txt"
        if active.exists() and active.read_text().strip()!="base":
            self.assist.activate(active.read_text().strip())

    def toggle_preview(self):
        from engine.local_ai import load_preview
        if self.preview_model is None:
            path,_ = QFileDialog.getOpenFileName(self,"Verified local forest","","OpenCV model (*.xml)")
            if not path:
                return
            try:
                self.preview_model = load_preview(path)
            except (ValueError,OSError,KeyError) as exc:
                self.status.setText(f"Rules active. {exc}")
                return
        else:
            self.preview_model = None
            self.assist.weights = None
        self.refresh()

    def verify_parts(self):
        from tools.parts_checks import inspect
        from collections import Counter
        data,missed = inspect(self.image,self.history.result,self.pitch)
        overlay = self.image.copy()
        overlay[missed] = (255,0,0)
        h,w = overlay.shape[:2]
        preview = QImage(overlay.data,w,h,overlay.strides[0],QImage.Format_RGB888)
        self.check_overlay = QPixmap.fromImage(preview)
        self.paint()
        counts = Counter(reason for row in data["review"] for reason in row["reasons"])
        details = ", ".join(f"{n} {name}" for name,n in sorted(counts.items()))
        mirror = data["mirror"]
        axis = f"mirror IoU {mirror['ink_iou']:.2f}" if mirror else "no mirror estimate"
        self.status.setText(f"Unexplained ink {data['unexplained_pct']:.2f}% / "
                            f"{len(data['uncovered'])} uncovered cells / {len(data['doubled'])} overlapping cells / "
                            f"boundary tolerance {data['tolerance_px']} px / {data['inferred_parts']} inferred / {axis}\n"
                            f"{details}\nReview IDs {', '.join(str(row['id']) for row in data['review'][:20])}")

    def showEvent(self,event):
        super().showEvent(event)
        self.action("fit")

    def select(self,key):
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.UserRole)==key:
                self.list.setCurrentRow(i)
                break

    def refresh(self,key=None):
        self.check_overlay = None
        self.assist.prompt = None
        data = self.history.result
        data.report.pop("ai_preview",None)
        if self.preview_model:
            from engine.local_ai import suggest
            data.report["ai_preview"] = suggest(data,self.preview_model)
            for pred in data.report["ai_preview"].values():
                pred["needs_type"] |= pred["probability"]<self.assist.threshold.value()
            data.report["layer_threshold"] = self.assist.threshold.value()
        self.preview.setText("Turn off AI preview" if self.preview_model else "Load AI preview (synthetic)")
        setting = data.report.get("outline_position","Region boundary")
        from engine.join_review import summary
        self.heading.setText(f"{len(data.parts)} parts / {len(data.open_curves)} detail curves / {setting}"+summary(data))
        self.heading.setWordWrap(True)
        self.gap_overlay.setToolTip("Magenta marks endpoint joins. Refused joins appear in the export report.")
        self.blob_overlay.setToolTip("Red: possible noise. Blue: wide stroke. Green: filled solid.")
        self.blob_overlay.setVisible("blobs" in data.report)
        self.list.blockSignals(True)
        self.list.clear()
        from engine.assistance import priority
        for p in priority(data):
            item = QListWidgetItem(f"{p.id}   {p.name}   ·   {p.type}   {p.confidence:.0%}" +
                                   ("\n"+" · ".join(p.review) if p.review else ""))
            item.setData(Qt.UserRole,p.id)
            item.setCheckState(Qt.Checked if p.visible else Qt.Unchecked)
            item.setToolTip(f"{p.area_mm2:.3f} mm²   ·   depth order {p.z_order}\n"+", ".join(p.review+p.flags))
            ai = data.report.get("ai_preview",{}).get(p.id)
            if "user: space" in p.flags:
                item.setText(item.text()+"\nUser: space / geometry retained")
            elif "user: type" in p.flags:
                item.setText(item.text()+"\nUser label")
            elif ai:
                choices = " / ".join(f"{v['label']} {v['probability']:.0%}" for v in ai["top2"])
                item.setText(item.text()+f"\nAI preview · {choices}"+("\nNeeds type · use Relabel" if ai["needs_type"] else ""))
                item.setToolTip(item.toolTip()+f"\n{ai['model']} {ai['version']} · part {ai['part_probability']:.1%}"
                                +"\nMedian replacement effects: "+str(ai["contributions"]))
            elif self.preview_model:
                item.setText(item.text()+"\nRule · outside model classes")
            else:
                item.setText(item.text()+" · Rule")
            proposal = data.report.get("completions",{}).get(p.id)
            if p.completed and isinstance(proposal,dict):
                item.setToolTip(item.toolTip()+f"\n{proposal['method']} / {proposal['length_px']:.1f} px / {proposal['confidence']}")
            corrected = any(s.startswith("user:") for s in p.flags)
            group = data.report.get("groups",{}).get(p.id)
            if group:
                item.setText(item.text()+"\n"+group)
            self.list.addItem(item)
            visible = [True,bool(ai),bool(ai and ai["margin"]<.15),corrected or bool(group)]
            item.setHidden(not visible[self.assist.filter.currentIndex()])
        self.list.blockSignals(False)
        self.select(key)
        self.paint()

    def toggle(self,item):
        self.apply("visibility",[item.data(Qt.UserRole)])

    def ids(self):
        return [it.data(Qt.UserRole) for it in self.list.selectedItems()]

    def path(self,q,color,width,key=None,closed=False,dashed=False):
        if not q:
            return
        path = QPainterPath(QPointF(q[0][0]/self.pitch,q[0][1]/self.pitch))
        for x,y in q[1:]:
            path.lineTo(x/self.pitch,y/self.pitch)
        if closed:
            path.closeSubpath()
        pen = QPen(QColor(color),width)
        pen.setCosmetic(True)
        if dashed:
            pen.setStyle(Qt.DashLine)
        item = self.scene.addPath(path,pen)
        item.setData(0,key)

    def paint(self):
        self.scene.clear()
        self.scene.addPixmap(self.check_overlay or self.source).setOpacity(.75 if self.check_overlay else .55)
        self.scene.setBackgroundBrush(QColor("white"))
        self.scene.setSceneRect(self.source.rect().toRectF())
        selected = self.ids()
        data = self.history.result
        visible = {p.id for p in data.parts if p.visible}
        halos = {i for g in data.report.get("group_suggestions",[]) for i in g["ids"]}
        for p in data.parts:
            if p.id in halos and p.visible:
                self.path(p.displayed["points"],"#887340ce",8,p.id,True)
        for e in data.open_curves:
            if e["part_id"] is None or e["part_id"] in visible:
                self.path(e["points"],"#ae5c00" if e.get("review") else "#8152a6",1.5,e["part_id"])
        drawn = set()
        for p in sorted(data.parts,key=lambda p:(p.id not in selected,-p.z_order)):
            if p.visible:
                active = p.id in selected
                color = "#1463ef" if active else "#c23847" if p.review else "#007969"
                observed = p.visible_outline.get("observed_run") if p.suggestion else None
                if observed:
                    self.path(observed,color,3 if active else 1.6,p.id)
                elif p.displayed.get("shared"):
                    q = p.displayed["points"]
                    run = []
                    for a,b in zip(q,q[1:]+q[:1]):
                        edge = tuple(sorted((tuple(a),tuple(b))))
                        if edge in drawn:
                            if run:
                                self.path(run,color,3 if active else 1.6,p.id)
                            run = []
                            continue
                        drawn.add(edge)
                        if not run:
                            run.append(a)
                        run.append(b)
                    if run:
                        self.path(run,color,3 if active else 1.6,p.id)
                else:
                    self.path(p.displayed["points"],color,3 if active else 1.6,p.id,True)
                if p.completed:
                    self.path(p.inferred,"#ff9500",3,p.id,dashed=p.suggestion)
        if self.gap_overlay.isChecked():
            for event in data.report.get("gaps",[]):
                if event.get("reason","closed")=="closed":
                    self.path([[x*self.pitch,y*self.pitch] for x,y in event["endpoints_px"]],"#ec008c",5)
        if self.blob_overlay.isChecked():
            for blob in data.report.get("blobs",[]):
                x,y,w,h = blob["bounds_px"]
                pen = QPen(QColor({"noise":"#c23847","wide stroke":"#087bb6","solid":"#009666"}[blob["kind"]]))
                pen.setCosmetic(True)
                item = self.scene.addRect(x,y,w,h,pen)
                item.setToolTip(blob["kind"])
        if self.tool:
            self.path(self.marks,"#d01abb",3)
            for x,y in self.marks:
                self.scene.addEllipse(x/self.pitch-3,y/self.pitch-3,6,6,QPen(QColor("magenta")))
            self.status.setText("Click start and end across the part." if self.tool=="split" else
                                "Click start, replacement points and end. Right-click to finish the shorter side.")
        else:
            self.status.setText("Scroll to zoom. Ctrl-select two parts to merge. Visibility affects preview only.")

    def finish(self):
        action,pts = self.tool,self.marks
        self.tool,self.marks = None,[]
        if action:
            self.apply(action,self.ids(),pts)

    def apply(self,key,ids,value=None):
        try:
            self.history.edit(key,ids,value)
        except (ValueError,OSError) as exc:
            QMessageBox.warning(self,"Parts",str(exc))
        self.refresh(ids[0] if ids else None)

    def action(self,key):
        if key=="finish":
            return self.finish()
        self.tool,self.marks = None,[]
        if key=="fit":
            self.view.fitInView(self.scene.sceneRect(),Qt.KeepAspectRatio)
            return self.paint()
        if key in ("undo","redo"):
            try:
                self.history.restore(key=="redo")
            except OSError as exc:
                return QMessageBox.warning(self,"Correction log",str(exc))
            return self.refresh()
        if key=="export":
            choice = destination(self,self.scale_source,"Rhino (*.3dm);;DXF (*.dxf);;SVG (*.svg)")
            if choice:
                path,source = choice
                try:
                    export_parts(path,self.history.result,self.source.height()*self.pitch,source=source)
                    self.status.setText(f"Read-back passed. Saved {path.name} and report.")
                except Exception as exc:
                    QMessageBox.warning(self,"Export",str(exc))
            return
        ids = self.ids()
        if not ids or (len(ids)!=1 and key not in ("merge","delete")):
            self.status.setText("Choose a part in the list first.")
            return
        value = None
        if key in ("split","redraw"):
            self.tool = key
            return self.paint()
        if key=="rename":
            value,ok = QInputDialog.getText(self,"Rename","Name")
            if not ok:
                return
        if key=="relabel":
            prediction = self.history.result.report.get("ai_preview",{}).get(ids[0])
            prompt = "Type"
            if prediction:
                prompt += " (AI preview: "+", ".join(x["label"] for x in prediction["top2"])+")"
            value,ok = QInputDialog.getItem(self,"Relabel",prompt,TYPES,0,False)
            if not ok:
                return
        if key=="accept" and ids:
            proposal = self.history.result.report.get("completions",{}).get(ids[0])
            if isinstance(proposal,dict) and proposal.get("crossings"):
                if QMessageBox.question(self,"Confirm hidden geometry",
                        f"This proposed outline crosses {proposal['crossings']} visible boundaries. "
                        "Use it as a hidden edge behind the foreground?",
                        QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
                    return
        self.apply(key,ids,value)

    def reject(self):
        if self.assist.job.state()!=self.assist.job.ProcessState.NotRunning:
            self.assist.job.kill()
            self.assist.job.waitForFinished(3000)
        if self.tool:
            self.tool,self.marks = None,[]
            return self.paint()
        if self.history.audit and not getattr(self,"guided",False) and QMessageBox.question(self,"Close Parts",
                "Close this session? Only exported edits are saved.")!=QMessageBox.Yes:
            return
        super().reject()
