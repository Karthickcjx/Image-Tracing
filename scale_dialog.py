"""Require an explicit decision at every export without scale evidence."""
from pathlib import Path
from PySide6.QtWidgets import QFileDialog,QMessageBox
from engine.scale import authorize


def destination(parent,source,filters):
    if not source:
        box = QMessageBox(parent)
        box.setWindowTitle("Scale required")
        box.setText("To set a known distance, cancel and use Scale on the main image. "
                    "Export unscaled only for visual review.")
        cancel = box.addButton(QMessageBox.Cancel)
        proceed = box.addButton("Export unscaled",QMessageBox.AcceptRole)
        box.setDefaultButton(cancel)
        box.exec()
        if box.clickedButton()!=proceed:
            return None
        if QMessageBox.question(parent,"Confirm unscaled export",
                "This file has arbitrary units and must not be used for manufacturing. "
                "Save with the _UNSCALED warning?",QMessageBox.Yes|QMessageBox.No,
                QMessageBox.No)!=QMessageBox.Yes:
            return None
        source = dict(method="Unscaled",acknowledged=True)
    name,kind = QFileDialog.getSaveFileName(parent,"Export CAD","",filters)
    if not name:
        return None
    if not Path(name).suffix:
        name += kind.split("*")[1][:-1]
    path,_ = authorize(name,source)
    if path.exists() and QMessageBox.question(parent,"Replace existing export?",
            f"Replace {path.name} and its report?",QMessageBox.Yes|QMessageBox.No,
            QMessageBox.No)!=QMessageBox.Yes:
        return None
    return path,source
