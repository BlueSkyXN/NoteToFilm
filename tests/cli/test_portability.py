"""无需浏览器和真实媒体工具的路径、子进程编码和 Windows 入口回归。"""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

from notetofilm_cli.errors import NTFError
from notetofilm_cli.io import atomic_json
from notetofilm_cli.loudness import run as run_loudness
from notetofilm_cli.media import run_media_command
from notetofilm_cli.project import init_project
from notetofilm_cli.project_check import check_project
from notetofilm_cli.trace import _input_file


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("ntf_install", ROOT / "scripts/install.py")
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class PortabilityTests(unittest.TestCase):
    def test_media_subprocess_utf8_and_raw_frames(self):
        text = "旁白混音 · 原声字幕"
        payload = text.encode("utf-8")
        command = [sys.executable, "-I", "-c", f"import sys; sys.stdout.buffer.write({payload!r})"]
        self.assertEqual(run_media_command(command).stdout, text)
        self.assertEqual(run_loudness(command).stdout, text)
        command[-1] = r"import sys; sys.stdout.buffer.write(b'\xff\x00\r\n')"
        self.assertEqual(run_media_command(command, text=False).stdout, b"\xff\x00\r\n")

    def test_moved_project_matches_foreign_timeline_but_rejects_absolute_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = init_project(tmp)
            name = "assets/插图.png"
            project.path(name).write_bytes(b"fixture")
            for recorded in (r"C:\旧工程\assets\插图.png", r"\\server\share\assets\插图.png", "/old/assets/插图.png"):
                with self.subTest(recorded=recorded):
                    self.assertEqual(_input_file(project, name, recorded), {"path": name, "exists": True})
                    atomic_json(project.root / "sources/index.json", {"sources": [{"path": recorded}]})
                    report = check_project(project.root, portable=True)
                    self.assertIn("absolute_path", {i["code"] for i in report["issues"]})
            with self.assertRaises(NTFError) as error:
                _input_file(project, name, r"C:\旧工程\other\插图.png")
            self.assertEqual(error.exception.code, "trace_mismatch")

    def test_windows_launcher_and_ownership_recheck(self):
        text = installer.windows_launcher(Path("中文 %NAME%") / "python.exe").decode("utf-8")
        self.assertNotIn("\r\r\n", text)
        self.assertLess(text.index("chcp 65001"), text.index("中文 %%NAME%%"))
        self.assertIn("notetofilm_cli %*", text)
        with tempfile.TemporaryDirectory() as tmp:
            shortcut = Path(tmp) / "ntf.cmd"
            write = installer.write_windows_shortcut
            write(shortcut, b"old", None)
            write(shortcut, b"new", b"old")
            self.assertEqual(shortcut.read_bytes(), b"new")
            shortcut.write_bytes(b"another program")
            with self.assertRaises(installer.InstallError):
                write(shortcut, b"updated", b"new")
            with self.assertRaises(FileExistsError):
                write(shortcut, b"fresh", None)
            self.assertEqual(shortcut.read_bytes(), b"another program")


if __name__ == "__main__":
    unittest.main()
