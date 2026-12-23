import runpy
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from engine.deepsketch import read_strokes


SVG = '''<?xml version="1.0" encoding="utf-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="48" height="32" viewBox="0 0 48 32">
<defs/><path fill="none" stroke="#000000" d="M 1,2 L 4.5,6 L 48,32"/>
<path fill="none" d="M0 0 L2e1 4"/></svg>'''


class DeepSketchTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/"input_final.svg"
        self.path.write_text(SVG, encoding="utf-8")

    def test_crop_is_not_stretched_or_closed(self):
        self.assertEqual(read_strokes(self.path, 31, 18),
                         [[(.5, 1), (2.25, 3), (24, 16)], [(0, 0), (10, 2)]])

    def test_reject_whole_overlay(self):
        for invalid in [SVG.replace("48 32", "62 36"), SVG.replace("<svg", '<svg transform="scale(2)"'),
                        SVG.replace("L2e1", "L49"), SVG.replace("L2e1", "L1e999"),
                        SVG.replace("L2e1 4", "C1 2 3 4 5 6"), SVG.replace("L2e1", "l2e1"),
                        SVG.replace("<defs/>", "<script/>"), '<!DOCTYPE svg>'+SVG,
                        SVG.split("<defs/>")[0]+"</svg>", "<svg", " "*(8*1024*1024+1)]:
            with self.subTest(svg=invalid[:200]):
                self.path.write_text(invalid, encoding="utf-8")
                with self.assertRaises(ValueError):
                    read_strokes(self.path, 31, 18)

    def test_review_load_cancel_and_failed_replacement(self):
        # Run the actual review callbacks with no Qt or model dependencies.
        modules = {name: MagicMock() for name in (
            "PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets", "engine.assistance",
            "engine.local_ai", "engine.parts", "engine.ink", "guided_canvas")}
        with patch.dict(sys.modules, modules):
            review = runpy.run_path(str(Path(__file__).resolve().parents[1]/"guided_review.py"))
        host = MagicMock()
        host.canvas.sheet.width.return_value = 31
        host.canvas.sheet.height.return_value = 18
        pick = review["QFileDialog"].getOpenFileName
        pick.side_effect = [(str(self.path), ""), ("", ""), (str(self.path), ""), (str(self.path), "")]
        load = review["Review"].load_deepsketch
        load(host)
        preview = host.canvas.deepsketch
        self.assertEqual(preview, read_strokes(self.path, 31, 18))
        load(host)
        self.path.write_text("<svg/>", encoding="utf-8")
        load(host)
        self.path.unlink()
        load(host)
        self.assertIs(host.canvas.deepsketch, preview)
        host.toggle_layer.assert_called_once_with(review["DEEPSKETCH_LAYER"], True)
        self.assertEqual(review["QMessageBox"].warning.call_count, 2)
        self.assertEqual(host.history.mock_calls, [])

    def test_canvas_preview_is_optional_and_cleared_on_image_change(self):
        modules = {name: MagicMock() for name in (
            "PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets")}
        modules["PySide6.QtWidgets"].QGraphicsView = object
        with patch.dict(sys.modules, modules):
            canvas = runpy.run_path(str(Path(__file__).resolve().parents[1]/"guided_canvas.py"))
        view = MagicMock()
        view.host.step = 3
        view.marks = []
        view.layers = {"Image": True, "Parts": False, "Facet lines": False}
        view.deepsketch = read_strokes(self.path, 31, 18)
        draw = canvas["Canvas"].draw
        draw(view)
        view.line.assert_not_called()
        key = canvas["DEEPSKETCH_LAYER"]
        view.layers[key] = True
        draw(view)
        self.assertEqual([call.args[0] for call in view.line.call_args_list], view.deepsketch)
        view.line.return_value.setData.assert_not_called()
        rgb = MagicMock()
        rgb.shape = (18, 31, 3)
        canvas["Canvas"].image(view, rgb)
        self.assertNotIn(key, view.layers)
        self.assertEqual(view.deepsketch, [])
