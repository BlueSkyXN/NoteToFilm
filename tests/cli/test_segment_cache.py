"""用本机生成的媒体验证共享、独立失效、旧版兼容和按容量回收。"""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import wave

from PIL import Image

from notetofilm_cli.cli import main
from notetofilm_cli.errors import NTFError
from notetofilm_cli.io import atomic_json, file_digest, read_json
from notetofilm_cli.project import init_project, Project
from notetofilm_cli.runner import compose_project
from notetofilm_cli.segments import segment_keys


def decode(file, stream):
    return subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(file), "-map", "0:" + stream,
                                    "-threads", "1", "-f", "rawvideo" if stream == "v" else "s16le", "-"])


class SegmentCacheTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "film space"
        self.project = init_project(self.root)
        for i, name in enumerate(("red", "blue"), 1):
            Image.new("RGB", (96, 64), name).save(self.root / f"{name}.png")
            with wave.open(str(self.root / f"{name}.wav"), "wb") as sound:
                sound.setparams((1, 2, 48000, 0, "NONE", ""))
                sound.writeframes((b"\x00\x04" * i + b"\x00\xfc" * i) * (4800 // i))
        self.manifest = {"output": {"width": 96, "height": 64, "fps": 10},
                         "scenes": [{"id": name, "visuals": [{"path": f"{name}.png"}],
                                     "duration_seconds": .5, "audio": {"path": f"{name}.wav"}}
                                    for name in ("red", "blue")]}
        self.edit = self.root / "edit.json"
        atomic_json(self.edit, self.manifest)

    def make(self, base=None, **kwargs):
        return compose_project(self.project, self.manifest, reuse_from=base and base["id"], **kwargs)

    def cli(self, name, *args, code=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            actual = main([name, str(self.root), *map(str, args)])
        result = json.loads(out.getvalue() or err.getvalue())
        self.assertEqual(actual, code, result)
        return result

    def files(self):
        return {p: (p.stat().st_size, p.stat().st_mtime_ns, p.stat().st_ino)
                for p in self.root.rglob("*") if p.is_file()}

    def test_streams_are_separate_and_multiple_versions_share_the_same_files(self):
        first = self.make()
        initial = self.cli("storage")["shared_cache"]
        self.assertEqual((initial["files"], initial["references"]), (4, 4))
        pool = self.root / "cache/segments"
        before = {p: meta for p, meta in self.files().items() if p.parent == pool}
        for file in before:
            expected = "video" if file.suffix == ".mov" else "audio"
            streams = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type",
                                               "-of", "csv=p=0", str(file)], text=True).strip()
            self.assertEqual(streams, expected)
            self.assertEqual(file_digest(file), file.stem)
        with patch("notetofilm_cli.compose._render_picture", side_effect=AssertionError("unexpected picture")), \
             patch("notetofilm_cli.compose._render_sound", side_effect=AssertionError("unexpected audio")):
            second = self.make(first)
        self.assertEqual(first["segment_cache"], second["segment_cache"])
        self.make()
        self.assertEqual(before, {p: meta for p, meta in self.files().items() if p.parent == pool})
        self.assertEqual(self.cli("storage")["shared_cache"], {**initial, "references": 12})
        self.assertFalse(list(self.root.rglob("ntf-cut-*.txt")))
        self.assertEqual(self.cli("clean", "--apply")["removed_files"], 0)

    def test_edit_one_input_per_scene_then_move_project_and_reuse(self):
        first = self.make()
        self.manifest["scenes"][0]["audio"]["volume"] = .3
        self.manifest["scenes"][1]["visuals"][0]["path"] = "red.png"
        atomic_json(self.edit, self.manifest)
        predicted = self.cli("diff", "--from", first["id"], "--manifest", self.edit)
        updated = self.make(first)
        self.assertEqual(predicted["reuse"], updated["reuse"])
        self.assertEqual(updated["reuse"]["picture"], ["red"])
        self.assertEqual(updated["reuse"]["audio"], ["blue"])
        self.assertEqual(self.cli("storage")["shared_cache"]["files"], 5)
        self.root = self.root.rename(self.root.with_name("moved 工程"))
        self.project = Project(self.root)
        moved = self.make(updated)
        self.assertEqual(moved["reuse"]["scene"], ["red", "blue"])
        fresh = self.make()
        for stream in ("v", "a"):
            self.assertEqual(decode(self.root / moved["video_path"], stream), decode(self.root / fresh["video_path"], stream))
        self.assertTrue(self.cli("check", "--portable")["verification"]["passed"])

    def test_cross_version_sharing_survives_removal_of_previous_render_directory(self):
        first = self.make()
        second = self.make(first)
        shutil.rmtree(self.root / "renders" / first["id"])
        revised = self.make(second)
        self.assertEqual(revised["reuse"]["scene"], ["red", "blue"])
        self.assertTrue((self.root / revised["video_path"]).is_file())

    def test_budget_preview_then_evict_least_recent_references_and_rebuild(self):
        first = self.make()
        self.manifest["scenes"][0]["audio"]["volume"] = .2
        second = self.make(first)
        old = first["segment_cache"]["red"]["audio_path"]
        state = (self.root / "state.json").read_bytes()
        before = self.files()
        stats = self.cli("cache")
        self.assertEqual(stats["candidates"], [])
        self.assertEqual({r["status"] for r in stats["objects"]}, {"verified"})
        limit = stats["bytes"] - (self.root / old).stat().st_size
        plan = self.cli("cache", "--max-bytes", limit)
        self.assertEqual(plan["candidates"], [old])
        self.assertEqual(plan["projected_bytes"], limit)
        self.assertEqual(before, self.files())
        result = self.cli("cache", "--max-bytes", limit, "--apply")
        self.assertEqual(result["remaining_bytes"], limit)
        self.assertEqual(result["removed_files"], 1)
        self.assertFalse((self.root / old).exists())
        self.assertEqual(self.cli("storage")["shared_cache"]["missing_files"], 1)
        self.assertEqual(self.cli("cache", "--max-bytes", limit, "--apply")["removed_files"], 0)
        self.assertEqual((self.root / "state.json").read_bytes(), state)
        self.assertTrue(self.cli("check", "--portable")["verification"]["passed"])
        self.assertEqual(self.make(second)["reuse"]["scene"], ["red", "blue"])
        self.manifest["scenes"][0]["audio"].pop("volume")
        repaired = self.make(first)
        self.assertEqual(repaired["reuse"]["picture"], ["red"])
        self.assertTrue((self.root / old).is_file())
        self.assertEqual(self.cli("storage")["shared_cache"]["missing_files"], 0)

    def test_clear_cache_preserves_all_deliverables_and_allows_full_rebuild(self):
        first = self.make(stems=True)
        second = self.make(first)
        self.assertEqual(self.cli("cache", "--max-bytes", 0, "--apply")["removed_files"], 4)
        self.assertEqual(self.cli("cache")["bytes"], 0)
        for record in (first, second):
            for name, sha in record["artifact_sha256"].items():
                self.assertEqual(file_digest(self.root / name), sha)
        self.assertEqual(self.cli("diff", "--from", first["id"], "--to", second["id"])["changed"], [])
        revised = self.make(second)
        self.assertEqual(revised["reuse"]["rebuild"], ["red", "blue"])
        self.assertEqual(self.cli("storage")["shared_cache"]["files"], 4)

    def test_referenced_corrupt_linked_and_unknown_files_survive_collection(self):
        record = self.make()
        a, b = record["segment_cache"].values()
        self.project.register_file(self.root / a["video_path"])
        atomic_json(self.edit, {"audio": {"path": a["audio_path"]}})
        corrupt = self.root / b["audio_path"]
        corrupt.write_bytes(b"other")
        link = self.root / b["video_path"]
        other = self.root.parent / "external.mov"
        link.rename(other)
        link.symlink_to(other)
        unknown = self.root / "cache/segments/personal.mov"
        unknown.write_bytes(b"custom")
        report = self.cli("cache", "--max-bytes", 0, "--apply", code=2)
        self.assertEqual(report["removed_files"], 0)
        self.assertCountEqual([row["status"] for row in report["objects"]], ["referenced", "referenced", "modified", "linked"])
        self.assertEqual(unknown.read_bytes(), b"custom")
        self.assertTrue(other.exists() and link.is_symlink())
        self.assertEqual(corrupt.read_bytes(), b"other")

    def test_cache_parameters_never_default_to_clearing_files(self):
        self.make()
        before = self.files()
        for args in (("--apply",), ("--max-bytes", -1)):
            self.assertEqual(self.cli("cache", *args, code=2)["error"]["code"], "cache_parameters")
        self.assertEqual(before, self.files())

    def test_index_cannot_redirect_lookups_or_cleanup_to_other_files(self):
        first = self.make()
        with self.project.transaction() as state:
            row = state["renders"][first["id"]]["segment_cache"]["red"]
            row["video_path"] = "red.png"
            row["video_sha256"] = file_digest(self.root / "red.png")
        expected = self.cli("diff", "--from", first["id"], "--manifest", self.edit)
        self.assertEqual(expected["reuse"]["audio"], ["red"])
        self.cli("cache", "--max-bytes", 0, "--apply")
        self.assertTrue((self.root / "red.png").exists())

    def test_symlinked_cache_directory_never_receives_output(self):
        outside = self.root.parent / "outside"
        outside.mkdir()
        (self.root / "cache").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(NTFError) as failure:
            self.make()
        self.assertEqual(failure.exception.code, "cache_directory")
        self.assertEqual(list(outside.iterdir()), [])
        self.assertFalse(self.project.state["renders"])

    def test_failed_state_write_rolls_back_only_new_cache_objects(self):
        first = self.make()
        pool = self.root / "cache/segments"
        before = {p: file_digest(p) for p in pool.iterdir()}
        state = (self.root / "state.json").read_bytes()
        self.manifest["scenes"][0]["audio"]["volume"] = .25
        with patch("notetofilm_cli.project.atomic_json", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.make(first)
        self.assertEqual((self.root / "state.json").read_bytes(), state)
        self.assertEqual(before, {p: file_digest(p) for p in pool.iterdir()})
        self.assertEqual(self.make(first)["reuse"]["picture"], ["red"])

    def test_fractional_cut_timing_after_reuse(self):
        self.manifest["output"]["fps"] = "30000/1001"
        self.manifest["scenes"] = [
            {"id": f"s{i}", "visuals": [{"path": "red.png" if i % 2 else "blue.png"}],
             "duration_seconds": .1, "audio_policy": "silent"} for i in range(12)]
        first = self.make(stems=True)
        second = self.make(first, stems=True)
        for record in (first, second):
            stamps = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v",
                "-show_frames", "-show_entries", "frame=best_effort_timestamp_time", "-of", "json",
                str(self.root / record["video_path"])]))["frames"]
            self.assertEqual(len(stamps), 36)
            self.assertLess(max(abs(float(row["best_effort_timestamp_time"]) - i * 1001 / 30000)
                                for i, row in enumerate(stamps)), .001)
            with wave.open(str(self.root / record["stems"][0]["path"]), "rb") as sound:
                self.assertAlmostEqual(sound.getnframes() / sound.getframerate(), 36 * 1001 / 30000, delta=.001)
        self.assertEqual(self.cli("storage")["shared_cache"]["files"], 3)

    def test_legacy_muxed_cache_upgrades_without_rewriting_its_files(self):
        self.manifest["scenes"] = self.manifest["scenes"][:1]
        base = self.make()
        folder = self.root / "renders" / base["id"]
        raw = read_json(folder / "inputs.json")["manifest"]["scenes"][0]
        timeline = read_json(folder / "timeline.json")
        scene = timeline["scenes"][0]
        entry = base["segment_cache"]["red"]
        segment = folder / "segments/scene_0000"
        legacy = {"index": 0, **segment_keys(raw, scene, timeline["output"], legacy=True)}
        for layer in ("picture", "scene"):
            dest = segment / f"{layer}.mov"
            subprocess.run(["ffmpeg", "-v", "error", "-i", str(self.root / entry["video_path"]),
                            "-i", str(self.root / entry["audio_path"]), "-map", "0:v", "-map", "1:a",
                            "-c", "copy", str(dest)], check=True)
            legacy[f"{layer}_sha256"] = file_digest(dest)
        with self.project.transaction() as state:
            state["renders"][base["id"]]["segment_cache"] = {"red": legacy}
        shutil.rmtree(self.root / "cache")
        before = {p: file_digest(p) for p in segment.iterdir() if p.is_file()}
        revised = self.make(base)
        self.assertEqual(revised["reuse"]["scene"], ["red"])
        self.assertEqual(revised["segment_cache"]["red"]["format"], 2)
        self.assertEqual(before, {p: file_digest(p) for p in segment.iterdir() if p.is_file()})
        self.assertEqual(self.cli("cache", "--max-bytes", 0, "--apply")["removed_files"], 2)
        self.assertTrue(all(p.exists() for p in before))
