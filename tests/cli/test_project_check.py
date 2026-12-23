"""验证检查时不会刷新工作流、写状态或登记预排。"""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from notetofilm_cli.cli import main
from notetofilm_cli.errors import NTFError
from notetofilm_cli.io import atomic_json
from notetofilm_cli.project import init_project
from notetofilm_cli.runner import compose_project
from notetofilm_cli.workflow import make_plan, save_plan


class ProjectCheckTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = init_project(self.root)
        self.still = self.root / "assets/card.png"
        Image.new("RGB", (32, 32), "green").save(self.still)
        self.project.register_file(self.still, "image", asset_id="card", selection_slot="lead")
        self.manifest = {"output": {"width": 320, "height": 180}, "scenes": [
            {"id": "a", "duration_seconds": 2, "visuals": [{"selection": "lead"}]}]}
        self.file = self.root / "edit.json"

    def inventory(self):
        return {p: (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                for p in self.root.rglob("*")}

    def check(self, manifest=None, *, passed=True):
        args = ["check", str(self.root)]
        if manifest is not None:
            atomic_json(self.file, manifest)
            args.extend(["--manifest", str(self.file)])
        before = self.inventory()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            status = main(args)
        self.assertEqual(self.inventory(), before)
        report = json.loads(out.getvalue())
        self.assertEqual(status, 0 if passed else 2, report)
        self.assertIs(report["verification"]["passed"], passed, report)
        return report

    def test_checks_without_creating_a_render_or_lock(self):
        (self.root / ".ntf.lock").unlink()
        self.manifest["scenes"][0]["editor_notes"] = {"layout": "custom"}
        result = self.check(self.manifest)
        self.assertEqual(result["manifest"]["duration_seconds"], 2)
        self.assertEqual(result["issues"], [])
        self.assertEqual(self.project.state["renders"], {})

    def test_typo_does_not_fall_back_to_default_width(self):
        self.manifest["output"] = {"widht": 320, "height": 180}
        with self.assertRaises(NTFError) as exc:
            compose_project(self.project, self.manifest, render=False)
        self.assertEqual(exc.exception.code, "unknown_field")
        self.assertEqual(exc.exception.details["suggested"], "width")
        self.assertFalse(self.project.state["renders"])
        self.manifest["output"].update(height=11, fps=False)
        report = self.check(self.manifest, passed=False)
        self.assertTrue({"output.widht", "output.height", "output.fps"} <= {i["path"] for i in report["issues"]})

    def test_changed_and_missing_assets_and_dangling_selection(self):
        record = compose_project(self.project, self.manifest, render=False)
        self.check()
        Image.new("RGB", (32, 32), "red").save(self.still)
        (self.root / record["timeline_path"]).unlink()
        with self.project.transaction() as state:
            state["assets"]["gone"] = dict(state["assets"]["card"], id="gone", path="missing.png")
            state["selection"]["alternate"] = ["card", "invalid"]
        report = self.check(passed=False)
        self.assertTrue({"asset_modified", "missing_asset", "unknown_asset", "missing_render_file"}
                        <= {i["code"] for i in report["issues"]})

    def test_subtitle_errors_and_overlaps(self):
        path = self.root / "captions.srt"
        self.manifest["scenes"][0]["subtitles_path"] = path.name
        path.write_text("1\n00:00:00,000 --> \nHello\n")
        with self.assertRaises(NTFError) as exc:
            compose_project(self.project, self.manifest, render=False)
        self.assertEqual(exc.exception.code, "subtitle_invalid")
        self.assertEqual(exc.exception.details["line"], 2)
        path.write_text("1\n00:00:00,000 --> 00:00:01,000\nA\n\n2\n00:00:00,900 --> 00:00:01,200\nB\n")
        report = self.check(self.manifest)
        warning, = report["issues"]
        self.assertEqual((warning["severity"], warning["code"]), ("warning", "subtitle_overlap"))
        self.assertAlmostEqual(warning["details"]["start_seconds"], .9)
        self.assertAlmostEqual(warning["details"]["end_seconds"], 1.0)
        result = compose_project(self.project, self.manifest, render=False)
        self.assertEqual(result["warnings"][0]["code"], "subtitle_overlap")

    def test_fresh_plan_can_wait_for_generated_slots_and_detect_stale_settings(self):
        self.project.put_storyboard([{"id": "a", "narration": "Hello", "visual_prompt": "A green card"}])
        save_plan(self.project, make_plan(self.project))
        report = self.check()
        self.assertEqual({entry["selection"] for entry in report["pending"]}, {"a.audio", "a.image"})
        document = self.project.document
        document["output"]["width"] = 320
        atomic_json(self.root / "project.json", document)
        self.assertIn("stale_plan", {i["code"] for i in self.check(passed=False)["issues"]})

    def test_multiple_invalid_documents_are_reported_together(self):
        (self.root / "project.json").write_text('{\n"output":\n}')
        atomic_json(self.root / "workflow.json", {"schema_version": 1, "actions": [{"id": "x", "kind": []}]})
        atomic_json(self.root / "storyboard.json", {"schema_version": 1, "scenes": [{"id": "a"}, {"id": "a"}]})
        with self.project.transaction() as state:
            state["selection"] = []
            state["actions"]["bad"] = {"current_attempt": "not-here"}
        issues = self.check(passed=False)["issues"]
        self.assertEqual({i["code"] for i in issues},
                         {"invalid_json", "action_kind", "duplicate_scene", "state_format", "missing_reference"})
        self.assertEqual(next(i for i in issues if i["code"] == "invalid_json")["details"]["line"], 3)

    def test_bad_references_and_project_escape_report_exact_locations(self):
        self.manifest["scenes"][0]["visuals"] = [
            {"asset_id": "missing"}, {"selection": "unbound"}, {"path": "../outside.png"},
            {"storyboard_ref": {"scene_id": "gone", "field": "visuals"}}]
        issues = self.check(self.manifest, passed=False)["issues"]
        self.assertEqual([i["code"] for i in issues],
                         ["unknown_asset", "missing_input", "outside_project", "missing_input"])
        self.assertEqual(issues[1]["path"], "scenes[0].visuals[1].selection")

    def test_manifest_reuses_composition_rules_and_disabled_subtitles(self):
        scene = self.manifest["scenes"][0]
        scene.update(subtitles=False, subtitles_path="disabled.srt", transition="cut")
        self.check(self.manifest)
        scene["duration_seconds"] = -1
        report = self.check(self.manifest, passed=False)
        self.assertEqual(report["issues"][0]["code"], "compose_invalid")
        self.assertIsNone(report["manifest"])

    def test_overlaps_use_the_same_track_and_real_timeline(self):
        (self.root / "voice.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nA\n")
        scene = self.manifest["scenes"][0]
        scene.update(subtitles_path="voice.srt", native_subtitles_path="voice.srt")
        self.assertFalse(self.check(self.manifest)["issues"])
        (self.root / "voice.srt").write_text("WEBVTT\n\n00:00.000 --> 00:00.900\nA\n\n00:00.900 -->\nB\n")
        issue, = self.check(self.manifest, passed=False)["issues"]
        self.assertEqual((issue["code"], issue["details"]["cue"], issue["details"]["line"]),
                         ("subtitle_invalid", 2, 6))

    def test_old_render_without_snapshot_and_mismatched_timeline(self):
        record = compose_project(self.project, self.manifest, render=False)
        path = self.project.path(record["timeline_path"])
        path.with_name("inputs.json").unlink()
        self.assertEqual(self.check()["issues"][0]["code"], "missing_snapshot")
        timeline = json.loads(path.read_text())
        timeline["scenes"][0]["id"] = "other"
        atomic_json(path, timeline)
        self.assertIn("trace_mismatch", {i["code"] for i in self.check(passed=False)["issues"]})

    def test_check_safely_reports_invalid_references_and_unrelated_extensions(self):
        self.manifest["output"]["x_review_color"] = "green"
        self.check(self.manifest)
        for bad in ({"selection": []}, {"asset_id": {}}, {"storyboard_ref": "scene"}, {"path": 0}):
            with self.subTest(bad=bad):
                self.manifest["scenes"][0]["visuals"] = [bad]
                self.assertTrue(self.check(self.manifest, passed=False)["issues"])

    def test_project_settings_and_scene_ranges_can_fail_together(self):
        doc = self.project.document
        doc.update(defaults=[], output="landscape")
        atomic_json(self.root / "project.json", doc)
        self.project.put_storyboard([{"id": "a", "duration_seconds": 0, "native_volume": False}])
        report = self.check(passed=False)
        self.assertEqual({i["path"] for i in report["issues"]},
                         {"defaults", "output", "scenes[0].duration_seconds", "scenes[0].native_volume"})

    def test_null_tail_matches_omitted_tail_in_storyboard_and_manifest(self):
        scene = {"id": "a", "audio_policy": "silent",
                 "visuals": [{"selection": "lead", "duration_seconds": 1, "hold": True}]}
        for values, duration in (({}, 1), ({"tail_seconds": None}, 1), ({"tail_seconds": .5}, 1.5)):
            with self.subTest(values=values):
                self.project.put_storyboard([{**scene, **values}])
                plan = make_plan(self.project)
                save_plan(self.project, plan)
                self.assertTrue(self.check()["verification"]["passed"])
                manifest = plan["actions"][-1]["request"]["manifest"]
                result = compose_project(self.project, manifest, render=False)
                self.assertEqual(result["duration_seconds"], duration)
                self.assertEqual(self.check({"scenes": [{**scene, **values}]})["manifest"]["duration_seconds"], duration)
        for invalid in (-1, False, ""):
            self.project.put_storyboard([{**scene, "tail_seconds": invalid}])
            self.assertIn("scenes[0].tail_seconds", {i["path"] for i in self.check(passed=False)["issues"]})

    def test_manifest_resolves_storyboard_values_before_timing(self):
        self.project.put_storyboard([{"id": "a", "canvas_width": 640}])
        self.manifest["output"]["width"] = {"storyboard_ref": {"scene_id": "a", "field": "canvas_width"}}
        self.manifest["scenes"][0]["subtitles_path"] = None
        self.assertEqual(self.check(self.manifest)["manifest"]["duration_seconds"], 2)
        self.project.put_storyboard([{"id": "a", "canvas_width": 641}])
        self.assertEqual(self.check(self.manifest, passed=False)["issues"][0]["code"], "compose_invalid")
