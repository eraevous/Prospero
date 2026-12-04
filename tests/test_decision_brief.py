"""Check that an optional presentation profile preserves evidence and text."""
import importlib.util
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1] / "experiments/presentation/decision_brief"
spec = importlib.util.spec_from_file_location("brief_style", ROOT / "style.py")
style = importlib.util.module_from_spec(spec)
spec.loader.exec_module(style)


class DecisionBriefTests(unittest.TestCase):
    def test_both_outputs_share_colors_and_print_spans(self):
        css = style.web_css()
        for color in style.COLORS.values():
            self.assertIn(color, css)
        canvas = Mock()
        style.draw_change(canvas, 100, 25, 40, -0.5)
        canvas.rect.assert_called_once_with(80, 22.2, 20, 5.6, stroke=1, fill=1)
        canvas.reset_mock()
        style.draw_change(canvas, 100, 25, 40, 0.25, conditional=True)
        canvas.rect.assert_called_once_with(100, 22.2, 10, 5.6, stroke=1, fill=0)
        with self.assertRaises(ValueError):
            style.draw_change(canvas, 10, 10, 10, 2)

    @unittest.skipUnless(shutil.which("node"), "Node runs the optional interactive renderer")
    def test_web_preserves_missing_zero_and_conditional_status(self):
        js = """
        const assert=require('node:assert/strict');require(process.argv[1]);
        const render=rows=>ProsperoBrief.comparison(rows,{caption:'Pairs',before:'A',after:'B',change:'Change'});
        const out=render([{label:'A & B',before:10,after:5},
          {label:'If open',before:0,after:2,conditional:true},{label:'Missing',before:null,after:5}]);
        assert.match(out,/A &amp; B/); assert.match(out,/−5/);assert.match(out,/conditional" data-span="0.4"/);
        assert.match(out,/<strong>—<\\/strong>/);assert.match(render([{label:'Even',before:0,after:0}]),/<strong>0<\\/strong>/);
        """
        subprocess.run(["node", "-e", js, str(ROOT / "comparison.js")], check=True)
