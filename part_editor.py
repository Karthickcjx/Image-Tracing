"""Dedicated Parts workspace. The host trace remains untouched."""
from pathlib import Path
from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QDialog, QGraphicsScene,QGraphicsView,QVBoxLayout,QHBoxLayout,
    QPushButton,QListWidget,QListWidgetItem,QAbstractItemView,QInputDialog,QMessageBox,
    QLabel,QFileDialog,QGridLayout,QWidget)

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


class PartsDialog(QDialog):
    def __init__(self,parent,image,result,pitch):
        super().__init__(parent)
        self.setWindowTitle("Filigree   /   Parts")
        self.resize(1130,780)
        self.history = History(result)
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
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.itemSelectionChanged.connect(self.paint)
        self.list.itemChanged.connect(self.toggle)
        panel.addWidget(self.list,1)
        self.status = QLabel()
        self.status.setWordWrap(True)
        panel.addWidget(self.status)
        grid = QGridLayout()
        panel.addLayout(grid)
        for i,key in enumerate(("rename","relabel","delete","merge","split","redraw","accept",
                                "reject","front","back","undo","redo","fit","export")):
            b = QPushButton(key.title())
            b.clicked.connect(lambda checked=False,k=key:self.action(k))
            grid.addWidget(b,i//2,i%2)
        for seq,key in (("Ctrl+Z","undo"),("Ctrl+Y","redo"),("Return","finish")):
            QShortcut(seq,self,activated=lambda k=key:self.action(k))
        self.refresh()

    def showEvent(self,event):
        super().showEvent(event)
        self.action("fit")

    def select(self,key):
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.UserRole)==key:
                self.list.setCurrentRow(i)
                break

    def refresh(self,key=None):
        data = self.history.result
        self.heading.setText(f"{len(data.parts)} parts    /    {len(data.open_curves)} detail curves")
        self.list.blockSignals(True)
        self.list.clear()
        for p in sorted(data.parts,key=lambda p:(p.confidence,p.id)):
            item = QListWidgetItem(f"{p.id}   {p.name}   ·   {p.type}   {p.confidence:.0%}" +
                                   ("\n"+" · ".join(p.review) if p.review else ""))
            item.setData(Qt.UserRole,p.id)
            item.setCheckState(Qt.Checked if p.visible else Qt.Unchecked)
            item.setToolTip(f"{p.area_mm2:.3f} mm²   ·   depth order {p.z_order}\n"+", ".join(p.review+p.flags))
            self.list.addItem(item)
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
        self.scene.addPixmap(self.source).setOpacity(.55)
        self.scene.setBackgroundBrush(QColor("white"))
        self.scene.setSceneRect(self.source.rect().toRectF())
        selected = self.ids()
        data = self.history.result
        visible = {p.id for p in data.parts if p.visible}
        for e in data.open_curves:
            if e["part_id"] is None or e["part_id"] in visible:
                self.path(e["points"],"#ae5c00" if e.get("review") else "#8152a6",1.5,e["part_id"])
        for p in sorted(data.parts,key=lambda p:(p.id in selected,p.z_order)):
            if p.visible:
                active = p.id in selected
                color = "#1463ef" if active else "#c23847" if p.review else "#007969"
                self.path(p.displayed["points"],color,3 if active else 1.6,p.id,True)
                if p.completed:
                    self.path(p.inferred,"#ff9500",3,p.id,dashed=p.suggestion)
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
        except ValueError as exc:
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
            self.history.restore(key=="redo")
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
            value,ok = QInputDialog.getItem(self,"Relabel","Type",TYPES,0,False)
            if not ok:
                return
        self.apply(key,ids,value)

    def reject(self):
        if self.tool:
            self.tool,self.marks = None,[]
            return self.paint()
        if self.history.audit and QMessageBox.question(self,"Close Parts",
                "Close this session? Only exported edits are saved.")!=QMessageBox.Yes:
            return
        super().reject()
