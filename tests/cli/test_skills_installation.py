"""Skill packaging and isolated installation tests; no company APIs are called."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import posixpath
import tarfile
import zipfile

import tempfile
import tomllib
import unittest
from unittest.mock import patch
import yaml


ROOT = Path(__file__).resolve().parents[2]
NAMES = tuple(f"notetofilm-{name}" for name in ("workflow", "prepare", "direct", "image", "video", "audio", "compose"))


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(f"ntf_{name}_test", ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fixture_source(tmp_path: Path) -> Path:
    """A clearly labelled miniature runtime tests installation, not video capability."""
    source = tmp_path / "source"
    source.mkdir()
    for filename in ("plugin.json", "pyproject.toml", "README.md"):
        shutil.copyfile(ROOT / filename, source / filename)
    for directory in (".agents/skills", "shared", "scripts"):
        shutil.copytree(ROOT / directory, source / directory, ignore=shutil.ignore_patterns("__pycache__"))
    package = source / "runtime/notetofilm_cli"
    package.mkdir(parents=True)
    shutil.copytree(ROOT / "runtime/notetofilm_local", source / "runtime/notetofilm_local")
    (package / "__init__.py").write_text('__version__ = "0.1.0"\n', encoding="utf-8")
    (package / "__main__.py").write_text("from .cli import main\nraise SystemExit(main())\n", encoding="utf-8")
    (package / "cli.py").write_text(
        'import json, pathlib, sys\ndef main():\n print(json.dumps({"fixture": True, "package": str(pathlib.Path(__file__).parent), "prefix": sys.prefix}))\n return 0\n',
        encoding="utf-8",
    )
    return source


def run_install(source: Path, base: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(source / "scripts/install.py"), "--skills-dir", str(base / "skills"), "--runtime-dir", str(base / "runtime"), *extra],
        text=True, capture_output=True, check=False,
    )


class SkillsInstallationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="ntf-skills-test-")
        self.addCleanup(self.directory.cleanup)
        self.tmp_path = Path(self.directory.name)

    def test_installer_identifies_cli_and_explains_both_component_choices(self):
        script = ROOT / "scripts/install.py"
        help_text = subprocess.check_output([sys.executable, str(script), "--help"], text=True)
        self.assertIn("NoteToFilm CLI", help_text)
        self.assertNotIn("plugin", help_text.lower())
        runtime = self.tmp_path / "runtime"
        missing = subprocess.run([sys.executable, str(script), "--runtime-dir", str(runtime)],
                                 capture_output=True, text=True)
        self.assertEqual(missing.returncode, 1)
        report = json.loads(missing.stdout)
        self.assertEqual(report["code"], "installation_failed")
        for flag in ("--runtime-only", "--skills-dir"):
            self.assertIn(flag, report["message"])
        self.assertFalse(runtime.exists())

    def test_seven_skills_have_valid_metadata_and_self_contained_references(self):
        assert {path.name for path in (ROOT / ".agents/skills").iterdir() if path.is_dir()} == set(NAMES)
        for name in NAMES:
            directory = ROOT / ".agents/skills" / name
            text = (directory / "SKILL.md").read_text(encoding="utf-8")
            front = yaml.safe_load(text.split("---", 2)[1])
            assert front["name"] == name
            assert set(front) == {"name", "description"}
            assert front["description"] and "TODO" not in text
            ui = yaml.safe_load((directory / "agents/openai.yaml").read_text())["interface"]
            assert 25 <= len(ui["short_description"]) <= 64
            assert f"${name}" in ui["default_prompt"]
            for reference in re.findall(r"\]\(([^)]+)\)", text):
                assert not reference.startswith(("/", "../", "http"))
                resolved = (directory / reference).resolve()
                assert resolved.is_relative_to(directory.resolve()) and resolved.is_file()
            for common in ("runtime.md", "commands.md", "project-format.md"):
                assert (directory / "references" / common).read_bytes() == (ROOT / "shared" / common).read_bytes()


    def test_portable_manifest_matches_python_package(self):
        import tomllib
        manifest = json.loads((ROOT / "plugin.json").read_text())
        project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
        assert manifest["$schema"] == "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
        assert manifest["name"] == project["name"] == "notetofilm-cli"
        assert manifest["version"] == project["version"]
        from notetofilm_cli import __version__
        assert __version__ == project["version"]
        assert re.fullmatch(r"\d+\.\d+\.\d+", manifest["version"])
        assert not {"skills", "interface", "mcpServers"}.intersection(manifest)
        interface = manifest["extensions"]["com.openai"]["interface"]
        self.assertEqual(interface["displayName"], "NoteToFilm CLI")
        self.assertEqual(project["scripts"]["ntf"], "notetofilm_cli.cli:main")
        assert 0 < len(interface["shortDescription"]) <= 30
        assert isinstance(interface["capabilities"], list)


    @unittest.skipIf(os.name == "nt", "This subprocess proof covers POSIX launchers; Windows requires native execution")
    def test_isolated_install_survives_source_removal_and_preserves_other_skills(self):
        tmp_path = self.tmp_path
        source = fixture_source(tmp_path)
        base = tmp_path / "installed with spaces"
        unrelated = base / "skills/unrelated/SKILL.md"
        unrelated.parent.mkdir(parents=True)
        unrelated.write_text("existing skill", encoding="utf-8")
        completed = run_install(source, base)
        assert completed.returncode == 0, completed.stdout + completed.stderr
        installed = json.loads(completed.stdout)
        reference = (base / "skills/notetofilm-workflow/references/runtime.md").read_text()
        locator = json.loads(reference.split("```json\n", 1)[1].split("\n```", 1)[0])
        assert locator["ntf_command"] == installed["ntf_command"]
        assert set(locator["skill_locations"]) == set(NAMES)
        shutil.rmtree(source)
        command = subprocess.run([installed["ntf_command"], "install-info"], cwd=tmp_path, text=True, capture_output=True, check=True)
        result = json.loads(command.stdout)
        assert result["fixture"] is True
        assert Path(result["package"]).resolve().is_relative_to((base / "runtime").resolve())
        assert Path(result["prefix"]).resolve() == (base / "runtime/venv").resolve()
        assert unrelated.read_text() == "existing skill"
        assert all((Path(path) / "SKILL.md").is_file() for path in locator["skill_locations"].values())


    def test_conflicting_skill_stops_before_creating_runtime(self):
        tmp_path = self.tmp_path
        source = fixture_source(tmp_path)
        base = tmp_path / "installed"
        conflict = base / "skills/notetofilm-image/SKILL.md"
        conflict.parent.mkdir(parents=True)
        conflict.write_text("belongs to another plugin", encoding="utf-8")
        completed = run_install(source, base, "--upgrade")
        assert completed.returncode == 1
        assert conflict.read_text() == "belongs to another plugin"
        assert not (base / "runtime").exists()
        assert not (base / "skills/notetofilm-workflow").exists()

    def test_upgrade_recognizes_previous_plugin_id_and_refreshes_all_skill_locators(self):
        source = fixture_source(self.tmp_path)
        base = self.tmp_path / "installation"
        first = run_install(source, base)
        self.assertEqual(first.returncode, 0, first.stdout)
        markers = [base / "runtime/installation.json"] + [
            base / "skills" / name / "agents/notetofilm-install.json" for name in NAMES]
        for marker in markers:
            data = json.loads(marker.read_text())
            data["plugin"] = "notetofilm-local"
            marker.write_text(json.dumps(data))
        self.assertEqual(run_install(source, base).returncode, 1)
        result = run_install(source, base, "--upgrade")
        self.assertEqual(result.returncode, 0, result.stdout)
        for marker in markers:
            self.assertEqual(json.loads(marker.read_text())["plugin"], "notetofilm-cli")
        for name in NAMES:
            ref = (base / "skills" / name / "references/runtime.md").read_text()
            locator = json.loads(ref.split("```json\n", 1)[1].split("\n```", 1)[0])
            self.assertEqual(locator["plugin"], "notetofilm-cli")
            self.assertEqual(locator["python_module_argv"][-1], "notetofilm_cli")

    def test_upgrade_requires_the_matching_installation_before_replacing_anything(self):
        source = fixture_source(self.tmp_path)
        base = self.tmp_path / "original"
        self.assertEqual(run_install(source, base, "--upgrade").returncode, 1)
        self.assertFalse(base.exists())
        self.assertEqual(run_install(source, base).returncode, 0)
        marker = base / "runtime/installation.json"
        before = marker.read_bytes()
        skill = base / "skills/notetofilm-direct/SKILL.md"
        skill.write_text("local edits")
        args = [sys.executable, source / "scripts/install.py", "--upgrade", "--runtime-dir"]
        other = self.tmp_path / "other"
        for flags in ([base / "runtime", "--skills-dir", other], [other, "--skills-dir", base / "skills"],
                      [base / "runtime", "--runtime-only"], [base / "runtime", "--runtime-only", "--code-only"]):
            with self.subTest(flags=flags):
                result = subprocess.run([*args, *flags], capture_output=True)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertFalse(other.exists())
                self.assertEqual(marker.read_bytes(), before)
                self.assertEqual(skill.read_text(), "local edits")
        owner = base / "skills/notetofilm-compose/agents/notetofilm-install.json"
        owner.write_text(json.dumps({**json.loads(owner.read_bytes()), "runtime_dir": str(other)}))
        self.assertEqual(run_install(source, base, "--upgrade").returncode, 1)
        self.assertEqual(marker.read_bytes(), before)
        self.assertEqual(skill.read_text(), "local edits")

    def test_upgrade_backs_up_modified_skills_and_legacy_installations_outside_client(self):
        source = fixture_source(self.tmp_path)
        base = self.tmp_path / "kit"
        self.assertEqual(run_install(source, base).returncode, 0)
        direct = base / "skills/notetofilm-direct"
        (direct / "SKILL.md").write_text("local version")
        (direct / "notes.txt").write_text("my notes")
        upgraded = run_install(source, base, "--upgrade")
        self.assertEqual(upgraded.returncode, 0, upgraded.stdout)
        report = json.loads(upgraded.stdout)
        self.assertEqual(report["backed_up_skills"], ["notetofilm-direct"])
        backup = Path(report["skills_backup"])
        self.assertEqual(backup.parent, base.resolve())
        with tarfile.open(backup) as archive:
            self.assertEqual(archive.extractfile("notetofilm-direct/SKILL.md").read(), b"local version")
            self.assertEqual(archive.extractfile("notetofilm-direct/notes.txt").read(), b"my notes")
        self.assertFalse((direct / "notes.txt").exists())
        self.assertNotIn("skills_backup", json.loads(run_install(source, base, "--upgrade").stdout))
        self.assertTrue(backup.is_file())
        marker = base / "runtime/installation.json"
        old = json.loads(marker.read_bytes())
        old.pop("skill_digests")
        marker.write_text(json.dumps(old))
        report = json.loads(run_install(source, base, "--upgrade").stdout)
        self.assertEqual(set(report["backed_up_skills"]), set(NAMES))
        self.assertEqual({p.name for p in (base / "skills").iterdir()}, set(NAMES))

    def test_upgrade_inherits_optional_features_and_accepts_explicit_removal(self):
        installer = load_script("install")
        base = self.tmp_path.resolve() / "kit"
        skills, runtime = base / "skills", base / "runtime"
        # 替换下载与导入检查，保留参数解析、安装记录及真实环境重建。
        with patch.object(installer, "selected_dependencies", return_value=[]) as select, \
                patch.object(installer, "check_dependencies") as check:
            installer.install(skills, runtime, upgrade=False, with_audio=True, with_render=True)
            info = installer.install(skills, runtime, upgrade=True, with_web=True)
            expected = {"with_audio": True, "with_render": True, "with_web": True}
            self.assertEqual(select.call_args.kwargs, expected)
            self.assertEqual(check.call_args.kwargs, expected)
            self.assertTrue(all(info[key] for key in expected))
        result = run_install(ROOT, base, "--upgrade", "--without-audio", "--without-web", "--without-render")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertTrue(all(json.loads(result.stdout)[key] is False for key in expected))
        self.assertNotEqual(run_install(ROOT, base, "--upgrade", "--with-web", "--without-web").returncode, 0)

    @unittest.skipIf(os.name == "nt", "POSIX legacy launcher")
    def test_previous_code_only_install_rolls_back_then_migrates_in_place(self):
        source = fixture_source(self.tmp_path)
        runtime = self.tmp_path / "runtime"
        args = [sys.executable, str(source / "scripts/install.py"), "--runtime-only", "--runtime-dir", str(runtime)]
        installed = json.loads(subprocess.check_output(args))
        marker = runtime / "installation.json"
        record = json.loads(marker.read_text())
        record["plugin"] = "notetofilm-local"
        marker.write_text(json.dumps(record))
        launcher = Path(installed["ntf_command"])
        launcher.write_text(launcher.read_text().replace("notetofilm_cli", "notetofilm_local"))
        # 还原旧安装的单一实现目录和旧元数据，保留原启动器。
        purelib = Path(json.loads(subprocess.check_output([*installed["python_module_argv"], "install-info"]))["package"]).parent
        shutil.rmtree(purelib / "notetofilm_local")
        (purelib / "notetofilm_cli").rename(purelib / "notetofilm_local")
        metadata, = purelib.glob("notetofilm_cli-*.dist-info")
        metadata.rename(metadata.with_name(metadata.name.replace("notetofilm_cli", "notetofilm_local")))
        before = subprocess.check_output([launcher, "install-info"])
        code = source / "runtime/notetofilm_cli/cli.py"
        good = code.read_text()
        code.write_text("raise RuntimeError('failed startup')")
        upgrade = [*args, "--upgrade", "--code-only"]
        self.assertEqual(subprocess.run(upgrade, capture_output=True).returncode, 1)
        self.assertEqual(json.loads(marker.read_text()), record)
        self.assertEqual(subprocess.check_output([launcher, "install-info"]), before)
        self.assertFalse((purelib / "notetofilm_cli").exists())
        code.write_text(good)
        result = json.loads(subprocess.check_output(upgrade))
        self.assertEqual(result["plugin"], "notetofilm-cli")
        self.assertEqual(json.loads(marker.read_text())["plugin"], "notetofilm-cli")
        self.assertFalse(list(purelib.glob("notetofilm_local-*.dist-info")))
        self.assertTrue((Path(result["backup"]) / "notetofilm_local/cli.py").is_file())
        self.assertEqual(subprocess.check_output([launcher, "install-info"]),
                         subprocess.check_output([*result["python_module_argv"], "install-info"]))

    @unittest.skipIf(os.name == 'nt', 'POSIX launcher test')
    def test_runtime_only_installs_one_entry_without_skill_registration(self):
        source = fixture_source(self.tmp_path)
        runtime = self.tmp_path/'standalone runtime'
        completed = subprocess.run([sys.executable,str(source/'scripts/install.py'),
            '--runtime-only','--runtime-dir',str(runtime)],capture_output=True,text=True)
        self.assertEqual(completed.returncode,0,completed.stdout+completed.stderr)
        info = json.loads(completed.stdout)
        self.assertEqual(info['skills'],[])
        self.assertIsNone(info['skills_dir'])
        self.assertEqual(info['client_registration'],'none')
        self.assertNotIn('bin_command', info)
        shutil.rmtree(source)
        result = subprocess.run([info['ntf_command'],'install-info'],cwd=self.tmp_path,capture_output=True,text=True)
        self.assertEqual(result.returncode,0)
        self.assertTrue(json.loads(result.stdout)['fixture'])

    def test_bin_dir_rejects_collisions_before_mutating_installation(self):
        source = fixture_source(self.tmp_path)
        base = self.tmp_path / "new installation"
        folder = self.tmp_path / "commands"
        folder.mkdir()
        command = folder / ("ntf.cmd" if os.name == "nt" else "ntf")
        command.write_text("unrelated")
        for flags in ((), ("--upgrade",)):
            result = run_install(source, base, "--bin-dir", str(folder), *flags)
            self.assertEqual(result.returncode, 1)
            self.assertIn("--bin-dir", json.loads(result.stdout)["message"])
            self.assertEqual(command.read_text(), "unrelated")
            self.assertFalse(base.exists())
        if os.name != "nt":
            command.unlink()
            command.symlink_to("missing-other-command")
            result = run_install(source, base, "--bin-dir", str(folder))
            self.assertEqual(result.returncode, 1)
            self.assertEqual(os.readlink(command), "missing-other-command")
            self.assertFalse(base.exists())

    def test_shortcut_upgrade_preserves_other_commands(self):
        source = fixture_source(self.tmp_path)
        base = self.tmp_path / "NTF installation"
        folder = self.tmp_path / "user bin"
        flags = ("--bin-dir", str(folder))
        first = run_install(source, base, *flags)
        self.assertEqual(first.returncode, 0, first.stdout)
        command = Path(json.loads(first.stdout)["bin_command"])
        self.assertTrue(command.is_file())
        other = folder / "another"
        other.write_text("preserve")
        for options in (flags, ()):
            result = run_install(source, base, "--upgrade", *options)
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertEqual(other.read_text(), "preserve")
            self.assertTrue(command.is_file())
            if os.name != "nt":
                self.assertTrue(command.samefile(json.loads(result.stdout)["ntf_command"]))

    def test_bin_dir_must_be_separate_from_managed_files(self):
        source = fixture_source(self.tmp_path)
        base = self.tmp_path / "destination"
        for folder in (source / "commands", base / "skills", base / "runtime" / "venv" / "bin"):
            result = run_install(source, base, "--bin-dir", str(folder))
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertFalse(folder.exists())
            self.assertFalse(base.exists())

    def test_failed_shortcut_creation_restores_both_upgrade_modes(self):
        source = fixture_source(self.tmp_path)
        runtime = self.tmp_path / "old runtime"
        args = [sys.executable, str(source / "scripts/install.py"), "--runtime-only", "--runtime-dir", str(runtime)]
        installed = json.loads(subprocess.check_output(args))
        marker = runtime / "installation.json"
        saved = marker.read_bytes()
        original = subprocess.check_output([*installed["python_module_argv"], "install-info"])
        code = source / "runtime/notetofilm_cli/cli.py"
        code.write_text(code.read_text().replace('"fixture": True', '"fixture": True, "revision": 2'))
        blocked = self.tmp_path / "not a directory"
        blocked.write_text("existing file")
        for mode in ([], ["--code-only"]):
            with self.subTest(mode=mode):
                result = subprocess.run([*args, "--upgrade", *mode, "--bin-dir", str(blocked / "bin")],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertEqual(json.loads(result.stdout)["code"], "installation_failed")
                self.assertEqual(marker.read_bytes(), saved)
                self.assertEqual(subprocess.check_output([*installed["python_module_argv"], "install-info"]), original)
                self.assertEqual(blocked.read_text(), "existing file")


    @unittest.skipIf(os.name == "nt", "This subprocess proof covers POSIX launchers")
    def test_failed_upgrade_restores_previous_runtime_and_skills(self):
        tmp_path = self.tmp_path
        source = fixture_source(tmp_path)
        base = tmp_path / "installed"
        first = run_install(source, base)
        assert first.returncode == 0, first.stdout + first.stderr
        command = json.loads(first.stdout)["ntf_command"]
        prior = (base / "skills/notetofilm-workflow/SKILL.md").read_bytes()
        (source / "runtime/notetofilm_cli/cli.py").write_text('raise RuntimeError("fixture startup failure")\n')
        changed = source / ".agents/skills/notetofilm-workflow/SKILL.md"
        changed.write_text(changed.read_text() + "\nFixture replacement that must be rolled back.\n")
        failed = run_install(source, base, "--upgrade")
        assert failed.returncode == 1
        assert (base / "skills/notetofilm-workflow/SKILL.md").read_bytes() == prior
        restored = subprocess.run([command, "install-info"], text=True, capture_output=True, check=True)
        assert json.loads(restored.stdout)["fixture"] is True


    def test_private_archive_has_one_root_and_omits_local_configuration(self):
        tmp_path = self.tmp_path
        source = fixture_source(tmp_path)
        (source / "configs").mkdir()
        (source / "configs/company.example.json").write_text('{"fixture":true}')
        (source / "docs").mkdir()
        (source / "docs/protocol.md").write_text("Fixture protocol documentation")
        (source / "company-config.json").write_text('{"local_only":true}')
        (source / ".env").write_text("LOCAL_ONLY=fixture\n")
        output = tmp_path / "release.zip"
        package = load_script("package")
        result = package.build(source, output)
        assert result["status"] == "packaged"
        with zipfile.ZipFile(output) as archive:
            names = archive.namelist()
            assert all(name.startswith("notetofilm-cli/") for name in names)
            assert not any(".." in Path(name).parts for name in names)
            assert "notetofilm-cli/plugin.json" in names
            assert "notetofilm-cli/runtime/notetofilm_cli/cli.py" in names
            assert "notetofilm-cli/configs/company.example.json" in names
            assert "notetofilm-cli/docs/protocol.md" in names
            assert not any(name.endswith(("company-config.json", "/.env")) for name in names)
            assert sum(name.endswith("/SKILL.md") for name in names) == 7
        with self.assertRaisesRegex(ValueError, "dist/"):
            package.build(source, source / "bad.zip")

    def test_versioned_dist_archives_match_external_outputs(self):
        source = fixture_source(self.tmp_path)
        package = load_script("package")
        release = source / "dist" / "cli-v1.2.3"
        for extension in ("zip", "tar.gz"):
            with self.subTest(extension=extension):
                name = f"notetofilm-cli-1.2.3.{extension}"
                external = self.tmp_path / name
                archive = release / name
                package.build(source, external)
                package.build(source, archive)
                self.assertEqual(archive.read_bytes(), external.read_bytes())
                self.assertNotIn(archive, package.included_files(source))

    @unittest.skipIf(os.name == "nt", "POSIX bundle links")
    def test_binary_size_counts_embedded_library_only_once(self):
        bundle = self.tmp_path / "runtime"
        lib = bundle / "framework" / "Python"
        lib.parent.mkdir(parents=True)
        lib.write_bytes(b"embedded runtime")
        (bundle / "Python").symlink_to("framework/Python")
        (bundle / "library").symlink_to("framework", target_is_directory=True)
        (bundle / "ntf").write_bytes(b"cli")
        self.assertEqual(load_script("build_binary").runtime_size(bundle), len(b"embedded runtimecli"))

    def test_real_package_documents_link_only_to_packaged_files(self):
        output = self.tmp_path / "real.zip"
        assert load_script("package").build(ROOT, output)["status"] == "packaged"
        broken = []
        with zipfile.ZipFile(output) as archive:
            names = set(archive.namelist())
            for name in sorted(n for n in names if n.endswith(".md")):
                for target in re.findall(r"\]\(([^)\s]+)\)", archive.read(name).decode("utf-8")):
                    path = target.partition("#")[0]
                    if not path or target.startswith(("http://", "https://", "mailto:")):
                        continue
                    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(name), path))
                    if resolved not in names and not any(n.startswith(resolved + "/") for n in names):
                        broken.append(f"{name} -> {target}")
        assert not broken, broken

    @unittest.skipIf(os.name == 'nt', 'POSIX runtime update proof')
    def test_web_option_selects_the_declared_playwright_extra(self):
        installer = load_script("install")
        extras = {"audio": ["edge-tts"], "render": ["Pillow"], "web": ["playwright>=1.40,<2"]}
        self.assertEqual(installer.selected_dependencies(extras, with_audio=False, with_render=True, with_web=True),
                         ["Pillow", "playwright>=1.40,<2"])
        self.assertEqual(installer.selected_dependencies(extras, with_audio=False, with_render=False, with_web=False), [])
        with self.assertRaises(installer.InstallError):
            installer.selected_dependencies({"audio": ["edge-tts"]}, with_audio=False, with_render=False, with_web=True)
        declared = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["optional-dependencies"]
        self.assertTrue(any(item.startswith("playwright") for item in declared["web"]))
        refused = subprocess.run([sys.executable, str(ROOT / "scripts/install.py"), "--runtime-only", "--upgrade", "--code-only",
                                  "--with-web", "--runtime-dir", str(self.tmp_path / "runtime")], capture_output=True, text=True)
        self.assertEqual(refused.returncode, 1)
        self.assertIn("--code-only", json.loads(refused.stdout)["message"])
        self.assertFalse((self.tmp_path / "runtime").exists())

    def test_code_only_upgrade_preserves_environment_dependencies_and_private_files(self):
        source=fixture_source(self.tmp_path)
        runtime=self.tmp_path/'existing runtime'
        base_args=[sys.executable,str(source/'scripts/install.py'),'--runtime-only','--runtime-dir',str(runtime)]
        first=subprocess.run(base_args,capture_output=True,text=True)
        self.assertEqual(first.returncode,0,first.stdout+first.stderr)
        command=json.loads(first.stdout)['ntf_command']
        launcher=Path(command).read_bytes()
        environment=(runtime/'venv/pyvenv.cfg').read_bytes()
        dependency=runtime/'venv/preserved-dependency.txt';dependency.write_text('existing dependency')
        private=runtime/'settings.private.json';private.write_text('LOCAL_TEST_PRIVATE_CONFIGURATION')
        code=source/'runtime/notetofilm_cli/cli.py'
        code.write_text(code.read_text().replace('"fixture": True','"fixture": True, "revision": 2'))
        upgraded=subprocess.run(base_args+['--upgrade','--code-only','--bin-dir',str(self.tmp_path/'bin')],
                                capture_output=True,text=True)
        self.assertEqual(upgraded.returncode,0,upgraded.stdout+upgraded.stderr)
        report=json.loads(upgraded.stdout)
        self.assertTrue(Path(report['bin_command']).is_file())
        self.assertEqual(subprocess.check_output([report['bin_command'],'install-info']),
                         subprocess.check_output([*report['python_module_argv'],'install-info']))
        self.assertTrue(report['environment_reused']);self.assertFalse(report['dependencies_changed'])
        self.assertTrue((Path(report['backup'])/'notetofilm_cli/cli.py').is_file())
        self.assertEqual(Path(command).read_bytes(),launcher)
        self.assertEqual((runtime/'venv/pyvenv.cfg').read_bytes(),environment)
        self.assertEqual(dependency.read_text(),'existing dependency')
        self.assertEqual(private.read_text(),'LOCAL_TEST_PRIVATE_CONFIGURATION')
        shutil.rmtree(source)
        check=subprocess.run([command,'install-info'],cwd=self.tmp_path,capture_output=True,text=True,check=True)
        self.assertEqual(json.loads(check.stdout)['revision'],2)

    def test_code_only_upgrade_checks_the_web_interface_and_rolls_back(self):
        source = fixture_source(self.tmp_path)
        runtime = self.tmp_path / "runtime"
        args = [sys.executable, str(source / "scripts/install.py"), "--runtime-only", "--runtime-dir", str(runtime)]
        first = json.loads(subprocess.check_output(args))
        python = first["python_module_argv"][0]
        purelib = subprocess.check_output([python, "-I", "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"],
                                         text=True).strip()
        incomplete = Path(purelib) / "playwright"
        incomplete.mkdir()
        (incomplete / "__init__.py").write_text("")
        marker = runtime / "installation.json"
        marker.write_text(json.dumps({**json.loads(marker.read_text()), "with_web": True}))
        before = marker.read_bytes()
        updated = subprocess.run(args + ["--upgrade", "--code-only"], capture_output=True, text=True)
        self.assertEqual(updated.returncode, 1)
        self.assertIn("Playwright", json.loads(updated.stdout)["message"])
        self.assertEqual(marker.read_bytes(), before)
        self.assertTrue(json.loads(subprocess.check_output([python, "-I", "-m", "notetofilm_cli"]))["fixture"])

    @unittest.skipIf(os.name == 'nt', 'POSIX runtime rollback proof')
    def test_failed_code_only_upgrade_restores_package_and_installation_record(self):
        source=fixture_source(self.tmp_path);runtime=self.tmp_path/'runtime'
        args=[sys.executable,str(source/'scripts/install.py'),'--runtime-only','--runtime-dir',str(runtime)]
        first=subprocess.run(args,capture_output=True,text=True,check=True)
        command=json.loads(first.stdout)['ntf_command']
        marker=(runtime/'installation.json').read_bytes()
        (source/'runtime/notetofilm_cli/cli.py').write_text('raise RuntimeError("fixture startup failure")\n')
        failed=subprocess.run(args+['--upgrade','--code-only'],capture_output=True,text=True)
        self.assertEqual(failed.returncode,1)
        self.assertEqual((runtime/'installation.json').read_bytes(),marker)
        restored=subprocess.run([command,'install-info'],capture_output=True,text=True,check=True)
        self.assertTrue(json.loads(restored.stdout)['fixture'])

    def test_nested_private_files_are_excluded_from_package_and_install_copy(self):
        source = fixture_source(self.tmp_path)
        private_paths = ('docs/gateway.private.json', '.agents/skills/notetofilm-compose/references/route.local.json',
                         'runtime/notetofilm_cli/credentials.json', 'docs/private/options.json',
                         'runtime/notetofilm_cli/token.key', '.agents/skills/notetofilm-direct/.env.test')
        for name in private_paths:
            path = source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('LOCAL_ONLY_FIXTURE')
        output = self.tmp_path / 'private-exclusion.zip'
        load_script('package').build(source, output)
        with zipfile.ZipFile(output) as archive:
            self.assertFalse(any('LOCAL_ONLY_FIXTURE' in archive.read(name).decode('utf-8', errors='ignore') for name in archive.namelist()))
        copied = self.tmp_path / 'copy'
        shutil.copytree(source, copied, ignore=load_script('install').ignore_generated)
        self.assertTrue(all(not (copied / name).exists() for name in private_paths))


if __name__ == "__main__":
    unittest.main()
