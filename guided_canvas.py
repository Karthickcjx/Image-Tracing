"""Drawing surface for the guided workspace. Scene coordinates are image pixels."""
from PySide6.QtCore import Qt, QPointF, QRectF, QEvent, Signal
from PySide6.QtGui import QColor, QPainterPath, QPen, QPainter, QImage, QPixmap
from PySide6.QtWidgets import QGraphicsView, QGraphicsScene, QGraphicsPathItem, QToolTip

COLORS = {"stone":"#0072b2","stone_seat":"#0072b2","pearl":"#0072b2","bead":"#0072b2",
          "petal":"#a34c91","teardrop":"#a34c91","scroll":"#a34c91"}
TOOLS = dict(Select="V", Pick="P", Merge="M", Split="X", Redraw="R", Measure="D")
DEEPSKETCH_LAYER = "DeepSketch (pink, preview only)"


def pixmap(rgb):
    h,w = rgb.shape[:2]
    return QPixmap.fromImage(QImage(rgb.data,w,h,rgb.strides[0],QImage.Format_RGB888))


class Canvas(QGraphicsView):
    scaleChanged = Signal(float)

    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.setScene(QGraphicsScene(self))
        self.setAccessibleName("Drawing. Plus and minus zoom. Space and drag pans. Zero fits. Enter picks a point.")
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setTransformationAnchor(QGraphicsView.NoAnchor)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.fitting = True
        self.pan = False
        self.overview = QRectF()
        self.setMouseTracking(True)
        self.setAcceptDrops(False)
        self.setFocusPolicy(Qt.StrongFocus)
        self.space = False
        self.drag = None
        self.hover = None
        self.sheet = QPixmap()
        self.cursor_pos = QPointF()
        self.paths = {}
        self.tool = "Select"
        self.marks = []
        self.layers = dict.fromkeys(["Image","Parts","Facet lines","Suggestions"],True)
        self.layers["Confidence"] = False
        self.deepsketch = []

    def image(self,rgb):
        self.deepsketch = []
        self.layers.pop(DEEPSKETCH_LAYER,None)
        self.sheet = pixmap(rgb)
        self.thumbnail = self.sheet.scaled(125,100,Qt.KeepAspectRatio,Qt.SmoothTransformation)
        self.cursor_pos = QPointF(self.sheet.rect().center())
        self.set_pan(False)
        self.fit()

    def fit(self):
        if self.sheet.isNull():
            return
        self.fitting = True
        self.setSceneRect(QRectF(self.sheet.rect()))
        self.resetTransform()
        self.fitInView(self.sceneRect(),Qt.KeepAspectRatio)
        self.scale(.93,.93)
        self.centerOn(self.sceneRect().center())
        self.scaleChanged.emit(self.transform().m11())

    def _pan_range(self):
        # Allow any edge pixel to reach the middle, even on a narrow portrait.
        half = QRectF(self.viewport().rect()).size()/(2*self.transform().m11())
        self.setSceneRect(QRectF(self.sheet.rect()).adjusted(
            -half.width(),-half.height(),half.width(),half.height()))

    def resizeEvent(self,e):
        super().resizeEvent(e)
        if not hasattr(self,"sheet") or self.sheet.isNull():
            return
        if self.fitting:
            self.fit()
        else:
            center = self.mapToScene(self.viewport().rect().center())
            self._pan_range()
            self.centerOn(center)

    def line(self,points,color,closed=False,dash=False,width=2,div=1):
        path = QPainterPath()
        for i,(x,y) in enumerate(points):
            (path.lineTo if i else path.moveTo)(x/div,y/div)
        if closed:
            path.closeSubpath()
        pen = QPen(QColor(color),width,Qt.DashLine if dash else Qt.SolidLine)
        pen.setCosmetic(True)
        return self.scene().addPath(path,pen)

    def draw(self):
        h = self.host
        self.scene().clear()
        self.paths.clear()
        self.hover = None
        if self.layers["Image"] or h.step != 3:
            sheet = self.scene().addPixmap(self.sheet)
            sheet.setTransformationMode(Qt.SmoothTransformation)
        if h.step == 3:
            data = h.history.result
            if self.layers.get(DEEPSKETCH_LAYER):
                for stroke in self.deepsketch:
                    self.line(stroke,"#ed1475",width=2)
            if self.layers["Parts"]:
                for p in data.parts:
                    if not p.visible:
                        continue
                    selected = p.id in h.ids
                    ai = p.id in h.predictions
                    proposed = self.layers["Suggestions"] and (p.suggestion or ai)
                    color = "#d55e00" if selected else COLORS.get(p.type,"#00846f")
                    item = self.line(p.displayed["points"],color,True,proposed,3 if selected else 2,h.pitch)
                    item.setData(0,p.id)
                    item.setData(1,p.name+" · "+p.type.replace("_"," "))
                    self.paths[p.id] = item
                    if selected:
                        item.setBrush(QColor(240,165,0,70))
                    if (p.outline.get("component_fit") and self.layers["Suggestions"]
                            and (selected or not p.suggestion)):
                        self.line(p.inferred,"#d55e00",False,True,3,h.pitch)
                    if p.suggestion and proposed and not p.outline.get("component_fit"):
                        self.line(p.outline["points"],"#d55e00",True,True,2,h.pitch)
                    if self.layers["Confidence"] or proposed:
                        label = "AI" if ai else "?" if proposed else ""
                        if self.layers["Confidence"]:
                            label += f" {p.confidence:.0%}"
                        badge = self.scene().addSimpleText(label)
                        badge.setBrush(QColor("#8f3900"))
                        badge.setFlag(QGraphicsPathItem.ItemIgnoresTransformations)
                        badge.setPos(item.boundingRect().center())
                if self.layers["Suggestions"] and h.ids:
                    from engine.ink import pending
                    repair = pending(data,h.ids[0])
                    if repair:
                        for points in repair["preview"]:
                            self.line(points,"#7950db",False,True,3,h.pitch)
            if self.layers["Facet lines"]:
                for edge in data.open_curves:
                    self.line(edge["points"],"#5654b4",div=h.pitch)
        pts = h.points if h.step==1 else self.marks
        if pts:
            self.line(pts,"#d55e00",width=3)
        self.viewport().update()

    def paintEvent(self,event):
        super().paintEvent(event)
        if self.sheet.isNull():
            return
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor("#d55e00"),2))
        for pt in (self.host.points if self.host.step==1 else self.marks):
            painter.drawEllipse(self.mapFromScene(QPointF(*pt)),6,6)
        if self.hasFocus():
            pos = self.mapFromScene(self.cursor_pos)
            painter.drawLine(pos.x()-10,pos.y(),pos.x()+10,pos.y())
            painter.drawLine(pos.x(),pos.y()-10,pos.x(),pos.y()+10)
        visible = self.mapToScene(self.viewport().rect()).boundingRect()
        bounds = QRectF(self.sheet.rect())
        self.overview = QRectF()
        if not visible.contains(bounds):
            thumb = self.thumbnail
            self.overview = QRectF(12,12,thumb.width(),thumb.height())
            painter.drawPixmap(12,12,thumb)
            painter.translate(12,12)
            scale = thumb.width()/self.sheet.width()
            painter.scale(scale,scale)
            painter.setPen(QPen(QColor("#d55e00"),2/scale))
            painter.drawRect(visible.intersected(bounds))
        painter.end()

    def zoom(self,factor,anchor=None):
        if self.sheet.isNull():
            return
        if anchor is None:
            anchor = self.viewport().rect().center()
        point = self.mapToScene(anchor)
        current = self.transform().m11()
        target = min(64.,max(.001,current*factor))
        self.fitting = False
        self.scale(target/current,target/current)
        self._pan_range()
        shift = QPointF(anchor)-QRectF(self.viewport().rect()).center()
        self.centerOn(point-shift/target)
        self.scaleChanged.emit(target)

    def actual_size(self):
        self.zoom(1/self.transform().m11())

    def focus_parts(self):
        if self.host.step!=3:
            return
        bounds = QRectF()
        for key in self.host.ids:
            if key in self.paths:
                bounds = bounds.united(self.paths[key].path().boundingRect())
        if bounds.isEmpty():
            return
        target = .8*min(self.viewport().width()/bounds.width(),self.viewport().height()/bounds.height())
        self.zoom(target/self.transform().m11())
        self.centerOn(bounds.center())
        self.cursor_pos = bounds.center()
        self.setFocus()

    def wheelEvent(self,event):
        delta = event.angleDelta().y() or event.pixelDelta().y()
        if delta:
            self.zoom(1.25**max(-6,min(6,delta/120)),event.position().toPoint())
            event.accept()
        else:
            event.ignore()

    def viewportEvent(self,event):
        if event.type()==QEvent.NativeGesture and event.gestureType()==Qt.ZoomNativeGesture:
            self.zoom(1+event.value(),event.position().toPoint())
            return True
        return super().viewportEvent(event)

    def keyPressEvent(self,e):
        key = e.key()
        if key==Qt.Key_Space:
            self.space = True
            self._cursor()
        elif key in (Qt.Key_Left,Qt.Key_Right,Qt.Key_Up,Qt.Key_Down) and self.host.step in (1,3):
            delta = 10 if e.modifiers() & Qt.ShiftModifier else 1
            pt = self.cursor_pos+QPointF(int(key==Qt.Key_Right)-int(key==Qt.Key_Left),
                                        int(key==Qt.Key_Down)-int(key==Qt.Key_Up))*delta
            if QRectF(self.sheet.rect()).contains(pt):
                self.cursor_pos = pt
                self.ensureVisible(QRectF(pt.x(),pt.y(),1,1))
                self.viewport().update()
        elif key in (Qt.Key_Return,Qt.Key_Enter):
            if self.tool=="Redraw" and len(self.marks)>=3 and self.host.step==3:
                self.host.finish_line()
            else:
                self.pick(self.cursor_pos,e.modifiers())
        elif key==Qt.Key_Escape:
            self.host.set_tool("Select")
        elif key in (Qt.Key_Plus,Qt.Key_Equal,Qt.Key_Minus):
            self.zoom(.8 if key==Qt.Key_Minus else 1.25)
        elif key==Qt.Key_0:
            self.fit()
        elif key==Qt.Key_1:
            self.actual_size()
        elif key==Qt.Key_Z and not e.modifiers():
            self.focus_parts()
        else:
            super().keyPressEvent(e)

    def keyReleaseEvent(self,event):
        if event.key()==Qt.Key_Space:
            if not event.isAutoRepeat():
                self.space = False
                self._cursor()
            return
        super().keyReleaseEvent(event)

    def focusOutEvent(self,event):
        self.space = False
        self.drag = None
        self._cursor()
        super().focusOutEvent(event)

    def set_pan(self,on):
        self.pan = on
        self.drag = None
        self._cursor()

    def _cursor(self):
        if self.drag is not None:
            self.viewport().setCursor(Qt.ClosedHandCursor)
        elif self.pan or self.space:
            self.viewport().setCursor(Qt.OpenHandCursor)
        else:
            self.viewport().unsetCursor()

    def hit(self,pos):
        return next((i for i in self.scene().items(pos) if isinstance(i,QGraphicsPathItem) and i.data(0) is not None),None)

    def mouseMoveEvent(self,e):
        pos = e.position().toPoint()
        if self.drag is not None:
            delta = self.drag-pos
            self.drag = pos
            for bar,d in ((self.horizontalScrollBar(),delta.x()),(self.verticalScrollBar(),delta.y())):
                bar.setValue(bar.value()+d)
        elif self.host.step==3 and not (self.space or self.pan or self.overview.contains(e.position())):
            hit = self.hit(self.mapToScene(pos))
            if hit!=self.hover:
                if self.hover:
                    self.hover.setBrush(self.old_brush)
                self.hover = hit
                if hit:
                    self.old_brush = hit.brush()
                    hit.setBrush(QColor(86,180,233,95))
                    QToolTip.showText(e.globalPosition().toPoint(),hit.data(1),self)
                else:
                    QToolTip.hideText()

    def mousePressEvent(self,e):
        self.setFocus(Qt.MouseFocusReason)
        if self.overview.contains(e.position()) and e.button()==Qt.LeftButton and not self.space:
            p = e.position()-self.overview.topLeft()
            self.centerOn(p.x()*self.sheet.width()/self.overview.width(),
                          p.y()*self.sheet.height()/self.overview.height())
            return
        if e.button()==Qt.MiddleButton or (self.space or self.pan) and e.button()==Qt.LeftButton:
            self.drag = e.position().toPoint()
            if self.fitting:
                self.zoom(1)
            self._cursor()
            return
        self.cursor_pos = self.mapToScene(e.position().toPoint())
        self.pick(self.cursor_pos,e.modifiers(),e.button()==Qt.RightButton)
        self.viewport().update()

    def mouseReleaseEvent(self,e):
        self.drag = None
        self._cursor()

    def pick(self,point,modifiers,right=False):
        if not QRectF(self.sheet.rect()).contains(point):
            return
        hit = self.hit(point)
        self.host.pick((point.x(),point.y()),hit.data(0) if hit else None,
                       bool(modifiers & Qt.ControlModifier),right)
