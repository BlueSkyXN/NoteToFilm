"""用合成项目验证盘点、临时文件边界、失败恢复和清理后的返修。"""
from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from notetofilm_cli.cli import main
from notetofilm_cli.errors import NTFError
from notetofilm_cli.io import atomic_json, file_digest, read_json
from notetofilm_cli.project import init_project
from notetofilm_cli.runner import compose_project
from notetofilm_cli.storage import _inventory, _references, _remove, clean_project, storage_project
from notetofilm_cli.workflow import save_plan


class RenderAliasTests(unittest.TestCase):
    def setUp(self):
        # macOS 下保留 /tmp 与工程真实路径 /private/tmp 两种写法。
        temp = tempfile.TemporaryDirectory(dir="/tmp" if sys.platform == "darwin" else None)
        self.addCleanup(temp.cleanup)
        self.input_root = Path(temp.name) / "film"
        self.project = init_project(self.input_root)
        self.root = self.project.root
        self.rid = "r_abcd1234ffff"
        folder = self.root / "renders" / self.rid
        self.clip = f"renders/{self.rid}/segments/scene_0000/visual_0000.mov"
        self.other = f"renders/{self.rid}/segments/scenes.txt"
        # 盘点只需要文件路径、大小和时间表，全部用普通文本占位。
        (self.root / self.clip).parent.mkdir(parents=True)
        for path in (self.root / self.clip, self.root / self.other, folder / "video.mp4"):
            path.write_text("text", encoding="utf-8")
        scenes = [{"id": "a", "start_seconds": 0, "end_seconds": 1, "visuals": [{}]}]
        atomic_json(folder / "inputs.json", {"manifest": {"scenes": [{"id": "a"}]}})
        atomic_json(folder / "timeline.json", {"status": "rendered", "output": {}, "scenes": scenes})
        with self.project.transaction() as state:
            state["renders"][self.rid] = {
                "id": self.rid, "rendered": True, "scenes": scenes, "media": {"size_bytes": 4},
                "timeline_path": f"renders/{self.rid}/timeline.json", "video_path": f"renders/{self.rid}/video.mp4",
            }

    def test_render_root_alias_protects_only_referenced_files(self):
        (self.root / "by-version").symlink_to("renders", target_is_directory=True)
        unused = clean_project(self.project, render_id=self.rid)
        self.assertEqual({row["path"] for row in unused["candidates"]}, {self.clip, self.other})
        alias = self.clip.replace("renders/", "by-version/", 1)
        manifest = {"scenes": [{"id": "take", "visuals": [{"path": alias}]}]}
        atomic_json(self.root / "edit/cut.json", manifest)
        self.assertEqual(self.project.resolve(manifest)["scenes"][0]["visuals"][0]["path"], self.clip)
        report = clean_project(self.project, render_id=self.rid)
        self.assertEqual(report["unreadable_records"], [])
        self.assertEqual(report["protected"], [{"path": self.clip, "reason": "referenced"}])
        self.assertEqual([row["path"] for row in report["candidates"]], [self.other])
        self.assertEqual(storage_project(self.project)["cleanable_files"], 1)

    def test_specific_render_directory_alias_still_protects_whole_version(self):
        (self.root / "one-version").symlink_to(f"renders/{self.rid}", target_is_directory=True)
        report = clean_project(self.project, render_id=self.rid)
        self.assertFalse(report["candidates"])
        self.assertEqual({r["path"] for r in report["protected"]}, {self.clip, self.other})

    def test_render_root_link_through_parent_aliases(self):
        (self.root / "paths").mkdir()
        (self.root / "paths/by-version").symlink_to("../renders", target_is_directory=True)
        (self.root / "short").symlink_to("paths", target_is_directory=True)
        (self.root / "by-version").symlink_to("renders", target_is_directory=True)
        for parent in (Path("short/by-version"), self.input_root / "by-version", self.input_root / "short/by-version"):
            with self.subTest(parent=parent):
                alias = parent / Path(self.clip).relative_to("renders")
                manifest = {"scenes": [{"id": "take", "visuals": [{"path": str(alias)}]}]}
                self.assertEqual(self.project.resolve(manifest)["scenes"][0]["visuals"][0]["path"], self.clip)
                atomic_json(self.root / "edit/cut.json", manifest)
                report = clean_project(self.project, render_id=self.rid)
                self.assertEqual(report["unreadable_records"], [])
                self.assertEqual(report["protected"], [{"path": self.clip, "reason": "referenced"}])
                self.assertEqual([row["path"] for row in report["candidates"]], [self.other])

    def test_state_can_reference_an_absolute_render_root_alias(self):
        link = self.root / "sources/by-version"
        link.symlink_to("../renders", target_is_directory=True)
        with self.project.transaction() as state:
            state["assets"]["clip"] = {"path": str(link / Path(self.clip).relative_to("renders"))}
        report = clean_project(self.project)
        self.assertEqual(report["protected"], [{"path": self.clip, "reason": "referenced"}])
        self.assertEqual([row["path"] for row in report["candidates"]], [self.other])

    def test_parent_step_uses_the_target_of_the_previous_link(self):
        (self.root / "nested/place").mkdir(parents=True)
        (self.root / "short").symlink_to("nested/place", target_is_directory=True)
        (self.root / "nested/by-version").symlink_to("../renders", target_is_directory=True)
        alias = self.clip.replace("renders/", "short/../by-version/", 1)
        manifest = {"scenes": [{"id": "take", "visuals": [{"path": alias}]}]}
        atomic_json(self.root / "edit/cut.json", manifest)
        self.assertEqual(self.project.resolve(manifest)["scenes"][0]["visuals"][0]["path"], self.clip)
        report = clean_project(self.project, render_id=self.rid)
        self.assertEqual(report["protected"], [{"path": self.clip, "reason": "referenced"}])
        self.assertEqual([row["path"] for row in report["candidates"]], [self.other])
        self.assertEqual(report["unreadable_records"], [])

    def assert_alias_references(self, links, expected, *, prefix="renders"):
        # 在不区分大小写的卷上模拟同名条目，只替代盘点到的链接目标。
        def resolve(path, *, strict):
            return links[path.relative_to(self.root).as_posix()]

        for spelling, protected in expected.items():
            alias = self.clip.replace(prefix + "/", spelling + "/", 1)
            atomic_json(self.root / "edit/cut.json", {"scenes": [{"id": "take", "visuals": [{"path": alias}]}]})
            files, _ = _inventory(self.root)
            for order in (list(links), list(reversed(links))):
                with self.subTest(spelling=spelling, order=order):
                    with patch.object(Path, "resolve", resolve):
                        refs, invalid = _references(self.root, files, self.project.state, order)
                    self.assertFalse(invalid)
                    self.assertEqual(self.clip in refs, protected)
                    self.assertNotIn(self.other, refs)

    def test_case_distinct_aliases_do_not_overwrite_each_other(self):
        self.assert_alias_references(
            {"BY-VERSION": self.root / "renders", "by-version": self.root / "assets"},
            {"BY-VERSION": True, "by-version": False, "By-Version": True})

    def test_case_variant_link_does_not_hide_an_exact_directory_prefix(self):
        (self.root / "refs").mkdir()
        self.assert_alias_references(
            {"refs/by-version": self.root / "renders", "REFS": self.root / "assets"},
            {"refs/by-version": True, "REFS/by-version": False, "Refs/by-version": True})

    def test_case_variant_links_along_the_inventoried_render_path(self):
        for directory in Path(self.clip).parents:
            if directory == Path("renders"):
                break
            shadow = directory.with_name(directory.name.upper())
            alias = Path("by-version") / directory.relative_to("renders")
            self.assert_alias_references(
                {"by-version": self.root / "renders", shadow.as_posix(): self.root / "assets"},
                {alias.as_posix(): True, alias.with_name(shadow.name).as_posix(): False,
                 alias.with_name(directory.name.title()).as_posix(): True},
                prefix=directory.as_posix())

    def test_render_alias_respects_native_directory_spelling(self):
        (self.root / "by-version").symlink_to("renders", target_is_directory=True)
        folder = self.root / "renders" / self.rid
        shadow = folder / "SEGMENTS"
        distinct = not shadow.exists()
        if distinct:
            shadow.symlink_to(self.root / "assets", target_is_directory=True)
            other = self.root / "assets/scene_0000/visual_0000.mov"
            other.parent.mkdir()
            other.write_text("other", encoding="utf-8")
        self.assertEqual(shadow.samefile(folder / "segments"), not distinct)
        for spelling, protected in (("segments", True), ("SEGMENTS", not distinct)):
            alias = f"by-version/{self.rid}/{spelling}/scene_0000/visual_0000.mov"
            manifest = {"scenes": [{"id": "take", "visuals": [{"path": alias}]}]}
            atomic_json(self.root / "edit/cut.json", manifest)
            resolved = self.project.resolve(manifest)["scenes"][0]["visuals"][0]["path"]
            self.assertEqual((self.root / resolved).samefile(self.root / self.clip), protected)
            report = clean_project(self.project, render_id=self.rid)
            self.assertEqual(report["unreadable_records"], [])
            self.assertEqual({row["path"] for row in report["candidates"]},
                             {self.other} if protected else {self.clip, self.other})


class StorageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "film"
        self.project = init_project(self.root)
        Image.new("RGB", (96, 64), "teal").save(self.root / "assets/a.png")
        (self.root / "words.srt").write_text("1\n00:00:00,000 --> 00:00:00,200\nLine one\n", encoding="utf-8")
        self.manifest = {"output": {"fps": 10, "width": 96, "height": 64},
                         "scenes": [{"id": "intro", "duration_seconds": .6, "visuals": [{"path": "assets/a.png"}]}]}
        self.edit = self.root / "edit/main.json"
        atomic_json(self.edit, self.manifest)

    def make(self, **kwargs):
        return compose_project(self.project, self.manifest, manifest_path=self.edit, **kwargs)

    def inventory(self):
        return {p: (p.lstat().st_size, p.lstat().st_mtime_ns, p.lstat().st_ino) for p in self.root.rglob("*")}

    def cli(self, name, *args, code=0, readonly=True):
        before = self.inventory()
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            result = main([name, str(self.root), *map(str, args)])
        if readonly:
            self.assertEqual(before, self.inventory())
        data = json.loads(out.getvalue() or err.getvalue())
        self.assertEqual(result, code, data)
        return data

    def kept(self):
        record = self.make(keep_intermediates=True)
        return self.root / "renders" / record["id"]

    def test_stats_cover_every_regular_file_and_attempts_without_double_counting(self):
        (self.root / "sources/readme.txt").write_bytes(b"abc")
        (self.root / "work/stage.txt").write_bytes(b"ab")
        (self.root / "work/old").mkdir()
        (self.root / "work/old/status.txt").write_bytes(b"history")
        (self.root / "assets/images/old").mkdir()
        (self.root / "assets/images/old/take.png").write_bytes(b"take")
        (self.root / "work/new").mkdir()
        (self.root / "work/new/result.txt").write_bytes(b"new")
        with self.project.transaction() as state:
            state["attempts"] = {"old": {}, "new": {}}
            state["actions"] = {"paint": {"current_attempt": "new"}}
        self.kept()
        (self.root / ".ntf.lock").unlink()
        report = self.cli("storage", "--files")
        sizes = {p.relative_to(self.root).as_posix(): p.stat().st_size for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual({v["path"]: v["bytes"] for v in report["entries"]}, sizes)
        self.assertEqual((report["files"], report["bytes"]), (len(sizes), sum(sizes.values())))
        categories = report["categories"]
        self.assertEqual(sum(v["bytes"] for v in categories.values()), report["bytes"])
        self.assertEqual(categories["sources"]["bytes"], 3)
        self.assertEqual(categories["work"]["bytes"], 2)
        self.assertEqual(categories["attempts"]["bytes"], 10)
        self.assertEqual(categories["cache"]["files"], 2)
        self.assertEqual(categories["delivery"]["files"], 1)
        self.assertEqual(report["attempts"]["old"], {"bytes": 11, "files": 2, "current": False})
        self.assertTrue(report["attempts"]["new"]["current"])
        self.assertNotIn("entries", self.cli("storage"))
        self.assertFalse((self.root / ".ntf.lock").exists())

    def test_default_cleanup_only_after_registration_and_preserves_reuse(self):
        first = self.cli("compose", "--manifest", self.edit, readonly=False)
        self.assertEqual(first["cleanup"]["removed_files"], 3)
        self.assertGreater(first["cleanup"]["removed_bytes"], 0)
        self.assertEqual(first["cleanup"]["issues"], [])
        self.assertEqual(self.cli("storage")["cleanable_bytes"], 0)
        with patch("notetofilm_cli.compose._render_visual", side_effect=AssertionError("should reuse")):
            revised = self.make(reuse_from=first["id"])
        self.assertEqual(revised["reuse"]["scene"], ["intro"])
        self.assertEqual(self.cli("check", "--portable")["issues"], [])
        self.assertEqual(self.cli("diff", "--from", first["id"], "--to", revised["id"])["unchanged"], ["intro"])

    def test_real_dual_audio_transition_and_embedded_subtitles_keep_stems(self):
        self.manifest["output"].update(audio_tracks="dual", subtitles_mode="embed")
        self.manifest["scenes"][0]["subtitles_path"] = "words.srt"
        self.manifest["scenes"].append({"id": "end", "duration_seconds": .6,
                                        "visuals": [{"path": "assets/a.png"}],
                                        "transition": {"type": "fade", "duration_seconds": .1}})
        kept = self.make(keep_intermediates=True, stems=True)
        folder = self.root / "renders" / kept["id"]
        report = self.cli("clean")
        names = {r["path"].split("/", 2)[2] for r in report["candidates"]}
        expected = {"video.partial.mp4", "segments/joined.mov", "segments/native_full.wav"}
        for index in (0, 1):
            expected.update(f"segments/scene_{index:04d}/{name}" for name in (
                "visuals.txt", "visual_0000.mov", "native.txt", "native_0000.wav", "native.wav"))
        self.assertEqual(names, expected)
        fresh = self.make(stems=True)
        self.assertEqual(fresh["cleanup"]["removed_bytes"], report["cleanable_bytes"])
        checked = {p: file_digest(self.root / p) for p in kept["artifact_sha256"]}
        state = (self.root / "state.json").read_bytes()
        applied = self.cli("clean", "--render", kept["id"], "--apply", readonly=False)
        self.assertEqual(applied["removed_bytes"], report["cleanable_bytes"])
        self.assertEqual(self.cli("clean")["candidates"], [])
        self.assertEqual(state, (self.root / "state.json").read_bytes())
        self.assertEqual(checked, {p: file_digest(self.root / p) for p in checked})
        self.assertFalse([p for p in (folder / "segments").rglob("*") if p.is_file()])
        shared = self.cli("storage")["shared_cache"]
        self.assertEqual(shared["files"], 2)
        self.assertEqual(shared["references"], 8)
        self.assertEqual(self.cli("check", "--portable")["issues"], [])
        for stream, fmt in (("v:0", "rawvideo"), ("a:0", "s16le"), ("a:1", "s16le"), ("s:0", "srt")):
            def decode(row):
                return subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(self.root / row["video_path"]),
                                                "-map", "0:" + stream, "-threads", "1", "-f", fmt, "-"])
            self.assertEqual(decode(kept), decode(fresh))

    def test_preview_and_apply_scope_are_exact_and_repeatable(self):
        a = self.kept()
        b = self.kept()
        for name in ("unrelated.mov", "segments/scene_0000/visual_0010.mov", "video.partial.mp4"):
            (a / name).write_bytes(b"not generated")
        (self.root / "work/visual_0000.mov").write_bytes(b"other")
        (self.root / "work/untracked.bin").write_bytes(b"untracked")
        preview = self.cli("clean", "--render", a.name)
        self.assertFalse(preview["applied"])
        self.assertEqual(preview["cleanable_files"], 3)
        files = {p for p in self.inventory() if p.is_file()}
        applied = self.cli("clean", "--render", a.name, "--apply", readonly=False)
        self.assertEqual(applied["candidates"], preview["candidates"])
        self.assertEqual(applied["removed_files"], 3)
        self.assertEqual(files - set(self.inventory()), {self.root / r["path"] for r in preview["candidates"]})
        self.assertEqual(self.cli("clean", "--render", a.name)["cleanable_bytes"], 0)
        self.assertEqual(self.cli("clean", "--render", b.name)["cleanable_files"], 3)
        self.assertEqual(self.cli("clean", "--render", "missing", code=2)["error"]["code"], "storage_render_missing")

    def test_legacy_record_uses_recorded_windows_and_never_deletes_unindexed_segments(self):
        folder = self.kept()
        with self.project.transaction() as state:
            row = state["renders"][folder.name]
            for key in ("artifact_sha256", "subtitle_sha256", "segment_cache"):
                row.pop(key)
        # 旧版在每镜目录保留两个未登记摘要的 MOV。
        for name in ("picture.mov", "scene.mov"):
            (folder / "segments/scene_0000" / name).write_bytes(b"legacy")
        self.assertEqual(self.cli("storage")["categories"]["unindexed_segments"]["files"], 2)
        self.assertEqual(self.cli("clean", "--apply", readonly=False)["removed_files"], 3)
        self.assertTrue((folder / "segments/scene_0000/scene.mov").is_file())
        self.assertTrue((folder / "segments/scene_0000/picture.mov").is_file())

    def test_preserves_current_and_historical_inputs_and_edit_manifests(self):
        folder = self.kept()
        temporary = folder / "segments/scene_0000/visual_0000.mov"
        relative = temporary.relative_to(self.root).as_posix()
        self.manifest["scenes"][0]["visuals"] = [{"path": relative}]
        self.make(render=False)
        self.project.put_storyboard([{"id": "s", "visuals": [{"path": f"renders/{folder.name}/segments/scenes.txt"}]}])
        atomic_json(self.root / "edit/custom.json",
                    {"path": f"./renders/{folder.name}/segments/scene_0000/visuals.txt"})
        report = self.cli("clean", "--apply", readonly=False)
        self.assertEqual(report["removed_files"], 0)
        self.assertEqual(len(report["protected"]), 3)
        self.assertEqual({r["reason"] for r in report["protected"]}, {"referenced"})
        self.assertTrue(temporary.is_file())

    def test_registered_media_and_modified_files_stay(self):
        folder = self.kept()
        part = folder / "segments/scene_0000/visual_0000.mov"
        self.project.register_file(part)
        listing = folder / "segments/scenes.txt"
        listing.write_text("replaced")
        later = (folder / "timeline.json").stat().st_mtime_ns + 1_000_000_000
        os.utime(listing, ns=(later, later))
        report = self.cli("clean", "--apply", readonly=False)
        self.assertEqual({r["reason"] for r in report["protected"]}, {"referenced", "modified"})
        self.assertTrue(part.is_file())
        self.assertEqual(listing.read_text(), "replaced")

    def test_failed_unregistered_and_planned_renders_never_become_candidates(self):
        plan = self.make(render=False)
        a = self.root / "renders" / plan["id"]
        b = self.root / "renders/r_0123456789ab"
        for folder in (a, b):
            (folder / "segments").mkdir(parents=True)
            (folder / "segments/scenes.txt").write_bytes(b"keep")
        with patch("notetofilm_cli.compose._render_scene", side_effect=NTFError("test", "test")):
            with self.assertRaises(NTFError):
                self.make()
        self.assertEqual(self.cli("clean")["candidates"], [])
        self.assertEqual(self.cli("clean", "--apply", readonly=False)["removed_files"], 0)
        self.assertTrue(all((r / "segments/scenes.txt").exists() for r in (a, b)))

    def test_failed_registration_leaves_debug_media_and_no_cleanup_candidate(self):
        with patch.object(self.project, "transaction", side_effect=OSError("write failed")):
            with self.assertRaises(OSError):
                self.make()
        folder, = list((self.root / "renders").iterdir())
        self.assertTrue((folder / "video.mp4").is_file())
        self.assertTrue((folder / "segments/scene_0000/visual_0000.mov").is_file())
        self.assertEqual(self.cli("storage")["renders"][folder.name]["status"], "unregistered")
        self.assertEqual(self.cli("clean", "--apply", readonly=False)["removed_files"], 0)

    def test_scoped_cleanup_rechecks_references_created_after_preview(self):
        folder = self.kept()
        preview = self.cli("clean", "--render", folder.name)
        part = next(r["path"] for r in preview["candidates"] if r["path"].endswith(".mov"))
        atomic_json(self.root / "work/attempt_old/request.json", {"input": {"path": part}})
        report = self.cli("clean", "--render", folder.name, "--apply", readonly=False)
        self.assertEqual(report["protected"], [{"path": part, "reason": "referenced"}])
        self.assertTrue((self.root / part).is_file())
        self.assertEqual(report["removed_files"], 2)

    def test_corrupt_delivery_or_missing_snapshot_protects_files(self):
        folder = self.kept()
        original = (folder / "video.mp4").read_bytes()
        (folder / "video.mp4").write_bytes(b"x" * len(original))
        report = self.cli("clean", "--apply", readonly=False, code=2)
        self.assertEqual(report["blocked_renders"][0]["reason"], "render_modified")
        self.assertEqual(report["removed_files"], 0)
        (folder / "video.mp4").write_bytes(original)
        (folder / "inputs.json").unlink()
        self.assertEqual(self.cli("clean")["cleanable_files"], 0)
        self.assertTrue((folder / "segments/scenes.txt").is_file())

    def test_invalid_edit_source_blocks_deletion_and_does_not_echo_its_contents(self):
        folder = self.kept()
        self.edit.write_bytes(b"{private-input")
        preview = self.cli("clean")
        self.assertNotIn("private-input", json.dumps(preview))
        self.assertEqual(preview["unreadable_records"], ["edit/main.json"])
        self.assertEqual(self.cli("clean", "--apply", code=2, readonly=False)["removed_files"], 0)
        self.assertTrue((folder / "segments/scenes.txt").exists())

    def test_internal_external_links_and_hardlinks_are_not_followed_or_deleted(self):
        folder = self.kept()
        outside = self.root.parent / "not-project"
        outside.mkdir()
        (outside / "unrelated.txt").write_text("outside")
        (self.root / "outside").symlink_to(outside, target_is_directory=True)
        link = folder / "segments/scenes.txt"
        link.unlink()
        link.symlink_to(outside / "unrelated.txt")
        target = folder / "segments/scene_0000/visual_0000.mov"
        (self.root / "alias.mov").symlink_to(target)
        listing = folder / "segments/scene_0000/visuals.txt"
        os.link(listing, self.root / "second-link.txt")
        report = self.cli("clean", "--apply", readonly=False)
        self.assertEqual(report["removed_files"], 0)
        self.assertEqual({r["reason"] for r in report["protected"]}, {"linked", "referenced"})
        self.assertIn("outside", report["skipped"])
        self.assertNotIn("outside/unrelated.txt", json.dumps(self.cli("storage", "--files")))
        self.assertTrue(target.exists() and link.is_symlink() and listing.exists())
        self.assertEqual((outside / "unrelated.txt").read_text(), "outside")

    def test_replacement_between_scan_and_removal_is_skipped(self):
        folder = self.kept()
        name = (folder / "segments/scenes.txt").relative_to(self.root).as_posix()
        info = (self.root / name).lstat()
        (self.root / name).write_bytes(b"changed during cleanup")
        result = _remove(self.root, {name: info})
        self.assertEqual(result["issues"], [{"path": name, "reason": "changed"}])
        self.assertEqual((self.root / name).read_bytes(), b"changed during cleanup")

    def test_cleanup_failure_does_not_undo_success_and_can_be_retried(self):
        original = Path.unlink

        def deny_one(path, *args, **kwargs):
            if path.name == "scenes.txt":
                raise PermissionError("locked")
            return original(path, *args, **kwargs)

        with patch.object(Path, "unlink", deny_one):
            render = self.make()
            self.assertTrue(render["cleanup"]["issues"])
            self.assertIn(render["id"], self.project.state["renders"])
            manual = self.cli("clean", "--apply", readonly=False, code=2)
            self.assertEqual(manual["issues"][0]["reason"], "PermissionError")
        self.assertEqual(self.cli("clean", "--apply", readonly=False)["removed_files"], 1)
        self.assertTrue((self.root / render["video_path"]).exists())

    def test_run_honors_debug_retention_and_reuses_cleaned_scene(self):
        save_plan(self.project, {"actions": [{"id": "cut", "kind": "compose", "request": {"manifest": self.manifest}}]})
        with patch("notetofilm_cli.segments.flac_support", return_value={"read": False, "write": False}):
            result = self.cli("run", "--action", "cut", "--keep-intermediates", readonly=False)
        self.assertEqual(result["executed"][0]["warnings"][0]["code"], "flac_unavailable")
        base, = result["renders"]
        self.assertEqual(self.cli("clean")["cleanable_files"], 3)
        self.cli("clean", "--apply", readonly=False)
        updated = self.cli("run", "--action", "cut", "--force", "--reuse-from", base, readonly=False)
        self.assertNotIn("warnings", updated["executed"][0])
        self.assertEqual(updated["executed"][0]["cleanup"]["removed_files"], 0)
        self.assertEqual(self.cli("storage")["shared_cache"]["files"], 2)
        self.assertEqual(self.cli("clean")["cleanable_files"], 0)
        self.assertEqual(self.cli("check", "--portable")["issues"], [])

    def test_plan_only_does_not_create_disposable_files(self):
        result = self.cli("compose", "--manifest", self.edit, "--plan-only", "--keep-intermediates", code=2)
        self.assertEqual(result["error"]["code"], "compose_parameters")
        self.make(render=False)
        self.assertFalse(storage_project(self.project)["cleanable_files"])
        self.assertEqual(clean_project(self.project)["candidates"], [])
