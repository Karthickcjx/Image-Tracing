"""Drawing surface for the guided workspace. Scene coordinates are image pixels."""
from PySide6.QtCore import Qt, QPointF, QRectF, QEvent
from PySide6.QtGui import QColor, QPainterPath, QPen, QPainter, QImage, QPixmap
from PySide6.QtWidgets import QGraphicsView, QGraphicsScene, QGraphicsPathItem, QToolTip

COLORS = {"stone":"#0072b2","stone_seat":"#0072b2","pearl":"#0072b2","bead":"#0072b2",
          "petal":"#a34c91","teardrop":"#a34c91","scroll":"#a34c91"}
TOOLS = dict(Select="V", Pick="P", Merge="M", Split="X", Redraw="R", Measure="D")


def pixmap(rgb):
    h,w = rgb.shape[:2]
    return QPixmap.fromImage(QImage(rgb.data,w,h,rgb.strides[0],QImage.Format_RGB888))


class Canvas(QGraphicsView):
    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.setScene(QGraphicsScene(self))
        self.setAccessibleName("Drawing. Arrow keys move the pointer. Enter picks a point.")
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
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

    def image(self,rgb):
        self.sheet = pixmap(rgb)
        self.cursor_pos = QPointF(self.sheet.rect().center())
        self.setSceneRect(QRectF(self.sheet.rect()))
        self.fit()

    def fit(self):
        if not self.sheet.isNull():
            self.resetTransform()
            self.fitInView(self.sceneRect(),Qt.KeepAspectRatio)
            self.scale(.93,.93)

    def resizeEvent(self,e):
        super().resizeEvent(e)
        if hasattr(self,"sheet"):
            self.fit()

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
                    if p.outline.get("component_fit") and self.layers["Suggestions"]:
                        self.line(p.inferred,"#d55e00",False,True,3,h.pitch)
                    if p.suggestion and proposed:
                        self.line(p.outline["points"],"#d55e00",True,True,2,h.pitch)
                    if self.layers["Confidence"] or proposed:
                        label = "AI" if ai else "?" if proposed else ""
                        if self.layers["Confidence"]:
                            label += f" {p.confidence:.0%}"
                        badge = self.scene().addSimpleText(label)
                        badge.setBrush(QColor("#8f3900"))
                        badge.setFlag(QGraphicsPathItem.ItemIgnoresTransformations)
                        badge.setPos(item.boundingRect().center())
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
        if not visible.contains(self.sceneRect()):
            thumb = self.sheet.scaled(125,100,Qt.KeepAspectRatio,Qt.SmoothTransformation)
            painter.drawPixmap(12,12,thumb)
            painter.translate(12,12)
            scale = thumb.width()/self.sheet.width()
            painter.scale(scale,scale)
            painter.setPen(QPen(QColor("#d55e00"),2/scale))
            painter.drawRect(visible.intersected(self.sceneRect()))
        painter.end()

    def zoom(self,factor):
        if .01 < self.transform().m11()*factor < 90:
            self.scale(factor,factor)

    def wheelEvent(self,event):
        self.zoom(1.0016**event.angleDelta().y())

    def viewportEvent(self,event):
        if event.type()==QEvent.NativeGesture and event.gestureType()==Qt.ZoomNativeGesture:
            self.zoom(1+event.value())
            return True
        return super().viewportEvent(event)

    def keyPressEvent(self,e):
        key = e.key()
        if key==Qt.Key_Space:
            self.space = True
        elif key in (Qt.Key_Left,Qt.Key_Right,Qt.Key_Up,Qt.Key_Down) and self.host.step in (1,3):
            delta = 10 if e.modifiers() & Qt.ShiftModifier else 1
            pt = self.cursor_pos+QPointF(int(key==Qt.Key_Right)-int(key==Qt.Key_Left),
                                        int(key==Qt.Key_Down)-int(key==Qt.Key_Up))*delta
            if self.sceneRect().contains(pt):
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
        elif key in (Qt.Key_Plus,Qt.Key_Minus):
            self.zoom(1.2 if key==Qt.Key_Plus else .83)
        else:
            super().keyPressEvent(e)

    def keyReleaseEvent(self,event):
        if event.key()==Qt.Key_Space:
            self.space = False
        super().keyReleaseEvent(event)

    def hit(self,pos):
        return next((i for i in self.scene().items(pos) if isinstance(i,QGraphicsPathItem) and i.data(0) is not None),None)

    def mouseMoveEvent(self,e):
        pos = e.position().toPoint()
        if self.drag is not None:
            delta = self.drag-pos
            self.drag = pos
            for bar,d in ((self.horizontalScrollBar(),delta.x()),(self.verticalScrollBar(),delta.y())):
                bar.setValue(bar.value()+d)
        elif self.host.step==3:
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
        if self.space or e.button()==Qt.MiddleButton:
            self.drag = e.position().toPoint()
            return
        self.cursor_pos = self.mapToScene(e.position().toPoint())
        self.pick(self.cursor_pos,e.modifiers(),e.button()==Qt.RightButton)
        self.viewport().update()

    def mouseReleaseEvent(self,e):
        self.drag = None

    def pick(self,point,modifiers,right=False):
        if not self.sceneRect().contains(point):
            return
        hit = self.hit(point)
        self.host.pick((point.x(),point.y()),hit.data(0) if hit else None,
                       bool(modifiers & Qt.ControlModifier),right)
