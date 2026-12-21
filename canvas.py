import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QGraphicsView, QGraphicsScene, QToolTip


class Canvas(QGraphicsView):
    picked = Signal(list)
    moved = Signal(int, int, float, float)
    zoomed = Signal(str)

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setMouseTracking(True)
        self.setBackgroundBrush(QColor("#202529"))
        self.setRenderHint(QPainter.Antialiasing)
        self.setTransformationAnchor(self.ViewportAnchor.AnchorUnderMouse)
        self.loops = []
        self.scale_mm = 1
        self.layers = {"Source": True, "Outer": True, "Inner": True, "Edge strength": False}
        self.layers.update({"Deviation": False, "Original": False})
        self.selected = None
        self.set_mode("Pan")

    def set_mode(self, mode):
        self.mode = mode
        self.clicks = []
        self.node = None
        self.setDragMode(self.DragMode.ScrollHandDrag if mode == "Pan" else self.DragMode.NoDrag)
        if mode != "Pan":
            self.viewport().setCursor(Qt.CrossCursor)
        self.viewport().update()

    def display(self, rgb):
        h, w, _ = rgb.shape
        image = QImage(rgb.data, w, h, rgb.strides[0], QImage.Format_RGB888)
        self.scene().clear()
        self.source = self.scene().addPixmap(QPixmap.fromImage(image))
        self.source.setVisible(self.layers["Source"])
        self.setSceneRect(0, 0, w, h)
        self.fit()

    def fit(self):
        self.fitInView(self.sceneRect(), Qt.KeepAspectRatio)
        self.scale(.93, .93)
        self.zoomed.emit(f"{self.transform().m11():.0%}")

    def wheelEvent(self, event):
        factor = 1.22 if event.angleDelta().y() > 0 else 1/1.22
        if .002 < self.transform().m11()*factor < 64:
            self.scale(factor, factor)
            self.zoomed.emit(f"{self.transform().m11():.0%}")

    def visible(self, loop):
        return self.layers["Inner" if loop["hole"] else "Outer"]

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton or self.mode == "Pan":
            return super().mousePressEvent(event)
        p = self.mapToScene(event.pos())
        if not self.sceneRect().contains(p):
            return
        if self.mode == "Nodes":
            near = 9 / self.transform().m11()
            for i, loop in enumerate(self.loops):
                if self.visible(loop) and "stroke_width" not in loop:
                    for j, (x, y) in enumerate(loop.get("handles", loop["points"])):
                        d = math.hypot(p.x()-x/self.scale_mm, p.y()-y/self.scale_mm)
                        if d < near:
                            self.node = i, j
                            near = d
            self.preview = p
        else:
            n = 4 if self.mode == "Rectify" else 2
            if len(self.clicks) == n:
                self.clicks.clear()
            self.clicks.append((p.x(), p.y()))
            if len(self.clicks) == n:
                self.picked.emit(self.clicks.copy())
        self.viewport().update()

    def mouseMoveEvent(self, event):
        if self.node:
            self.preview = self.mapToScene(event.pos())
            self.viewport().update()
        else:
            pos = self.mapToScene(event.pos())
            for loop in self.loops:
                if not self.visible(loop):
                    continue
                for tip in loop.get("tips",[]):
                    x,y = tip["position_mm"]
                    if tip["low_confidence"] and math.hypot(x/self.scale_mm-pos.x(),y/self.scale_mm-pos.y())*self.transform().m11()<9:
                        QToolTip.showText(event.globalPosition().toPoint(),
                            f"Tip may be shortened by up to {tip['review_mm']:.4f} mm (estimate)",self)
                        return
            QToolTip.hideText()
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.node:
            i, j = self.node
            self.node = None
            p = self.mapToScene(event.pos())
            if self.sceneRect().contains(p):
                self.moved.emit(i, j, p.x()*self.scale_mm, p.y()*self.scale_mm)
            self.viewport().update()
        else:
            super().mouseReleaseEvent(event)

    def drawForeground(self, painter, rect):
        def pen(color, width=1.6):
            stroke = QPen(QColor(color))
            stroke.setCosmetic(True)
            stroke.setWidthF(width)
            painter.setPen(stroke)

        r = 3.6/self.transform().m11()
        s = self.scale_mm
        for i, loop in enumerate(self.loops):
            if not self.visible(loop):
                continue
            draw = painter.drawPolygon if loop.get("closed", True) else painter.drawPolyline
            if self.layers["Original"] and "original" in loop:
                pen("#ae58c2", 2.4)
                draw(QPolygonF([QPointF(x/s, y/s) for x,y in loop["original"]]))
            pen("#0086bc" if loop["hole"] else "#00ac84")
            poly = QPolygonF([QPointF(x/s, y/s) for x,y in loop["points"]])
            if self.layers["Deviation"] and "segments" in loop:
                offset = 0
                for k, seg in enumerate(loop["segments"]):
                    m = seg["metrics"]
                    color = ("#cf2446" if not m["passed"] else
                             "#d68200" if m["hausdorff"] > .75*loop["tolerance"] else "#00856e")
                    pen(color, 4 if self.selected == (i,k) else 2)
                    end = offset + seg["edges"]
                    painter.drawPolyline(QPolygonF([poly[n % len(poly)] for n in range(offset,end+1)]))
                    offset = end
            elif self.layers["Edge strength"]:
                for j, value in enumerate(loop["confidence"]):
                    if j == len(poly)-1 and not loop.get("closed", True):
                        break
                    pen("#d8314f" if value < .45 else "#dd8600" if value < .75 else "#009477", 2.5)
                    painter.drawLine(poly[j], poly[(j+1) % len(poly)])
            elif loop.get("circle") and self.mode != "Nodes":
                x, y, radius = loop["circle"]
                painter.drawEllipse(QPointF(x/s, y/s), radius/s, radius/s)
            else:
                draw(poly)
            for tip in loop.get("tips",[]):
                if tip["low_confidence"]:
                    x,y = tip["position_mm"]
                    pen("#e29112", 2.6)
                    painter.drawEllipse(QPointF(x/s,y/s),2*r,2*r)
            if self.mode == "Nodes" and "stroke_width" not in loop:
                pen("#162527", 1)
                nodes = [self.preview if self.node == (i,j) else QPointF(x/s,y/s)
                         for j,(x,y) in enumerate(loop.get("handles", loop["points"]))]
                if "handles" in loop:
                    painter.drawPolygon(QPolygonF(nodes))
                painter.setBrush(QColor("#fdf7da"))
                for p in nodes:
                    painter.drawEllipse(p, r, r)
                painter.setBrush(Qt.NoBrush)
        if self.clicks:
            pen("#ef476f", 2)
            line = QPolygonF([QPointF(*p) for p in self.clicks])
            painter.drawPolyline(line)
            for p in line:
                painter.drawEllipse(p, r, r)


