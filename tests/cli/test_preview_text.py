"""仅用文字分镜和 JSON 检查审阅页参数、历史版本与模板。"""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from notetofilm_cli.cli import main
from notetofilm_cli.io import atomic_json, file_digest, read_json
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

    def register_history(self, visuals=None, *, order="ba", board=None):
        folder = self.project.root / "renders/r_old"
        timeline, inputs = folder / "timeline.json", folder / "inputs.json"
        windows = [{"id": sid, "start_seconds": i, "end_seconds": i + 1} for i, sid in enumerate(order)]
        atomic_json(timeline, {"scenes": windows})
        atomic_json(inputs, {
            "project": {"title": "初稿 & __CARDS__"},
            "manifest": {"scenes": [{"id": sid, "visuals": visuals or []} for sid in order]},
            "storyboard": {"scenes": board if board is not None else [
                {"id": "a", "title": "甲", "narration": "原旁白"},
                {"id": "b", "title": "乙"},
            ]},
        })
        with self.project.transaction() as state:
            state["renders"]["r_old"] = {
                "timeline_path": "renders/r_old/timeline.json", "scenes": windows, "rendered": False,
                "artifact_sha256": {f"renders/r_old/{p.name}": file_digest(p) for p in (timeline, inputs)},
            }
        return folder

    def test_render_uses_its_own_order_text_and_windows_without_current_board(self):
        self.register_history()
        self.project.put_storyboard([{"id": s, "title": "新稿", "narration": "新旁白"} for s in "abc"])
        original = self.project.state
        result = self.preview("--render", "r_old")
        self.assertEqual([(s["scene_id"], s["start_seconds"], s["end_seconds"], s["title"], s["narration"])
                          for s in result["scenes"]], [("b", 0, 1, "乙", ""), ("a", 1, 2, "甲", "原旁白")])
        page = Path(result["page"]).read_text(encoding="utf-8")
        self.assertIn("初稿 &amp; __CARDS__", page)
        self.assertNotIn("新稿", page)
        self.assertEqual(read_json(Path(result["directory"]) / "review-data.json")["scenes"], result["scenes"])
        (self.project.root / "storyboard.json").rename(self.root / "current.json")
        (self.project.root / "workflow.json").write_text("{", encoding="utf-8")
        self.assertEqual(self.preview("--render", "r_old")["scenes"], result["scenes"])
        self.assertEqual(self.project.state, original)

    def test_duplicate_snapshot_ids_omit_only_ambiguous_board_fields(self):
        left = {"id": "a", "title": "左稿", "narration": "甲", "review": {"crop": "left"}}
        right = {"id": "a", "title": "右稿", "narration": "乙", "review": {"crop": "right"}}
        unique = {"id": "b", "title": "唯一稿", "narration": "保留"}
        for order, duplicates in (("ba", [left, right]), ("ba", [right, left]),
                                  ("bac", [left, dict(left, id="c"), right, dict(right, id="c"), left])):
            with self.subTest(order=order, first=duplicates[0]["title"]):
                self.register_history([{"sha256": "a" * 64}], order=order, board=[*duplicates, unique])
                result = self.preview("--render", "r_old")
                self.assertEqual([(s["scene_id"], s["title"], s["narration"]) for s in result["scenes"]],
                                 [("b", "唯一稿", "保留")] + [(sid, sid, "") for sid in order[1:]])
                # 清单中的同源素材仍归为一组，重复分镜的左右裁切都不应参与分组。
                self.assertEqual(result["reused_source_groups"], [list(order)])

    def test_preplan_keeps_saved_source_groups_without_resolving_current_slots(self):
        self.register_history([{"path": "assets/prior.txt", "sha256": "0" * 64}])
        (self.project.root / "assets/prior.txt").write_text("已替换", encoding="utf-8")
        self.project.put_storyboard([{"id": "a", "visuals": [{"selection": "current"}]}])
        result = self.preview("--render", "r_old")
        self.assertEqual(result["reused_source_groups"], [["b", "a"]])
        self.assertEqual([s["thumbnail"] for s in result["scenes"]], [None, None])

    def test_unverified_snapshot_never_supplies_text_or_falls_back_to_current(self):
        for case in ("modified", "no_digest", "wrong_order", "missing"):
            with self.subTest(case=case):
                path = self.register_history() / "inputs.json"
                snapshot = read_json(path)
                if case == "modified":
                    snapshot["storyboard"]["scenes"][0]["title"] = "替换稿"
                    atomic_json(path, snapshot)
                elif case == "no_digest":
                    with self.project.transaction() as state:
                        del state["renders"]["r_old"]["artifact_sha256"]
                elif case == "wrong_order":
                    snapshot["manifest"]["scenes"].reverse()
                    atomic_json(path, snapshot)
                    with self.project.transaction() as state:
                        state["renders"]["r_old"]["artifact_sha256"]["renders/r_old/inputs.json"] = file_digest(path)
                elif case == "missing":
                    path.rename(self.root / "prior.json")
                result = self.preview("--render", "r_old")
                self.assertEqual([(s["title"], s["narration"]) for s in result["scenes"]], [("b", ""), ("a", "")])
                self.assertIn("<h1>视频项目</h1>", Path(result["page"]).read_text(encoding="utf-8"))

    def test_render_rejects_replaced_timeline_before_export(self):
        path = self.register_history() / "timeline.json"
        atomic_json(path, {**read_json(path), "duration_seconds": 3})
        output = self.root / "review"
        error = self.preview("--render", "r_old", "--output", str(output), code=2)["error"]
        self.assertEqual(error["code"], "preview_timeline_mismatch")
        self.assertFalse(output.exists())
