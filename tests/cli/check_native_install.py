"""从源码包安装、升级，再从包含中文和空格的目录启动本机命令。无需联网或 FFmpeg。"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile


ROOT = Path(__file__).resolve().parents[2]


class NativeInstallation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="ntf-native-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.env = {**os.environ, "NTF_ENV_FILE": os.devnull, "PYTHONDONTWRITEBYTECODE": "1"}
        for var in ("PYTHONPATH", "PYTHONHOME", "PYTHONIOENCODING"):
            self.env.pop(var, None)
        archive = self.base / "source.zip"
        self.execute(sys.executable, ROOT / "scripts/package.py", "--output", archive)
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(self.base)
        self.source = self.base / "notetofilm-cli"
        self.runtime = self.base / "制片 100% 工具"
        self.bin = self.base / "user bin"
        self.install = [sys.executable, self.source / "scripts/install.py", "--runtime-dir", self.runtime,
                        "--bin-dir", self.bin]

    def execute(self, *argv, code=0):
        command = [str(arg) for arg in argv]
        if os.name == "nt" and Path(command[0]).suffix.lower() == ".cmd":
            # 让 cmd /s 只去掉外层引号，保留命令名和参数中空格两侧的引号。
            shell = subprocess.list2cmdline([os.environ["ComSpec"]])
            command = f'{shell} /d /s /c "{subprocess.list2cmdline(command)}"'
        result = subprocess.run(command, cwd=self.base, env=self.env, capture_output=True, timeout=90)
        self.assertEqual(result.returncode, code, (argv, result.stdout[-800:], result.stderr[-800:]))
        return json.loads(result.stdout)

    def test_changed_launcher_upgrade_and_unrelated_command(self):
        args = [*self.install, "--runtime-only"]
        first = self.execute(*args)
        command, shortcut = Path(first["ntf_command"]), Path(first["bin_command"])
        self.assertEqual(shortcut.name, "ntf.cmd" if os.name == "nt" else "ntf")
        self.assertEqual(self.execute(shortcut, "install-info"), self.execute(*first["python_module_argv"], "install-info"))
        original = command.read_bytes()
        # 模拟已有版本的启动器模板。Windows 的外部入口是副本，必须随完整升级一起更新。
        command.write_bytes(original + (b"@rem previous\r\n" if os.name == "nt" else b"# previous\n"))
        if os.name == "nt":
            shortcut.write_bytes(command.read_bytes())
        self.assertNotEqual(shortcut.read_bytes(), original)
        self.execute(*args, "--upgrade")
        self.assertEqual(shortcut.read_bytes(), original)
        marker = self.runtime / "installation.json"
        previous = marker.read_bytes()
        shortcut.unlink()
        shortcut.write_bytes(b"other program")
        refused = self.execute(*args, "--upgrade", code=1)
        self.assertEqual(refused["code"], "installation_failed")
        self.assertEqual(shortcut.read_bytes(), b"other program")
        self.assertEqual(marker.read_bytes(), previous)
        shortcut.unlink()
        upgraded = self.execute(*args, "--upgrade", "--code-only")
        self.assertTrue(upgraded["environment_reused"])
        self.assertEqual(self.execute(shortcut, "install-info"), self.execute(command, "install-info"))

    def test_failed_full_and_code_only_upgrades_restore_working_installation(self):
        args = [*self.install, "--runtime-only"]
        installed = self.execute(*args)
        marker = self.runtime / "installation.json"
        original = marker.read_bytes()
        info = self.execute(installed["bin_command"], "install-info")
        (self.source / "runtime/notetofilm_cli/__main__.py").write_text("raise SystemExit(17)\n", encoding="utf-8")
        for flags in ([], ["--code-only"]):
            with self.subTest(flags=flags):
                self.assertEqual(self.execute(*args, "--upgrade", *flags, code=1)["code"], "installation_failed")
                self.assertEqual(marker.read_bytes(), original)
                self.assertEqual(self.execute(installed["bin_command"], "install-info"), info)

    def test_installed_skills_and_chinese_project_survive_source_removal(self):
        skills = self.base / "客户端 skills"
        installed = self.execute(*self.install, "--skills-dir", skills)
        self.assertEqual(len(installed["skills"]), 7)
        self.source.rename(self.base / "source-moved")
        command = installed["bin_command"]
        info = self.execute(command, "install-info")
        self.assertTrue(Path(info["package"]).resolve().is_relative_to(self.runtime.resolve()))
        for name in installed["skills"]:
            text = (skills / name / "references/runtime.md").read_text(encoding="utf-8")
            locator = json.loads(text.split("```json\n", 1)[1].split("\n```", 1)[0])
            self.assertEqual(locator["ntf_command"], installed["ntf_command"])
        project = self.base / "中文 项目"
        self.execute(command, "init", project, "--title", "试映短片")
        board = self.base / "分镜.json"
        board.write_text(json.dumps({"scenes": [{"id": "s01", "narration": "检查中文旁白", "visual_prompt": "灯光"}]},
                                    ensure_ascii=False), encoding="utf-8")
        self.execute(command, "storyboard", project, "--file", board)
        self.execute(command, "plan", project)
        project = project.rename(self.base / "移交 项目")
        self.assertTrue(self.execute(command, "check", project, "--portable")["verification"]["passed"])
        preview = self.base / "预览"
        self.execute(command, "preview", project, "--output", preview)
        page = (preview / "review.html").read_text(encoding="utf-8")
        self.assertIn("试映短片", page)
        self.assertIn("检查中文旁白", page)


if __name__ == "__main__":
    unittest.main()
