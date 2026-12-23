"""从本仓库的固定历史提交生成真实工程，再用当前 CLI 移交和返修。需要完整 Git 历史。"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

from PIL import Image


ROOT = Path(__file__).resolve().parents[2]
# 每种历史存储方式取一个已发布的版本。只运行固定提交里的源码，不依赖浮动标签。
VERSIONS = {
    "0.9.0": "0b19dfe55690ecd58956183dab35eac55969ac7e",
    "0.14.0": "ac6813f1dea742e853bacde747fc656c9c892227",
    "0.16.0": "290f4cb69745c5103fc073257bdcaf0331272f53",
}


class ProjectHistory(unittest.TestCase):
    def cli(self, *args, source=ROOT):
        # 禁用安装包搜索，防止旧入口误用本机已安装的新版本。
        result = subprocess.run([sys.executable, "-I", "-S", "-B", source / "scripts/ntf.py", *args],
                                cwd=self.directory, env={**os.environ, "NTF_ENV_FILE": os.devnull},
                                capture_output=True, encoding="utf-8", timeout=90)
        self.assertEqual(result.returncode, 0, (args, result.stderr[-2000:], result.stdout[-1500:]))
        return result.stdout.strip() if args == ("--version",) else json.loads(result.stdout)

    def test_move_revise_and_reuse_existing_projects(self):
        for version, commit in VERSIONS.items():
            with self.subTest(version=version), tempfile.TemporaryDirectory(prefix="ntf-history-") as temp:
                self.directory = Path(temp).resolve()
                archive = self.directory / "old.zip"
                subprocess.run(["git", "archive", "--format=zip", "--output", archive, commit,
                                "scripts/ntf.py", "runtime"], cwd=ROOT, check=True, timeout=30)
                source = self.directory / "old"
                with zipfile.ZipFile(archive) as files:
                    files.extractall(source)
                self.assertEqual(self.cli("--version", source=source), "NoteToFilm CLI " + version)
                self.exercise_version(source, version)

    def exercise_version(self, source, version):
        project = self.directory / "original"
        self.cli("init", project, "--title", "历史工程", source=source)
        for color in ("red", "blue", "green"):
            Image.new("RGB", (96, 64), color).save(project / "assets" / f"{color}.png")
        manifest = {"output": {"width": 96, "height": 64, "fps": 10}, "scenes": [
            {"id": name, "audio_policy": "silent", "duration_seconds": .6,
             "visuals": [{"path": f"assets/{color}.png"}]} for name, color in (("first", "red"), ("last", "blue"))]}
        edit = project / "cut.json"
        edit.write_text(json.dumps(manifest), encoding="utf-8")
        old = self.cli("compose", project, "--manifest", edit, source=source)
        rid = old["id"]
        project = project.rename(self.directory / "移交 工程")
        edit = project / edit.name
        history = project / "renders" / rid
        original = {f: f.read_bytes() for root in (history, project / "cache") for f in root.rglob("*") if f.is_file()}
        self.assertIn(history / "inputs.json", original)
        self.assertIn(history / "video.mp4", original)
        if version == "0.9.0":
            self.assertNotIn("artifact_sha256", old)
            self.assertNotIn("segment_cache", old)
        elif version == "0.14.0":
            self.assertIn("scene_sha256", old["segment_cache"]["first"])
            self.assertIn(history / "segments/scene_0000/scene.mov", original)
        else:
            entry = old["segment_cache"]["first"]
            self.assertTrue(entry["audio_path"].endswith(".wav"))
            self.assertNotIn("audio_format", entry)
            self.assertIn(project / entry["audio_path"], original)

        checked = self.cli("check", project, "--portable")
        self.assertTrue(checked["verification"]["passed"])
        self.assertEqual("unverified_render" in {i["code"] for i in checked["issues"]}, version == "0.9.0")
        detail = self.cli("trace", project, "--render", rid, "--scene", "first")
        first = detail["scenes"][0]["visuals"][0]
        self.assertEqual((first["path"], first["exists"]), ("assets/red.png", True))
        self.assertFalse(self.cli("clean", project, "--render", rid)["unreadable_records"])
        self.assertFalse(self.cli("cache", project, "--max-bytes", "0")["unreadable_records"])

        manifest["scenes"][1]["visuals"][0]["path"] = "assets/green.png"
        edit.write_text(json.dumps(manifest), encoding="utf-8")
        preview = self.cli("diff", project, "--from", rid, "--manifest", edit, "--expect-scene", "last")
        self.assertEqual(preview["unexpected_scenes"], [])
        self.assertEqual([row["id"] for row in preview["changed"]], ["last"])
        updated = self.cli("compose", project, "--manifest", edit, "--reuse-from", rid)
        self.assertNotEqual(updated["id"], rid)
        self.assertEqual(updated["reuse"], preview["reuse"])
        self.assertIn("first", updated["reuse"]["rebuild" if version == "0.9.0" else "scene"])
        self.assertIn("last", updated["reuse"]["audio" if version == "0.16.0" else "rebuild"])
        diff = self.cli("diff", project, "--from", rid, "--to", updated["id"])
        self.assertEqual(diff["unchanged"], ["first"])
        self.assertEqual([row["id"] for row in diff["changed"]], ["last"])
        self.cli("inspect", project / updated["video_path"], "--decode", "--expect-fps", "10",
                 "--expect-duration", "1.2", "--expect-audio", "yes")
        self.assertTrue(self.cli("check", project, "--portable")["verification"]["passed"])
        for path, content in original.items():
            self.assertEqual(path.read_bytes(), content, path.name)
        print(f"CLI {version} → 当前版本，移交、局部返修和原件校验通过")


if __name__ == "__main__":
    unittest.main()
