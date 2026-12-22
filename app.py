if __name__ == "__main__":
    from multiprocessing import freeze_support
    freeze_support()

import copy
import hashlib
import math
import json
import sys
from tempfile import TemporaryDirectory
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog,
    QFormLayout, QHBoxLayout, QInputDialog, QLabel, QMainWindow, QMessageBox,
    QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from canvas import Canvas
from engine import capture, project, fiducial, budget, verification, profiles
from engine.topology import move_handle
from engine.export import export
from engine.sample import pendant
from engine import scale as scaling
from scale_dialog import destination
from engine.trace import trace, validate


class TraceJob(QThread):
    def __init__(self, rgb, scale, params):
        super().__init__()
        self.rgb, self.scale, self.params = rgb, scale, params
        self.result = self.error = None

    def run(self):
        try:
            inspect = self.params.pop("profile_review",False)
            config = self.params.pop("budget_config", None)
            self.result = trace(self.rgb if self.params.get("preprocess") else cv2.cvtColor(self.rgb, cv2.COLOR_RGB2GRAY),
                                self.scale, **self.params)
            if config:
                budget.apply(self.result, self.rgb, self.scale, self.params, config)
                self.params["budget_config"] = config
            if inspect:
                profiles.review(self.result,self.rgb,self.scale,self.params)
                self.params["profile_review"] = True
        except Exception as exc:
            self.error = str(exc)


def button(label, callback, accent=False):
    widget = QPushButton(label)
    widget.clicked.connect(lambda: callback())
    if accent:
        widget.setObjectName("accent")
    return widget


def number(value, maximum, step, decimals=3):
    widget = QDoubleSpinBox()
    widget.setDecimals(decimals)
    widget.setRange(10**-decimals, maximum)
    widget.setSingleStep(step)
    widget.setValue(value)
    return widget


def row(*widgets):
    layout = QHBoxLayout()
    layout.setSpacing(5)
    for w in widgets:
        layout.addWidget(w)
    return layout


class Studio(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Filigree   /   Jewellery tracer")
        self.resize(1240, 840)
        self.setMinimumSize(940, 620)
        self.dirty = False
        self.busy = False
        self.result = None
        self.view = Canvas()
        self.view.picked.connect(self.pick)
        self.view.moved.connect(self.move_node)
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(14, 10, 14, 12)
        logo = QLabel("◈  Filigree")
        logo.setObjectName("brand")
        self.title = QLabel()
        self.save_button = button("Save project", self.save)
        self.export_button = button("Export CAD", self.write, True)
        header = row(logo, self.title, button("Open…", self.open_file),
                     button("Sample", self.sample), self.save_button, self.export_button)
        header.setStretch(1, 1)
        layout.addLayout(header)
        body = QHBoxLayout()
        layout.addLayout(body, 1)
        work = QVBoxLayout()
        body.addLayout(work, 1)
        tools = QHBoxLayout()
        self.modes = QButtonGroup(self)
        for name in ("Pan", "Scale", "Rectify", "Measure", "Nodes"):
            b = button(name, lambda mode=name: self.mode(mode))
            b.setCheckable(True)
            self.modes.addButton(b)
            tools.addWidget(b)
        self.pan = self.modes.buttons()[0]
        tools.addWidget(button("Parts", self.parts_dialog))
        tools.addStretch()
        self.zoom = QLabel()
        self.view.zoomed.connect(self.zoom.setText)
        tools.addWidget(self.zoom)
        tools.addWidget(button("Fit", self.view.fit))
        work.addLayout(tools)
        work.addWidget(self.view, 1)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        work.addWidget(self.hint)
        layers = QHBoxLayout()
        self.overlays = {}
        for name in self.view.layers:
            check = QCheckBox(name)
            self.overlays[name] = check
            check.setChecked(self.view.layers[name])
            check.toggled.connect(lambda value, key=name: self.layer(key, value))
            layers.addWidget(check)
        work.addLayout(layers)

        scroll = QScrollArea()
        scroll.setFixedWidth(314)
        scroll.setWidgetResizable(True)
        panel = QWidget()
        panel.setObjectName("panel")
        scroll.setWidget(panel)
        body.addWidget(scroll)
        side = QVBoxLayout(panel)
        side.setContentsMargins(16, 8, 16, 14)
        side.setSpacing(10)

        def section(title):
            text = QLabel(title)
            text.setObjectName("section")
            side.addWidget(text)

        section("01    Calibration")
        self.calibration = QLabel()
        self.calibration.setWordWrap(True)
        side.addWidget(self.calibration)
        self.dpi = number(600, 100000, 100, 2)
        self.dpi.setMinimum(1)
        side.addLayout(row(self.dpi, button("Apply scan DPI", self.apply_dpi)))
        side.addWidget(button("Rectify with camera profile", self.camera_photo))
        self.advice = QLabel()
        self.advice.setWordWrap(True)
        side.addWidget(self.advice)
        section("02    Outline settings")
        self.polarity = QComboBox()
        self.polarity.addItems(["Auto", "Dark", "Light"])
        self.threshold = QSpinBox()
        self.threshold.setRange(-1, 255)
        self.threshold.setSpecialValueText("Auto")
        self.threshold.setValue(-1)
        self.tolerance = number(.04, 10, .01)
        self.area = number(.05, 10000, .05)
        self.area.setMinimum(0)
        form = QFormLayout()
        form.setHorizontalSpacing(10)
        for label, w in [("Foreground", self.polarity), ("Threshold", self.threshold),
                         ("Fit limit (mm)", self.tolerance), ("Min area (mm²)", self.area)]:
            form.addRow(label, w)
        self.fit_mode = QComboBox()
        self.fit_mode.addItems(["Classic", "Advanced"])
        form.addRow("Curve fitting", self.fit_mode)
        self.parts_mode = QComboBox()
        self.parts_mode.addItems(["Designer graph", "Legacy regions", "Inner border", "Shared centreline", "Components + overlaps"])
        form.addRow("Parts mode",self.parts_mode)
        self.border_smooth = QComboBox()
        self.border_smooth.addItems(["Balanced","Smooth","Exact"])
        self.border_smooth.setEnabled(False)
        form.addRow("Smoothness",self.border_smooth)
        from PySide6.QtWidgets import QSlider
        self.shared_adjust = QSlider(Qt.Horizontal)
        self.shared_adjust.setRange(50,150)
        self.shared_adjust.setValue(100)
        self.shared_adjust.setEnabled(False)
        form.addRow("Smoothing 50–150%",self.shared_adjust)
        self.outline_position = QComboBox()
        self.outline_position.addItems(["Centreline","Inner edge","Outer edge"])
        form.addRow("Outline position",self.outline_position)
        self.border_snap = QCheckBox("Snap shared lines")
        form.addRow(self.border_snap)
        def update_snap():
            self.border_snap.setEnabled(self.parts_mode.currentIndex()==2 and self.outline_position.currentIndex()==0
                                        and self.border_smooth.currentText()!="Exact")
        for field in (self.parts_mode,self.outline_position,self.border_smooth):
            field.currentIndexChanged.connect(update_snap)
        update_snap()
        self.parts_angle = number(30,89,5,1)
        form.addRow("Gap angle (degrees)",self.parts_angle)
        self.parts_mode.currentIndexChanged.connect(
            lambda i: (self.outline_position.setEnabled(i in (0,2)),self.parts_angle.setEnabled(i!=1),
                       self.border_smooth.setEnabled(i>=2),self.shared_adjust.setEnabled(i>=3)))
        self.input_mode = QComboBox()
        self.input_mode.addItems(["Standard", "Centreline", "Region outline", "Auto"])
        form.addRow("Interpretation", self.input_mode)
        self.gap = number(.05, 100, .01)
        self.gap.setMinimum(0)
        form.addRow("Flag gaps (mm)", self.gap)
        form.setRowVisible(self.gap, False)
        self.input_mode.currentIndexChanged.connect(
            lambda i: form.setRowVisible(self.gap, i in (2,3)))
        self.automatic = QCheckBox("Automatic preprocessing")
        self.automatic.setToolTip("Keep a valid native trace. If tracing fails, retry with a temporary margin and resampling.")
        form.addRow(self.automatic)
        self.split_budget = QCheckBox("Allocate end-to-end budget")
        self.request = number(.035,10,.005)
        self.cap = number(.035,10,.005)
        self.cap.setMinimum(.005)
        self.split_budget.setToolTip("Advanced Standard only. Fit limit above sets the initial contour pass.")
        self.smoothing = number(.50, 1, .05, 2)
        self.sensitivity = number(.50, 1, .05, 2)
        self.smoothing.setMinimum(0)
        self.sensitivity.setMinimum(0)
        self.symmetry = QComboBox()
        self.symmetry.addItems(["Off", "Mirror X", "Mirror Y", "Rotate 180"])
        self.g2 = QCheckBox("Prefer G2 continuity")
        self.profile_review = QCheckBox("Review glare and thin strokes")
        self.stable_tips = QCheckBox("Stabilize and review tips")
        self.corners = QCheckBox("Protect sharp corners")
        for label, field in [("",self.split_budget), ("Request (mm)",self.request),
                             ("Fit cap (mm)",self.cap), ("Smoothing", self.smoothing), ("Corner sensitivity", self.sensitivity),
                             ("Snap symmetry", self.symmetry), ("", self.g2), ("", self.corners), ("",self.stable_tips),
                             ("",self.profile_review)]:
            form.addRow(label, field)
            form.setRowVisible(field, False)
            self.fit_mode.currentIndexChanged.connect(
                lambda index, w=field: form.setRowVisible(w, bool(index)))
        side.addLayout(form)
        self.run_button = button("Trace outlines", self.run_trace, True)
        side.addWidget(self.run_button)
        section("03    Review")
        self.verification = QLabel()
        self.verification.setWordWrap(True)
        side.addWidget(self.verification)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        side.addWidget(self.summary)
        self.review = QComboBox()
        self.review.setMinimumContentsLength(14)
        self.review.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.review.activated.connect(self.review_segment)
        side.addWidget(self.review)
        self.undo_button = button("Undo", lambda: self.history(-1))
        self.redo_button = button("Redo", lambda: self.history(1))
        side.addLayout(row(self.undo_button, self.redo_button))
        side.addWidget(button("Check outer width…", self.check_width))
        self.check = QLabel()
        self.check.setWordWrap(True)
        side.addWidget(self.check)
        side.addStretch()
        for key, callback in [("Ctrl+Z", self.undo_button.click), ("Ctrl+Y", self.redo_button.click),
                              ("Ctrl+S", self.save_button.click), ("Ctrl+O", self.open_file),
                              ("Esc", self.pan.click)]:
            action = QAction(self)
            action.setShortcut(key)
            action.triggered.connect(lambda checked=False, fn=callback: None if self.busy else fn())
            self.addAction(action)
        self.sample()

    def layer(self, key, value):
        self.view.layers[key] = value
        self.view.source.setVisible(self.view.layers["Source"])
        self.view.viewport().update()
        if key == "Deviation" and value:
            self.hint.setText("Segment deviation   /   Red failed   /   Amber over 75% of limit   /   Green within 75%")
        if key == "Edge strength" and value:
            self.hint.setText("Edge strength   •   Red weak   /   Orange moderate   /   Green strong. "
                              "These are image gradients, not accuracy estimates.")

    def mode(self, mode):
        self.checking_scale = False
        self.view.set_mode(mode)
        self.hint.setText({
            "Pan": "Drag to pan   ·   Scroll to zoom   ·   Use Scale for a known distance or apply scanner DPI.",
            "Scale": "Click two points a known distance apart. Use a reference in the same plane.",
            "Rectify": "Click a known rectangle clockwise from top left. This crops the image to the rectangle.",
            "Measure": "Click two points to measure the distance. Press Esc to pan.",
            "Nodes": "Drag endpoints or controls. Classic circle edits convert the circle to a polygon.",
        }[mode])

    def warn(self, message):
        QMessageBox.warning(self, "Filigree", str(message))

    def discard(self):
        return not self.dirty or QMessageBox.question(
            self, "Unsaved changes", "Discard the current unsaved work?") == QMessageBox.Yes

    def closeEvent(self, event):
        if self.busy or not self.discard():
            event.ignore()

    def sample(self):
        if not self.discard():
            return
        rgb, scale = pendant()
        self.install(rgb, "Rosette   /   Synthetic sample", scale, "Synthetic")
        self.set_params(dict(polarity="auto", threshold=None, tolerance=.04, min_area=.05))
        self.run_trace(sample=True)

    def install(self, rgb, title, scale=None, method="Uncalibrated", dpi=None):
        if method=="Synthetic" or title not in ("Rectified window","Rectified image"):
            self.parts_folder = None
        self.rgb = np.ascontiguousarray(rgb)
        self.title.setText("    /    " + title[:52])
        self.title.setTextFormat(Qt.PlainText)
        self.view.display(self.rgb)
        self.advice.setText(" ".join(capture.quality(rgb)))
        self.dpi.setValue(dpi or 600)
        self.reset_scale(scale or 25.4/(dpi or 600), method)
        self.dirty = False
        QTimer.singleShot(0, self.view.fit)

    def parts_dialog(self):
        if not self.scale:
            return self.warn("Set the scale first.")
        designer = self.parts_mode.currentIndex()!=1
        prompt = "Maximum gap in local stroke widths (0 disables)" if designer else "Maximum endpoint gap (mm, 0 disables)"
        gap,ok = QInputDialog.getDouble(self,"Trace parts",prompt,2 if designer else 0,0,20 if designer else 100,3)
        if not ok:
            return
        from engine.parts import segment
        from part_editor import PartsDialog
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            threshold = self.threshold.value()
            settings = dict(min_area=self.area.value(),polarity=self.polarity.currentText().lower(),
                            threshold=None if threshold<0 else threshold)
            if designer:
                from engine.designer import trace_parts
                if self.parts_mode.currentIndex()==2:
                    from engine.smooth import trace_border as trace_parts
                    settings.update(smoothness=self.border_smooth.currentText(),snap=self.border_snap.isChecked())
                if self.parts_mode.currentIndex()>=3:
                    from engine.strokes import trace_shared
                    if self.parts_mode.currentIndex()==4:
                        from engine.components import trace_components as trace_shared
                    result = trace_shared(self.rgb,self.scale,self.border_smooth.currentText(),
                                          self.shared_adjust.value(),factor=gap,angle=self.parts_angle.value(),**settings)
                else:
                    result = trace_parts(self.rgb,self.scale,self.outline_position.currentText(),
                                         gap,self.parts_angle.value(),**settings)
            else:
                result = segment(self.rgb,self.scale,gap,**settings)
                result.report.update(mode="Legacy regions",outline_position="Region boundary")
            result.report.update(calibration=self.method,target_transform=self.plane)
        except (ValueError,cv2.error) as exc:
            return self.warn(str(exc))
        finally:
            QApplication.restoreOverrideCursor()
        if not result.parts:
            return self.warn("No closed parts detected. Check scale and endpoint gap.")
        PartsDialog(self,self.rgb,result,self.scale).exec()

    def camera_photo(self):
        """Apply an offline camera profile to the image, or require two-point scale."""
        path, _ = QFileDialog.getOpenFileName(self, "Camera profile", "", "Camera profile (*.json)")
        if not path or not self.discard():
            return
        pitch, ok = QInputDialog.getDouble(self, "Rectified grid", "Grid spacing (mm/px)", .04, .004, .2, 4)
        if not ok:
            return
        try:
            camera = json.loads(Path(path).read_text(encoding="utf-8-sig"))
            rgb, transform = fiducial.rectify(self.rgb, camera, pitch)
        except (OSError, ValueError, KeyError, TypeError, cv2.error, np.linalg.LinAlgError) as exc:
            self.reset_scale(None, "Uncalibrated")
            self.calibration.setText(fiducial.MANUAL)
            self.mode("Scale")
            return self.warn(f"{exc} Select two points for manual scale. {fiducial.MANUAL}")
        self.install(rgb, "Rectified window", transform.mm_per_px, "ChArUco")
        self.set_plane(transform.plane)

    def set_plane(self, mapping):
        """Expose independent scale checks separately from output grid spacing."""
        self.plane = mapping
        if mapping:
            self.scale_source = dict(method="ChArUco",mm_per_px=self.scale,
                                     uncertainty_mm_per_px=mapping["uncertainty_mm_per_px"])
            self.show_source()
            self.calibration.setText(
                f"Target pitch {mapping['input_pitch']:.6f} +/- {mapping['uncertainty_mm_per_px']:.6f} mm/px"
                f"\nCheck RMS {mapping['check_rms_mm']:.5f} mm | Grid {self.scale:.5f} mm/px")

    def show_source(self):
        text = scaling.describe(self.scale_source)
        self.statusBar().showMessage(text)
        self.verification.setText(text+("\n"+verification.label(self.trace_checks()) if self.result else ""))

    def reset_scale(self, scale, method, source=None):
        self.plane = None
        self.scale, self.method = scale, method
        self.checking_scale = False
        self.scale_source = source
        if method=="Synthetic":
            self.scale_source = dict(method=method,mm_per_px=scale)
        self.view.scale_mm = scale or 1
        self.calibration.setText(f"{method}   ·   {scale:.6f} mm/px" if scale else
                                 "Set a reference distance or confirm the scanner DPI.")
        if self.scale_source is None:
            self.calibration.setText("Unscaled preview. Set two points or confirm the scanner DPI.")
        if method == "Two points":
            self.calibration.setText(self.calibration.text()+"\n"+fiducial.MANUAL)
        self.run_button.setEnabled(bool(scale))
        self.previous, self.following = [], []
        self.result = None
        self.edits, self.index = [], 0
        self.pan.click()
        self.refresh()

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open image or project", "",
            "Images and projects (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp *.jewel);;All files (*)")
        if not path or not self.discard():
            return
        try:
            if path.lower().endswith(".jewel"):
                rgb, data = project.load(path)
                self.set_params(data["params"])
                self.install(rgb, Path(path).name, data["scale"], data["method"])
                self.parts_folder = Path(path).parent
                self.scale_source = data.get("scale_source")
                self.set_plane(data.get("plane"))
                if self.scale_source:
                    self.calibration.setText(scaling.describe(self.scale_source))
                else:
                    self.calibration.setText("Unscaled preview. Confirm the scale.")
                self.result, self.params = data["result"], data["params"]
                self.edits, self.index = data["edits"], data["index"]
                self.refresh()
            else:
                rgb, dpi = capture.load_image(path)
                self.install(rgb, Path(path).name, dpi=dpi)
                self.parts_folder = Path(path).parent
                self.automatic.setChecked(True)
        except Exception as exc:
            self.warn(exc)

    def save(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save trace", "Design.jewel", "Filigree (*.jewel)")
        if path:
            try:
                project.save(path, self.rgb, dict(scale=self.scale, method=self.method, plane=self.plane,scale_source=self.scale_source,
                    result=self.result, params=self.params, edits=self.edits, index=self.index))
                self.dirty = False
                self.parts_folder = Path(path).parent
                self.hint.setText(f"Saved project to {path}")
            except Exception as exc:
                self.warn(exc)

    def apply_dpi(self):
        dpi = self.dpi.value()
        if QMessageBox.question(self,"Confirm scanner DPI",
                f"Use {dpi:g} DPI as a known scan resolution? The fallback of 600 DPI is an estimate.",
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes and self.discard():
            self.reset_scale(25.4/dpi,"Confirmed DPI",dict(method="Confirmed DPI",dpi=dpi,mm_per_px=25.4/dpi))

    def pick(self, points):
        mode = self.view.mode
        distance = math.dist(*points) if len(points) == 2 else 0
        if mode == "Measure":
            self.hint.setText(f"Distance    {distance*self.scale:.4f} mm" if self.scale
                              else "Set scale first to measure in millimetres.")
            return
        if mode == "Scale":
            if distance < 1:
                return self.warn("Choose two distinct points.")
            mm, ok = QInputDialog.getDouble(self, "Set scale", "Reference length (mm)", 10, .001, 10000, 4)
            if not ok:
                self.checking_scale = False
                return
            if self.checking_scale:
                self.scale_source = scaling.crosscheck(self.scale_source,points,mm)
                self.checking_scale = False
                self.pan.click()
                self.show_source()
                if self.scale_source["crosscheck"]["warning"]:
                    self.warn(scaling.describe(self.scale_source))
                return
            note,ok = QInputDialog.getText(self,"Reference dimension","Note (optional)")
            if ok and self.discard():
                self.reset_scale(mm/distance,"Two points",scaling.reference(points,mm,note))
                if QMessageBox.question(self,"Check the scale","Pick a second known distance to cross-check?",
                        QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
                    self.modes.buttons()[1].click()
                    self.checking_scale = True
                    self.hint.setText("Choose the endpoints of the second reference dimension.")
        elif mode == "Rectify":
            w, ok = QInputDialog.getDouble(self, "Rectify", "Width (mm)", 50, .01, 10000, 3)
            if not ok:
                return
            h, ok = QInputDialog.getDouble(self, "Rectify", "Height (mm)", 50, .01, 10000, 3)
            if ok and self.discard():
                try:
                    rgb, scale = capture.rectify(self.rgb, np.array(points)-.5, w, h)
                    self.install(rgb, "Rectified image", scale, "Four corners")
                    self.scale_source = dict(method="Four corners",points_px=points,width_mm=w,height_mm=h,mm_per_px=scale)
                    self.calibration.setText(scaling.describe(self.scale_source))
                    self.show_source()
                except Exception as exc:
                    self.warn(exc)

    def set_params(self, params):
        self.polarity.setCurrentText(params["polarity"].title())
        self.threshold.setValue(-1 if params["threshold"] is None else params["threshold"])
        config = params.get("budget_config",{})
        self.split_budget.setChecked(bool(config))
        self.request.setValue(config.get("request_mm",.035))
        self.cap.setValue(config.get("cap_mm",.035))
        self.tolerance.setValue(config.get("initial_mm",params["tolerance"]))
        self.area.setValue(params["min_area"])
        self.fit_mode.setCurrentText(params.get("mode", "classic").title())
        self.automatic.setChecked(params.get("preprocess", False))
        self.input_mode.setCurrentIndex(["standard","centreline","region","auto"].index(
            params.get("interpretation", "standard")))
        self.gap.setValue(params.get("gap_mm", .05))
        self.smoothing.setValue(params.get("smoothing", .5))
        self.sensitivity.setValue(params.get("sensitivity", .5))
        self.g2.setChecked(params.get("g2", False))
        self.profile_review.setChecked(params.get("profile_review",False))
        self.stable_tips.setChecked(params.get("stable_tips",False))
        self.corners.setChecked(params.get("corners", False))
        self.symmetry.setCurrentText(params.get("symmetry", "off").title())

    def run_trace(self, sample=False):
        if self.index and QMessageBox.question(self, "Re-trace", "Replace your node edits?") != QMessageBox.Yes:
            return
        t = self.threshold.value()
        params = dict(polarity=self.polarity.currentText().lower(), threshold=None if t < 0 else t,
                      tolerance=self.tolerance.value(), min_area=self.area.value())
        params.update(mode=self.fit_mode.currentText().lower(), smoothing=self.smoothing.value(),
                      sensitivity=self.sensitivity.value(), g2=self.g2.isChecked(),
                      symmetry=self.symmetry.currentText().lower())
        params["interpretation"] = self.input_mode.currentText().lower().split()[0]
        params["gap_mm"] = self.gap.value()
        params["corners"] = self.corners.isChecked()
        if self.profile_review.isChecked() and params["mode"]=="advanced":
            if params["interpretation"]!="standard":
                return self.warn("Choose Standard interpretation for profile review.")
            params["profile_review"] = True
        if self.stable_tips.isChecked() and params["mode"]=="advanced":
            params["stable_tips"] = True
        params["preprocess"] = self.automatic.isChecked() or self.input_mode.currentIndex() != 0
        if self.split_budget.isChecked() and params["mode"]=="advanced":
            if params["interpretation"]!="standard":
                return self.warn("Choose Standard interpretation to split the budget.")
            params["budget_config"] = dict(
                request_mm=self.request.value(),cap_mm=self.cap.value(),initial_mm=params["tolerance"],
                sensor_pitch=self.plane["input_pitch"] if self.plane else self.scale,
                calibration_mm=max(map(abs,self.plane["signed_errors_mm"])) if self.plane else None)
        self.busy = True
        self.centralWidget().setEnabled(False)
        self.run_button.setText("Tracing…")
        self.job = TraceJob(self.rgb, self.scale, params)
        self.job.finished.connect(self.trace_done)
        self.sample_job = sample
        self.job.start()

    def trace_done(self):
        self.busy = False
        self.centralWidget().setEnabled(True)
        self.run_button.setText("Trace outlines")
        if self.job.error:
            message = self.job.error
            if not self.job.params["preprocess"] and message.startswith("Foreground touches the frame."):
                message = ("Foreground touches the frame. Enable Automatic preprocessing and click "
                           "Trace outlines again to add a temporary margin. Check foreground polarity "
                           "if the background was selected.")
            return self.warn(message + " The previous result, if any, is unchanged.")
        if self.result:
            self.previous.append((self.result, self.params, self.edits[:self.index], self.index))
            self.following.clear()
        self.result, self.params = self.job.result, self.job.params
        self.edits, self.index = [], 0
        self.dirty = not self.sample_job
        self.pan.click()
        self.refresh()


    def trace_checks(self):
        """Use the displayed geometry and settings saved with the last trace."""
        b = self.result.get("budget")
        request = b["request_mm"] if b else self.params["tolerance"]
        return verification.assess(self.view.loops,self.scale,request,self.plane,b,bool(self.index),
                                   profiles=self.result.get("profiles"))

    def refresh(self):
        self.check.clear()
        self.known = None
        loops = copy.deepcopy(self.result["loops"]) if self.result else []
        for i, j, x, y in self.edits[:self.index]:
            self.edit(loops[i], j, x, y)
        self.review.clear()
        self.view.selected = None
        self.records = [(i, k, s) for i, loop in enumerate(loops)
                        for k, s in enumerate(loop.get("segments", []))]
        self.records.sort(key=lambda row: (row[2]["metrics"]["passed"], -row[2]["metrics"]["hausdorff"]))
        self.review.setVisible(bool(self.records))
        failed = sum(not s["metrics"]["passed"] for _, _, s in self.records)
        if self.records:
            self.review.addItem(f"Review {len(self.records)} segments / {failed} failed")
            for i,k,s in self.records:
                m = s["metrics"]
                flag = "" if m["passed"] else "FAIL "
                self.review.addItem(f"{flag}{i+1}.{k+1} {s['type']}  {m['hausdorff']:.4f} mm")
            if failed:
                self.overlays["Deviation"].setChecked(True)
        for key in ("Original", "Deviation"):
            self.overlays[key].setEnabled(bool(self.records))
            if not self.records:
                self.overlays[key].setChecked(False)
        self.view.loops = loops
        self.view.viewport().update()
        self.save_button.setEnabled(bool(loops))
        self.export_button.setEnabled(bool(loops) and not failed)
        self.undo_button.setEnabled(self.index > 0 or bool(self.previous))
        self.redo_button.setEnabled(self.index < len(self.edits) or bool(self.following))
        if not loops:
            self.show_source()
            self.summary.setText("Trace the image to review closed outlines.")
            return
        self.show_source()
        holes = sum(loop["hole"] for loop in loops)
        extents = []
        for loop in loops:
            if loop["circle"]:
                x, _, r = loop["circle"]
                extents.extend([x-r, x+r])
            else:
                extents.extend(p[0] for p in loop["points"])
        self.width_mm = max(extents)-min(extents)
        error = ("Manual edits · fit unverified" if self.index else
                 f"Fit vs measured contour   {self.result['max_error']:.4f} mm")
        if self.records:
            error = f"Fit vs measured contour   {self.worst_deviation():.4f} mm"
            if failed:
                error += f"  /  {failed} failed"
            snaps = [l["symmetry"] for l in loops if "symmetry" in l]
            if snaps:
                changed = [s["max_change_mm"] for s in snaps if s["applied"]]
                error += f"\nSnapped {len(changed)}/{len(snaps)}   /   max shift {max(changed, default=0):.4f} mm"
        self.summary.setText(f"{len(loops)-holes} outer   /   {holes} inner   ·   {self.width_mm:.3f} mm wide\n"
            f"Threshold   {self.result['threshold']:g}   ·   Limit   {self.params['tolerance']:g} mm\n"
            + error + "\n" + " ".join(self.result["warnings"]))
        if "preprocess" in self.result:
            p = self.result["preprocess"]
            details = self.summary.text().split("\n")
            if "graph" in self.result:
                details[0] = f"{len(loops)} strokes · {self.width_mm:.3f} mm wide · read-only"
            if "suggested" in p:
                details.insert(0, f"Suggested {p['suggested']} · used {p['used']}")
            self.summary.setText("\n".join(details))
        flags = [t for loop in loops for t in loop.get("tips",[]) if t["low_confidence"]]
        if flags:
            self.summary.setText(self.summary.text()+f"\nInspect {len(flags)} amber tips. Hover to see estimates.")
        if "budget" in self.result:
            self.summary.setText(self.summary.text()+"\n"+budget.describe(self.result["budget"]))
        if "corner_review" in self.result:
            self.summary.setText(self.summary.text()+"\n"+self.result["corner_review"])

    def worst_deviation(self):
        return max(s["metrics"]["hausdorff"] for _, _, s in self.records)

    def review_segment(self, index):
        if not index:
            self.view.selected = None
            self.view.viewport().update()
            return
        i, k, seg = self.records[index-1]
        m = seg["metrics"]
        self.overlays["Deviation"].setChecked(True)
        self.view.selected = i,k
        x, y = seg["source"][len(seg["source"])//2]
        self.view.centerOn(x/self.scale, y/self.scale)
        self.view.viewport().update()
        self.hint.setText(f"{seg['type'].title()}   /   max {m['max']:.5f}   mean {m['mean']:.5f}   "
                          f"P95 {m['p95']:.5f}   Hausdorff {m['hausdorff']:.5f} mm   /   "
                          f"bound {m['upper_bound']:.5f} mm   /   {m['nodes']} nodes   /   fit score {m['confidence']:.0%}")

    @staticmethod
    def edit(loop, j, x, y):
        if "segments" in loop:
            move_handle(loop, j, x, y)
        else:
            loop["points"][j] = [x, y]
            loop["circle"] = None
            loop["confidence"][j] = 0

    def move_node(self, i, j, x, y):
        loop = self.view.loops[i]
        if math.dist(loop.get("handles", loop["points"])[j], (x, y)) < 1e-8:
            return
        edited = copy.deepcopy(self.view.loops)
        try:
            self.edit(edited[i], j, x, y)
            validate(edited)
        except ValueError as exc:
            return self.warn(exc)
        self.following.clear()
        self.edits[self.index:] = [[i, j, x, y]]
        self.history(1)

    def history(self, delta):
        if 0 <= self.index + delta <= len(self.edits):
            self.index += delta
        else:
            src, dst = ((self.previous, self.following) if delta < 0
                        else (self.following, self.previous))
            if not src:
                return
            dst.append((self.result, self.params, self.edits, self.index))
            self.result, self.params, self.edits, self.index = src.pop()
            self.set_params(self.params)
        self.dirty = True
        self.refresh()

    def check_width(self):
        if not self.result:
            return self.warn("Trace the image first.")
        value, ok = QInputDialog.getDouble(self, "Verify scale", "Measured overall width (mm)",
                                           self.width_mm, .001, 100000, 4)
        if ok:
            self.known = value
            diff = self.width_mm-value
            status = "Within fit limit" if abs(diff) <= self.params["tolerance"] else "Needs review"
            self.check.setText(f"{status}   ·   Δ {diff:+.4f} mm")

    def write(self):
        choice = destination(self,self.scale_source,"AutoCAD (*.dxf);;SVG (*.svg);;Rhino (*.3dm)")
        if not choice:
            return
        path,source = choice
        try:
            validate(self.view.loops)
            report = dict(engine="classical", opencv=cv2.__version__, numpy=np.__version__,
                image_sha256=hashlib.sha256(self.rgb).hexdigest(), mm_per_px=self.scale,
                budget=self.result.get("budget"),verification=self.trace_checks(),
                error_references=dict(fit="Fitted curves vs measured contour",
                                      measurement_vs_cad_mm=None,end_to_end_vs_cad_mm=None,
                                      scale_vs_truth_mm_per_px=None,physical_error_mm=None),
                calibration=self.method, target_transform=self.plane,
                calibration_status="Independent fiducial checks" if self.plane else fiducial.MANUAL,
                calibration_residual_mm=self.plane["check_rms_mm"] if self.plane else None, params=self.params,
                threshold_used=self.result["threshold"], known_width_mm=self.known,
                width_mm=self.width_mm, manual_edits=self.index,
                max_fit_error_mm=None if self.index else self.result["max_error"],
                capture_advice=self.advice.text(), warnings=self.result["warnings"])
            if self.records:
                report.update(engine="advanced", max_fit_error_mm=self.worst_deviation(),
                    curves=[dict(loop=i, segment=k, type=s["type"], **s["metrics"])
                            for i,k,s in self.records],
                    symmetry=[loop.get("symmetry") for loop in self.view.loops])
            if "preprocess" in self.result:
                report["preprocess"] = self.result["preprocess"]
                report["engine"] = self.params["mode"]
                if "regions" in self.result:
                    report["regions"] = self.result["regions"]
            if "profiles" in self.result:
                report["profiles"] = self.result["profiles"]
            if self.params.get("stable_tips"):
                report["tip_review"] = [dict(loop=i,**tip) for i,l in enumerate(self.view.loops)
                                        for tip in l.get("tips",[])]
            if "corner_review" in self.result:
                report["corner_review"] = self.result["corner_review"]
                report["anchors"] = [loop.get("corners",[]) for loop in self.view.loops]
            path = export(path,self.view.loops,len(self.rgb)*self.scale,report,source=source)
            self.hint.setText(f"Read-back passed   ·   {path}   +   .report.json")
        except Exception as exc:
            self.warn(exc)


STYLE = """
QWidget {font: 10pt "Segoe UI"; color:#273739; background:#ecf0ee;}
#panel, #panel QLabel, #panel QCheckBox {background:#ffffff;}
#brand {font: bold 18pt "Segoe UI"; color:#10685e; padding:0 8px;}
#section {font: bold 12pt "Segoe UI"; color:#12645c; padding-top:10px;}
QScrollArea,QGraphicsView {border:0;}
QPushButton,QComboBox,QSpinBox,QDoubleSpinBox {
 background:white; padding:7px 9px; border:1px solid #cbd6d1; border-radius:5px;}
QPushButton:hover {background:#def1eb;}
QPushButton:checked {background:#254741;color:white;}
QPushButton#accent {background:#12675d;color:white;border-color:#12675d;font-weight:bold;}
QPushButton#accent:hover {background:#188276;}
QPushButton:disabled,QPushButton#accent:disabled {background:#e5ebe8;color:#829490;border-color:#d8dfdb;}
QCheckBox {padding:6px 0;}
"""


if __name__ == "__main__":
    if len(sys.argv)==4 and sys.argv[1]=="--train-parts":
        from engine.retrain import train
        def progress(message):
            Path(sys.argv[3],"progress.txt").write_text(message,encoding="utf8")
        try:
            train(Path(sys.argv[2]),Path(sys.argv[3]),progress)
        except Exception as exc:
            progress(f"Training failed: {exc}")
            sys.exit(1)
        sys.exit(0)
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    if "--smoke-test" not in sys.argv and "--advanced" not in sys.argv:
        from guided_window import Workflow
        if "--guided-test" in sys.argv:
            from tempfile import TemporaryDirectory
            from PySide6.QtCore import QSettings
            with TemporaryDirectory() as tmp:
                root = Path(tmp)
                window = Workflow(QSettings(str(root/"test.ini"),QSettings.IniFormat),root)
                window.setAttribute(Qt.WA_DontShowOnScreen)
                window.show()
                def check_start():
                    if window.busy:
                        return QTimer.singleShot(50,check_start)
                    ok = window.rgb is not None and window.next.isEnabled() and not window.grab().isNull()
                    if "--without-models" in sys.argv:
                        ok = ok and not window.has_weights and window.missing_shown
                    if ok and "--zoom-test" in sys.argv:
                        from PySide6.QtCore import QPoint,QPointF
                        from PySide6.QtGui import QWheelEvent
                        canvas = window.canvas
                        window.fit.click()
                        before = canvas.transform().m11()
                        pos = QPointF(canvas.viewport().rect().center())
                        app.sendEvent(canvas.viewport(),QWheelEvent(pos,canvas.viewport().mapToGlobal(pos),
                            QPoint(),QPoint(0,120),Qt.NoButton,Qt.NoModifier,Qt.ScrollUpdate,False))
                        app.processEvents()
                        ok = canvas.transform().m11()>before
                        window.zoom_level.click()
                        ok = ok and window.zoom_level.text()=="100%"
                        window.fit.click()
                        ok = ok and abs(canvas.transform().m11()-before)<1e-6
                    if ok and "--guided-trace-test" in sys.argv:
                        import guided_project
                        image = np.full((150,150,3),255,np.uint8)
                        cv2.circle(image,(75,75),55,(0,0,0),3)
                        cv2.circle(image,(75,75),22,(0,0,0),3)
                        try:
                            ok = len(guided_project.trace(image,.03,"Centreline",.05,2,30).parts)==2
                            if ok and "--components-test" in sys.argv:
                                from engine.part_export import export_parts
                                window.method.setCurrentText("Components + overlaps")
                                test = np.full((340,390,3),255,np.uint8)
                                cv2.circle(test,(180,185),85,(0,0,0),5,cv2.LINE_AA)
                                cv2.rectangle(test,(70,65),(290,148),(255,255,255),-1)
                                cv2.rectangle(test,(70,65),(290,148),(0,0,0),5,cv2.LINE_AA)
                                data = guided_project.trace(test,.02,"Centreline",1.,2,30,window.method.currentText())
                                ok = any(p.displayed.get("component_fit") for p in data.parts)
                                export_parts(root/"components.3dm",data,6.8,source=dict(method="Synthetic",mm_per_px=.02))
                                if "--deep-test" in sys.argv:
                                    from engine.deep import trial
                                    for kind in ("curve","line"):
                                        trial(root/(kind+".3dm"),kind,test,.02,dict(method="Synthetic",mm_per_px=.02))
                        except Exception:
                            ok = False
                    app.exit(0 if ok else 4)
                QTimer.singleShot(100,check_start)
                sys.exit(app.exec())
        window = Workflow()
        window.show()
        sys.exit(app.exec())
    app.setStyleSheet(STYLE)
    window = Studio()
    if "--smoke-test" in sys.argv:
        window.setAttribute(Qt.WA_DontShowOnScreen)
        window.show()
        window.job.wait()
        if window.job.error:
            sys.exit(2)
        app.processEvents()
        try:
            window.fit_mode.setCurrentText("Advanced")
            window.run_trace()
            window.job.wait()
            if window.job.error:
                raise ValueError(window.job.error)
            app.processEvents()
            if not window.records or not window.export_button.isEnabled():
                raise ValueError("Advanced fit unavailable or outside tolerance")
            window.review_segment(1)
            window.grab()
            with TemporaryDirectory() as folder:
                from engine.parts import segment
                from engine.part_export import export_parts
                from part_editor import PartsDialog
                image = np.full((150,150,3),255,np.uint8)
                cv2.circle(image,(75,75),55,(0,0,0),3)
                cv2.circle(image,(75,75),22,(0,0,0),3)
                from engine.designer import trace_parts
                parts = trace_parts(image,.03)
                if len(parts.parts)!=2 or not any(p.parent_id for p in parts.parts):
                    raise ValueError("Parts hierarchy failed")
                editor = PartsDialog(window,image,parts,.03)
                editor.setAttribute(Qt.WA_DontShowOnScreen)
                editor.show()
                editor.grab()
                if "--sam-test" in sys.argv:
                    from engine.assistance import Prompts
                    from engine.local_ai import REGISTRY
                    weights = REGISTRY.parent/"sam" if getattr(sys,"frozen",False) else Path("build/ai/sam")
                    prompt = Prompts(image,parts,folder,weights)
                    if not prompt.apply((75,75)):
                        raise ValueError("MobileSAM selection missed the test ring")
                editor.hide()
                from engine.smooth import trace_border
                border = trace_border(image,.03)
                if not any(p.displayed.get("fair_segments") for p in border.parts):
                    raise ValueError("Inner-border fit missing")
                export_parts(Path(folder)/"border.3dm",border,len(image)*.03,
                             source=dict(method="Synthetic",mm_per_px=.03))
                from engine.strokes import trace_shared
                shared = trace_shared(image,.03,baseline=parts)
                for extension in ("dxf", "svg", "3dm"):
                    export_parts(Path(folder)/("shared."+extension),shared,len(image)*.03,source=dict(method="Synthetic",mm_per_px=.03))
                    export_parts(Path(folder)/("parts."+extension),parts,len(image)*.03,source=dict(method="Synthetic",mm_per_px=.03))
                    export(Path(folder) / ("sample." + extension), window.view.loops,
                           len(window.rgb)*window.scale, window.params,source=window.scale_source)
        except Exception:
            import traceback
            Path("smoke-error.log").write_text(traceback.format_exc(), encoding="utf-8")
            sys.exit(3)
        sys.exit(0)
    window.show()
    sys.exit(app.exec())

