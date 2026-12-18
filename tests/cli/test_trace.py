"""用本地合成快照检查历史版本定位，不调用生成服务。"""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
import wave

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runtime"))
from notetofilm_local.cli import main
from notetofilm_local.errors import NTFError
from notetofilm_local.io import atomic_json, read_json
from notetofilm_local.project import Project, init_project
from notetofilm_local.runner import compose_project
from notetofilm_local.trace import trace_project


class TraceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "film"
        self.project = init_project(self.root)
        self.project.put_storyboard({"scenes": [{"id": "a", "source_scene": "original"}]})
        (self.root / "work/request.json").write_text('{"private": "do not include"}')
        for name in ("red", "green"):
            path = self.root / f"assets/{name}.png"
            Image.new("RGB", (32, 32), name).save(path)
            self.project.register_file(path, "image", {"type": "generation", "request_path": "work/request.json"},
                                       asset_id=name)
        self.project.select("lead", "red")
        self.manifest = {
            "output": {"fps": 10},
            "scenes": [
                {"id": "a", "visuals": [{"selection": "lead", "duration_seconds": 1},
                                        {"asset_id": "green", "duration_seconds": 1}],
                 "text_overlays": [{"text": "first", "end_seconds": 1}]},
                {"id": "b", "duration_seconds": 1, "visuals": [{"asset_id": "red"}],
                 "transition": {"type": "fade", "duration_seconds": .3}},
            ],
        }
        self.file = self.root / "edit/cut.json"
        atomic_json(self.file, self.manifest)
        record = compose_project(self.project, self.manifest, render=False, manifest_path=self.file)
        self.rid = record["id"]
        self.timeline = self.root / record["timeline_path"]
        self.inputs = self.timeline.with_name("inputs.json")

    def trace(self, **kwargs):
        return trace_project(self.project, render_id=self.rid, **kwargs)

    def test_history_survives_move_reselection_and_rewrite_without_writes(self):
        self.project.select("lead", "green")
        self.project.put_storyboard({"scenes": [{"id": "a", "source_scene": "changed"}]})
        self.root = self.root.rename(self.root.with_name("moved"))
        self.project = Project(self.root)
        def inventory():
            return {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in self.root.rglob("*")}

        before = inventory()
        version, = trace_project(self.project)["renders"]
        self.assertFalse(version["rendered"])
        self.assertIsNone(version["video"])
        overview = self.trace()
        self.assertEqual(overview["edit_manifest"], {"path": "edit/cut.json", "exists": True})
        self.assertEqual([s["id"] for s in overview["scenes"]], ["a", "b"])
        self.assertNotIn("visuals", overview["scenes"][0])
        result = self.trace(scene_id="a")
        scene, = result["scenes"]
        self.assertEqual(scene["source_scene"], "original")
        self.assertEqual([v["asset_id"] for v in scene["visuals"]], ["red", "green"])
        self.assertEqual(scene["visuals"][0]["source"]["request_path"], {"path": "work/request.json", "exists": True})
        self.assertNotIn("do not include", json.dumps(result))
        self.assertEqual(before, inventory())

    def test_exact_cut_overlapping_windows_and_overlays(self):
        first, = self.trace(at=0)["scenes"]
        self.assertEqual(first["text_overlays"][0]["text"], "first")
        self.assertEqual(first["visuals"][0]["asset_id"], "red")
        cut, = self.trace(at=1)["scenes"]
        self.assertEqual([v["asset_id"] for v in cut["visuals"]], ["green"])
        self.assertEqual(cut["text_overlays"], [])
        both = self.trace(at=1.7)["scenes"]
        self.assertEqual([s["id"] for s in both], ["a", "b"])
        self.assertEqual(both[1]["visuals"][0]["start_seconds"], 1.7)
        self.assertEqual([s["id"] for s in self.trace(at=2)["scenes"]], ["b"])

    def test_decimal_cut_and_background_layers(self):
        with wave.open(str(self.root / "assets/sound.wav"), "wb") as wav:
            wav.setparams((1, 2, 8000, 0, "NONE", ""))
            wav.writeframes(bytes(16000))
        manifest = {"output": {"fps": 10}, "scenes": [
            {"id": name, "duration_seconds": seconds, "visuals": [{"asset_id": "red"}]}
            for name, seconds in (("intro", .1), ("first", .2), ("second", .4))],
            "background_audio": [{"path": "assets/sound.wav", "duration_seconds": .3},
                                 {"path": "assets/sound.wav", "start_seconds": .3}]}
        self.rid = compose_project(self.project, manifest, render=False)["id"]
        result = self.trace(at=.3)
        self.assertEqual([s["id"] for s in result["scenes"]], ["second"])
        self.assertEqual([a["start_seconds"] for a in result["background_audio"]], [.3])
        self.assertEqual([a["start_seconds"] for a in self.trace(scene_id="first")["background_audio"]], [0])

    def test_path_only_input_uses_unique_registered_digest_without_inventing_historical_id(self):
        self.manifest["scenes"][0]["visuals"][0] = {"path": "assets/red.png", "duration_seconds": 1}
        self.rid = compose_project(self.project, self.manifest, render=False)["id"]
        visual = self.trace(at=0)["scenes"][0]["visuals"][0]
        self.assertNotIn("asset_id", visual)
        self.assertEqual(visual["source"]["matched_asset_id"], "red")
        self.project.register_file(self.root / "assets/red.png", "image", asset_id="another")
        self.assertNotIn("source", self.trace(at=0)["scenes"][0]["visuals"][0])

    def test_missing_sources_and_old_snapshots_never_fall_back_to_current_selection(self):
        self.project.select("lead", "green")
        (self.root / "assets/red.png").unlink()
        self.file.unlink()
        result = self.trace(at=.5)
        self.assertFalse(result["edit_manifest"]["exists"])
        self.assertFalse(result["scenes"][0]["visuals"][0]["exists"])
        self.inputs.unlink()
        partial = self.trace(at=.5)
        self.assertFalse(partial["inputs"]["exists"])
        self.assertNotIn("visuals", partial["scenes"][0])
        self.timeline.unlink()
        self.assertFalse(trace_project(self.project)["renders"][0]["timeline"]["exists"])
        with self.assertRaises(NTFError) as caught:
            self.trace()
        self.assertEqual(caught.exception.code, "trace_timeline_missing")

    def test_external_manifest_and_legacy_snapshot(self):
        external = self.root.parent / "external.json"
        self.file.rename(external)
        record = compose_project(self.project, self.manifest, render=False, manifest_path=external)
        path = (self.root / record["timeline_path"]).with_name("inputs.json")
        self.assertNotIn(str(external), path.read_text())
        self.assertNotIn("manifest_path", read_json(path))
        result = trace_project(self.project, render_id=record["id"], at=.5)
        self.assertNotIn("edit_manifest", result)
        self.assertEqual(result["scenes"][0]["visuals"][0]["asset_id"], "red")

    def test_mismatched_or_escaped_inputs(self):
        for name, code in (("assets/green.png", "trace_mismatch"), ("../escape.png", "outside_project")):
            with self.subTest(name=name):
                snapshot = read_json(self.inputs)
                snapshot["manifest"]["scenes"][0]["visuals"][0]["path"] = name
                atomic_json(self.inputs, snapshot)
                with self.assertRaises(NTFError) as caught:
                    self.trace(at=.5)
                self.assertEqual(caught.exception.code, code)

    def test_substituted_timeline_cannot_reassign_a_scene(self):
        timeline = read_json(self.timeline)
        timeline["scenes"][1]["start_seconds"] = 1.5
        atomic_json(self.timeline, timeline)
        with self.assertRaises(NTFError) as caught:
            self.trace(at=1.6)
        self.assertEqual(caught.exception.code, "trace_mismatch")

    def test_invalid_cli_focus_is_diagnosed(self):
        for args, code in ((["--at", "0"], "trace_parameters"),
                           (["--render", "missing"], "trace_render_missing"),
                           (["--render", self.rid, "--scene", "missing"], "trace_no_match"),
                           (["--render", self.rid, "--at", "nan"], "trace_parameters"),
                           (["--render", self.rid, "--at", "2.7"], "trace_no_match")):
            with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()) as error:
                self.assertEqual(main(["trace", str(self.root), *args]), 2)
                self.assertEqual(json.loads(error.getvalue())["error"]["code"], code)
