"""仅用文字分镜和 JSON 检查审阅页参数与模板。"""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from notetofilm_cli.cli import main
from notetofilm_cli.io import atomic_json
from notetofilm_cli.project import init_project


class PreviewTextTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = init_project(self.root / "project")
        self.project.put_storyboard([{"id": "a", "title": "A & B", "narration": "<__META__>"}])

    def preview(self, *args, code=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main(["preview", str(self.project.root), *args])
        self.assertEqual(status, code, err.getvalue())
        self.assertFalse(out.getvalue() if code else err.getvalue())
        return json.loads(err.getvalue() if code else out.getvalue())

    def test_render_id_and_video_are_explicit_choices(self):
        timeline = "renders/r_text/timeline.json"
        atomic_json(self.project.root / timeline, {"scenes": [{"id": "a", "start_seconds": 1, "end_seconds": 2}]})
        with self.project.transaction() as state:
            state["renders"]["r_text"] = {"timeline_path": timeline, "rendered": False}
        self.assertIsNone(self.preview()["scenes"][0]["start_seconds"])
        self.assertEqual(self.preview("--render", "r_text")["scenes"][0]["start_seconds"], 1)
        self.assertEqual(self.preview("--render", "unknown", code=2)["error"]["code"], "preview_render_missing")

        invalid = (("--render", ""), ("--render=",), ("--render", " \t\u3000"),
                   ("--render", "", "--video", "absent"), ("--video", "", "--render", "r_text"),
                   ("--video", "absent", "--render", "r_text"))
        for index, args in enumerate(invalid):
            with self.subTest(args=args):
                output = self.root / f"review-{index}"
                error = self.preview(*args, "--output", str(output), code=2)["error"]
                self.assertEqual(error["code"], "preview_parameters")
                self.assertIn("--render", error["message"])
                self.assertFalse(output.exists())

    def test_project_title_is_not_a_second_template(self):
        markers = "__TITLE__ __META__ __PLAYER__ __CARDS__"
        atomic_json(self.project.root / "project.json", {**self.project.document, "title": f"<初剪> & {markers}"})
        result = self.preview()
        page = Path(result["page"]).read_text(encoding="utf-8")
        for tag in ("title", "h1"):
            self.assertIn(f"<{tag}>&lt;初剪&gt; &amp; {markers}</{tag}>", page)
        self.assertEqual(page.count("<button"), result["scene_count"])
        self.assertEqual(page.count("1 幕 · 分镜预览"), 1)
        self.assertIn("A &amp; B", page)
        self.assertIn("&lt;__META__&gt;", page)
