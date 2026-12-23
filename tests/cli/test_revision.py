"""用合成素材核对返修范围、片段复用和移交检查。"""
from __future__ import annotations

import contextlib
import io
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import wave

from PIL import Image

from notetofilm_cli.cli import main
from notetofilm_cli.io import atomic_json, digest, read_json
from notetofilm_cli.project import init_project
from notetofilm_cli.runner import compose_project, run
from notetofilm_cli.workflow import action_request, make_plan, save_plan


class RevisionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "film"
        self.project = init_project(self.root)
        for color in ("green", "blue", "red"):
            Image.new("RGB", (48, 32), color).save(self.root / f"{color}.png")
        for i in (1, 2):
            with wave.open(str(self.root / f"tone{i}.wav"), "wb") as audio:
                audio.setparams((1, 2, 16000, 0, "NONE", ""))
                audio.writeframes(b"".join(struct.pack("<h", int(12000 * math.sin(i * n / 8))) for n in range(4800)))
        self.subtitle = self.root / "words.srt"
        self.caption("first")
        self.manifest = {"output": {"width": 96, "height": 64, "fps": 10},
                         "scenes": [{"id": sid, "duration_seconds": .6, "visuals": [{"path": color + ".png"}]}
                                    for sid, color in zip(("a", "b", "c"), ("red", "green", "blue"))]}
        self.scenes = self.manifest["scenes"]
        self.scenes[-1].update(audio={"path": "tone1.wav"}, subtitles_path="words.srt")
        self.edit = self.root / "edit.json"
        atomic_json(self.edit, self.manifest)

    def caption(self, text):
        self.subtitle.write_text(f"1\n00:00:00,000 --> 00:00:00,200\n{text}\n", encoding="utf-8")

    def compose(self, *, render=False, reuse_from=None, stems=False):
        atomic_json(self.edit, self.manifest)
        return compose_project(self.project, self.manifest, render=render, reuse_from=reuse_from,
                               manifest_path=self.edit, stems=stems)

    def inventory(self):
        return {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in self.root.rglob("*")}

    def cli(self, name, *args, code=0, readonly=True):
        before = self.inventory()
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            actual = main([name, str(self.root), *map(str, args)])
        if readonly:
            self.assertEqual(before, self.inventory())
        self.assertEqual(actual, code, stderr.getvalue() or stdout.getvalue())
        return json.loads(stdout.getvalue() or stderr.getvalue())

    def predict(self, base, *args):
        atomic_json(self.edit, self.manifest)
        return self.cli("diff", "--from", base["id"], "--manifest", self.edit, *args)

    def test_diff_historical_cues_and_selection_survive_move(self):
        for name in ("red", "green"):
            self.project.register_file(self.root / f"{name}.png", asset_id=name)
        self.scenes[0]["visuals"] = [{"selection": "lead"}]
        self.project.select("lead", "red")
        first = self.compose()
        self.project.select("lead", "green")
        self.caption("second")
        second = self.compose()
        self.project.select("lead", "red")
        self.subtitle.unlink()
        self.root = self.root.rename(self.root.with_name("moved"))
        report = self.cli("diff", "--from", first["id"], "--to", second["id"], "--expect-scene", "c")
        self.assertEqual(report["unexpected_scenes"], ["a"])
        self.assertEqual([(r["id"], r["fields"]) for r in report["changed"]], [("a", ["visuals"]), ("c", ["subtitles"])])
        self.assertEqual(report["unchanged"], ["b"])
        self.assertEqual(report["changed"][1]["values"]["subtitles"]["before"][0]["text"], "first")
        self.assertTrue(report["from"]["verified_snapshot"])

    def test_storyboard_preserves_native_captions_and_tail_like_a_direct_manifest(self):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=blue:s=96x64:r=10:d=0.6",
                        "-f", "lavfi", "-i", "sine=duration=0.6", "-c:v", "libx264", "-c:a", "aac",
                        str(self.root / "clip.mp4")], check=True, timeout=30)
        document = self.project.document
        document["output"] = self.manifest["output"]
        atomic_json(self.root / "project.json", document)
        scene = {"id": "a", "audio_policy": "native", "native_subtitles_path": "words.srt", "tail_seconds": .5,
                 "visuals": [{"path": "clip.mp4", "hold": True}]}
        self.scenes[:] = [scene]
        direct = self.compose(render=True)
        self.project.put_storyboard([scene])
        plan = make_plan(self.project)
        save_plan(self.project, plan)
        result = run(self.project, action_id="film.compose")
        self.assertTrue(result["complete"], result["executed"])
        state = self.project.state
        actual = state["renders"][state["actions"]["film.compose"]["render"]]
        self.assertAlmostEqual(actual["duration_seconds"], 1.1, places=3)
        self.assertEqual(actual["duration_seconds"], direct["duration_seconds"])
        self.assertEqual((self.root / actual["native_subtitles_path"]).read_bytes(),
                         (self.root / direct["native_subtitles_path"]).read_bytes())
        self.assertEqual(self.cli("check", "--portable")["issues"], [])

        del scene["tail_seconds"], scene["native_subtitles_path"]
        self.project.put_storyboard([scene])
        resolved = action_request(self.project, plan["actions"][-1])["manifest"]["scenes"][0]
        self.assertEqual(resolved["tail_seconds"], 0)
        self.assertIsNone(resolved["native_subtitles_path"])

    def test_diff_separates_shifted_captions_and_transition_neighbors(self):
        self.scenes[2]["transition"] = {"type": "fade", "duration_seconds": .1}
        self.scenes[2]["text_overlays"] = [{"text": "fixed"}]
        base = self.compose()
        self.scenes[1]["duration_seconds"] = .8
        report = self.predict(base, "--expect-scene", "b")
        self.assertEqual([r["id"] for r in report["changed"]], ["b"])
        self.assertEqual([r["id"] for r in report["shifted"]], ["c"])
        self.assertEqual(report["unexpected_scenes"], [])
        self.assertEqual(report["review_scenes"], ["b", "c"])
        self.scenes[1]["duration_seconds"] = .6
        self.scenes[2]["audio"]["volume"] = .5
        self.assertEqual(self.predict(base)["review_scenes"], ["b", "c"])

    def test_diff_distinguishes_reorder_add_remove_and_mix(self):
        base = self.compose()
        self.scenes[:] = [self.scenes[1], self.scenes[0], {"id": "new", "visuals": [{"path": "blue.png"}],
                                                        "duration_seconds": .7}]
        self.manifest["background_audio"] = {"path": "tone1.wav", "loop": True}
        self.manifest["output"]["audio_loudness_lufs"] = -16
        report = self.predict(base)
        self.assertEqual(report["added"], ["new"])
        self.assertEqual(report["removed"], ["c"])
        self.assertEqual(report["reordered"], ["b", "a"])
        self.assertEqual(report["global_changes"], ["background_audio", "output.audio_loudness_lufs"])
        self.assertEqual(report["changed"], [])
        self.scenes.insert(0, self.scenes.pop())
        self.scenes.reverse()
        self.assertFalse(self.predict(base)["reordered"])

    def test_diff_missing_modified_and_unverified_snapshots(self):
        base = self.compose()
        file = (self.root / base["timeline_path"]).with_name("inputs.json")
        snapshot = read_json(file)
        snapshot["manifest"]["scenes"][0]["visuals"][0]["sha256"] = "bad"
        atomic_json(file, snapshot)
        args = ("diff", "--from", base["id"], "--to", base["id"])
        self.assertEqual(self.cli(*args, code=2)["error"]["code"], "diff_modified")
        with self.project.transaction() as state:
            state["renders"][base["id"]].pop("artifact_sha256")
        self.assertFalse(self.cli(*args)["from"]["verified_snapshot"])
        self.assertEqual(self.cli(*args, "--expect-scene", "other", code=2)["error"]["code"], "diff_scene_missing")
        file.unlink()
        self.assertEqual(self.cli(*args, code=2)["error"]["code"], "diff_snapshot_missing")

    def test_render_reuses_two_scenes_and_third_picture_and_matches_fresh_encode(self):
        self.scenes[1]["transition"] = {"type": "fade", "duration_seconds": .1}
        base = self.compose(render=True)
        old = self.root / "renders" / base["id"]
        before = {p: p.read_bytes() for p in old.rglob("*") if p.is_file()}
        self.scenes[2]["audio"]["path"] = "tone2.wav"
        predicted = self.predict(base, "--expect-scene", "c")
        self.assertEqual(predicted["reuse"]["scene"], ["a", "b"])
        self.assertEqual(predicted["reuse"]["picture"], ["c"])
        with patch("notetofilm_cli.compose._render_visual", side_effect=AssertionError("unexpected encoding")):
            reused = self.cli("compose", "--manifest", self.edit, "--reuse-from", base["id"], readonly=False)
        self.assertEqual(reused["reuse"], predicted["reuse"])
        fresh = self.compose(render=True)
        def decoded(record, stream):
            return subprocess.check_output(["ffmpeg", "-loglevel", "error", "-i", str(self.root / record["video_path"]),
                                            "-map", f"0:{stream}:0", "-f", "rawvideo" if stream == "v" else "s16le", "-"])
        for stream in ("v", "a"):
            self.assertEqual(decoded(reused, stream), decoded(fresh, stream))
        self.assertNotEqual(decoded(base, "a"), decoded(fresh, "a"))
        self.assertEqual(before, {p: p.read_bytes() for p in old.rglob("*") if p.is_file()})
        self.assertEqual(base["segment_cache"]["a"], reused["segment_cache"]["a"])
        self.assertEqual(base["segment_cache"]["c"]["video_path"], reused["segment_cache"]["c"]["video_path"])
        self.assertNotEqual(base["segment_cache"]["c"]["audio_path"], reused["segment_cache"]["c"]["audio_path"])
        self.assertFalse(list((old / "segments").rglob("*.mov")))

    def test_changed_geometry_or_audio_and_reordering_check_effective_keys(self):
        base = self.compose(render=True)
        self.scenes.reverse()
        self.caption("changed")
        self.assertEqual(self.predict(base)["reuse"]["scene"], ["c", "b", "a"])
        self.scenes[1]["visuals"][0]["fit"] = "cover"
        self.scenes[0]["audio"]["start_seconds"] = .1
        report = self.predict(base)["reuse"]
        self.assertEqual(report["audio"], ["b"])
        self.assertEqual(report["picture"], ["c"])
        self.manifest["output"]["fps"] = 20
        report = self.predict(base)["reuse"]
        self.assertEqual(report["rebuild"], ["c"])
        self.assertEqual(report["audio"], ["b", "a"])

    def test_native_volume_only_invalidates_sound_but_trim_and_speed_invalidate_both(self):
        subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=96x64:rate=10:duration=1",
                        "-f", "lavfi", "-i", "sine=frequency=500:duration=1", "-c:v", "libx264", "-threads", "1",
                        "-c:a", "aac", str(self.root / "source.mp4")], check=True)
        visual = {"path": "source.mp4"}
        self.scenes[:] = [{"id": "motion", "duration_seconds": .5, "visuals": [visual], "audio_policy": "native"}]
        base = self.compose(render=True)
        self.manifest["background_audio"] = {"path": "tone1.wav", "loop": True, "volume": .2}
        self.assertEqual(self.predict(base)["reuse"]["scene"], ["motion"])
        self.scenes[0]["native_volume"] = .25
        self.assertEqual(self.predict(base)["reuse"]["picture"], ["motion"])
        with patch("notetofilm_cli.compose._render_visual", side_effect=AssertionError("unexpected picture encoding")):
            revised = self.compose(render=True, reuse_from=base["id"])
        self.assertEqual(base["segment_cache"]["motion"]["video_path"], revised["segment_cache"]["motion"]["video_path"])
        self.assertNotEqual(base["segment_cache"]["motion"]["audio_path"], revised["segment_cache"]["motion"]["audio_path"])
        self.scenes[0].pop("native_volume")
        for key, value in (("trim_start", .1), ("speed", 1.5)):
            with self.subTest(key=key):
                visual[key] = value
                self.assertEqual(self.predict(base)["reuse"]["rebuild"], ["motion"])
                visual.pop(key)

    def test_cache_missing_modified_and_escaped_files_rebuild_locally(self):
        base = self.compose(render=True)
        cache = base["segment_cache"]
        (self.root / cache["a"]["video_path"]).write_bytes(b"corrupt")
        self.assertEqual(cache["a"]["audio_path"], cache["b"]["audio_path"])
        (self.root / cache["b"]["audio_path"]).unlink()
        audio = self.root / cache["c"]["audio_path"]
        outside = self.root.parent / "other.wav"
        audio.rename(outside)
        audio.symlink_to(outside)
        predicted = self.predict(base)["reuse"]
        revised = self.compose(render=True, reuse_from=base["id"])
        self.assertEqual(revised["reuse"], predicted)
        self.assertEqual(predicted["rebuild"], ["a"])
        self.assertEqual(predicted["picture"], ["b", "c"])
        self.assertEqual(self.predict(revised)["reuse"]["scene"], ["a", "b", "c"])
        self.assertTrue(audio.is_symlink())
        self.assertEqual((self.root / cache["a"]["video_path"]).read_bytes(), b"corrupt")
        self.assertTrue(self.cli("check", "--portable")["verification"]["passed"])
        with self.project.transaction() as state:
            state["renders"][base["id"]].pop("segment_cache")
        self.assertEqual(self.predict(base)["reuse"]["rebuild"], ["a", "b", "c"])

    def test_reject_invalid_scope_before_creating_a_render_or_attempt(self):
        base = self.compose()
        self.assertEqual(self.predict(base)["reuse"]["rebuild"], ["a", "b", "c"])
        args = ("compose", "--manifest", self.edit, "--reuse-from")
        self.assertEqual(self.cli(*args, "missing", code=2)["error"]["code"], "reuse_render_missing")
        self.assertEqual(self.cli(*args, base["id"], "--plan-only", code=2)["error"]["code"], "compose_parameters")
        self.assertEqual(self.cli("run", "--reuse-from", base["id"], code=2)["error"]["code"], "run_scope")

    def test_portable_checks_sources_stems_subtitles_and_history_not_cache(self):
        self.project.register_file(self.root / "green.png", source={"type": "web", "page": "edit.json"})
        base = self.compose(render=True, stems=True)
        shutil.rmtree(self.root / "renders" / base["id"] / "segments")
        self.assertEqual(self.cli("check", "--portable")["issues"], [])
        self.edit.unlink()
        (self.root / "red.png").unlink()
        self.caption("overwritten")
        (self.root / base["stems"][0]["path"]).write_bytes(b"changed")
        (self.root / base["video_path"]).write_bytes(b"changed")
        self.assertTrue(self.cli("check")["verification"]["passed"])
        result = self.cli("check", "--portable", code=2)
        codes = [i["code"] for i in result["issues"]]
        self.assertEqual(codes.count("render_modified"), 2)
        self.assertEqual(codes.count("missing_edit_source"), 2)
        self.assertIn("missing_history_input", codes)
        self.assertIn("history_input_modified", codes)

    def test_portable_rejects_absolute_font_and_outside_symlink(self):
        self.manifest["output"]["subtitle_font_file"] = str(self.root.parent / "private.ttf")
        base = self.compose()
        self.assertIn("absolute_path", {i["code"] for i in self.cli("check", "--portable", code=2)["issues"]})
        snapshot = (self.root / base["timeline_path"]).with_name("inputs.json")
        outside = self.root.parent / "other.json"
        snapshot.rename(outside)
        snapshot.symlink_to(outside)
        self.assertIn("outside_project", {i["code"] for i in self.cli("check", "--portable", code=2)["issues"]})

    def test_portable_checks_local_source_index_without_opening_links(self):
        atomic_json(self.root / "sources/index.json", {"sources": [
            {"path": "sources/originals/brief.txt"}, {"path": "https://example.org/reference"}]})
        issue, = self.cli("check", "--portable", code=2)["issues"]
        self.assertEqual((issue["file"], issue["path"]), ("sources/index.json", "sources[0].path"))

    def test_portable_warns_for_legacy_without_adding_hashes(self):
        base = self.compose()
        with self.project.transaction() as state:
            state["renders"][base["id"]].pop("artifact_sha256")
        self.assertEqual(self.cli("check", "--portable")["issues"][0]["code"], "unverified_render")
        self.assertNotIn("artifact_sha256", self.project.state["renders"][base["id"]])

    def complete_plan(self):
        self.project.put_storyboard([{"id": sid, "visual_prompt": sid, "narration": "old"} for sid in "abc"])
        for kind, name in (("audio", "tone1.wav"), ("image", "red.png")):
            self.project.register_file(self.root / name, asset_id=kind)
            for sid in "abc":
                self.project.select(f"{sid}.{kind}", kind)
        plan = make_plan(self.project)
        plan["actions"].reverse()
        save_plan(self.project, plan)
        with self.project.transaction() as state:
            for a in plan["actions"]:
                record = state["actions"][a["id"]]
                record.update(status="complete", fingerprint=digest(action_request(self.project, a, state)))
                if a["kind"] != "compose":
                    record["outputs"] = [a["kind"]]

    def test_impact_narration_only_and_non_topological_dependencies(self):
        self.complete_plan()
        board = self.project.storyboard
        board["scenes"][-1]["narration"] = "new private line"
        self.project.put_storyboard(board)
        report = self.cli("impact")
        self.assertEqual(report["affected"], ["film.compose", "c.audio"])
        self.assertEqual(report["ready"], ["c.audio"])
        self.assertEqual(report["actions"][0]["waiting_for"], ["c.audio"])
        self.assertIn("c.image", report["reusable"])
        self.assertNotIn("new private line", json.dumps(report))

    def test_impact_preview_replan_removed_actions_old_jobs_and_selection(self):
        self.complete_plan()
        board = self.project.storyboard
        board["scenes"].pop()
        self.project.put_storyboard(board)
        with self.project.transaction() as state:
            state["selection"].pop("a.image")
            state["actions"]["b.image"].update(status="submitted", current_attempt="t")
            state["attempts"]["t"] = {"fingerprint": "old", "job": {"id": "example"}}
        result = self.cli("impact", "--storyboard")
        self.assertTrue(result["needs_plan"])
        self.assertEqual(set(result["removed"]), {"c.audio", "c.image"})
        rows = {r["id"]: r for r in result["actions"]}
        self.assertEqual(rows["a.image"]["decision"], "select")
        self.assertEqual(rows["b.image"]["reason"], "pending_old_input")
        self.assertEqual(rows["b.image"]["decision"], "inspect")
        self.assertEqual(rows["film.compose"]["decision"], "wait")

    def test_impact_resumes_only_current_recorded_jobs(self):
        self.complete_plan()
        with self.project.transaction() as state:
            for sid in "abc":
                record = state["actions"][sid + ".image"]
                record.update(status="submitted", current_attempt=sid)
                state["attempts"][sid] = {"fingerprint": record["fingerprint"]}
            state["attempts"]["a"]["job"] = {"id": "remote-a"}
            state["actions"]["c.image"]["status"] = "unknown"
        rows = {r["id"]: r for r in self.cli("impact")["actions"]}
        self.assertEqual(rows["a.image"]["decision"], "resume")
        self.assertEqual(rows["b.image"]["decision"], "inspect")
        self.assertEqual(rows["c.image"]["decision"], "inspect")
        self.assertEqual(rows["film.compose"]["decision"], "wait")

    def test_impact_stale_settings_and_changed_media(self):
        self.complete_plan()
        atomic_json(self.root / "project.json", {**self.project.document, "defaults": {"voice": "changed"}})
        (self.root / "red.png").write_bytes(b"tampered")
        rows = {r["id"]: r for r in self.cli("impact")["actions"]}
        self.assertEqual(rows["a.audio"]["decision"], "replan")
        self.assertEqual(rows["a.image"]["reason"], "missing_result")
        self.assertEqual(rows["film.compose"]["decision"], "wait")

    def test_impact_flags_missing_captions_and_modified_delivery(self):
        save_plan(self.project, {"actions": [{"id": "cut", "kind": "compose", "request": {"manifest": self.manifest}}]})
        run(self.project, action_id="cut")
        self.subtitle.unlink()
        self.assertEqual(self.cli("impact")["actions"][0]["decision"], "blocked")
        self.caption("first")
        record, = self.project.state["renders"].values()
        (self.root / record["video_path"]).write_bytes(b"bad")
        row, = self.cli("impact")["actions"]
        self.assertEqual((row["decision"], row["reason"]), ("inspect", "render_modified"))

    def test_run_reuses_segments_for_same_path_caption_edit(self):
        save_plan(self.project, {"actions": [{"id": "film.compose", "kind": "compose",
                                             "request": {"manifest": self.manifest}}]})
        run(self.project, action_id="film.compose")
        base, = self.project.state["renders"]
        self.assertEqual(self.cli("impact")["reusable"], ["film.compose"])
        self.caption("updated")
        self.assertEqual(self.cli("impact")["ready"], ["film.compose"])
        result = self.cli("run", "--action", "film.compose", "--reuse-from", base, readonly=False)
        self.assertEqual(result["new_actions_started"], 1)
        latest = self.project.state["actions"]["film.compose"]["render"]
        self.assertEqual(result["renders"][latest]["reuse"]["scene"], ["a", "b", "c"])
        self.assertIn("updated", (self.root / result["renders"][latest]["subtitles_path"]).read_text())
