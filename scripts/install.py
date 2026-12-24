#!/usr/bin/env python3
"""安装 NoteToFilm CLI。只装命令用 --runtime-only，一并安装七个 Skill 用 --skills-dir。"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import uuid
import venv


PLUGIN_NAME = "notetofilm-cli"
LEGACY_PLUGIN = "notetofilm-local"
MODULE = "notetofilm_cli"
LEGACY_MODULE = "notetofilm_local"
SKILL_NAMES = (
    "notetofilm-workflow", "notetofilm-prepare", "notetofilm-direct",
    "notetofilm-image", "notetofilm-video", "notetofilm-audio",
    "notetofilm-compose",
)
SKILL_MARKER = Path("agents/notetofilm-install.json")
RUNTIME_MARKER = Path("installation.json")
SOURCE_ROOT = Path(__file__).resolve().parent.parent


class InstallError(Exception):
    pass


def json_write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def absolute_path(value: str) -> Path:
    # Preserve the final path component so a symlink is not mistaken for an owned directory.
    path = Path(value).expanduser().absolute()
    return path.parent.resolve() / path.name


def owned_target(path: Path, marker: Path, upgrade: bool) -> dict:
    if path.is_symlink():
        raise InstallError(f"安装目标 {path} 是符号链接，请指定实际目录。")
    if path.exists() and not path.is_dir():
        raise InstallError(f"安装目标 {path} 不是目录，请换一个目录。")
    if not path.exists() or not any(path.iterdir()):
        if upgrade:
            raise InstallError(f"找不到原安装 {path}。请核对升级目录；全新安装请去掉 --upgrade。")
        return {}
    try:
        record = json.loads((path / marker).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise InstallError(f"无法确认 {path} 由 NoteToFilm 安装器管理，请指定空目录或检查安装记录。") from None
    if not isinstance(record, dict) or record.get("plugin") not in (PLUGIN_NAME, LEGACY_PLUGIN):
        raise InstallError(f"目录 {path} 属于其他安装，请换一个目录。")
    if not upgrade:
        raise InstallError(f"已在 {path} 安装 NoteToFilm 组件。要更新此目录，请加 --upgrade。")
    return record


def check_pairing(record: dict, runtime_dir: Path, skills_dir: Path | None) -> None:
    if record.get("runtime_dir") != str(runtime_dir):
        raise InstallError("运行目录与安装记录不符，请用原来的 --runtime-dir 升级。")
    if record.get("runtime_only") is not (skills_dir is None):
        raise InstallError("升级须沿用原安装方式。整套安装请指定原 --skills-dir，仅命令安装请使用 --runtime-only。")
    expected = str(skills_dir) if skills_dir else None
    if record.get("skills_dir") != expected or record.get("skills") != (list(SKILL_NAMES) if skills_dir else []):
        raise InstallError("Skill 目录或清单与原安装不符，请核对 --skills-dir 和 --runtime-dir。")


def skill_digest(folder: Path) -> str:
    """包含用户新增的文件。符号链接只记录链接本身。"""
    digest = hashlib.sha256()
    for path in sorted(folder.rglob("*")):
        name = path.relative_to(folder).as_posix()
        if path.is_symlink():
            content = "link:" + os.readlink(path)
        elif path.is_file():
            with path.open("rb") as stream:
                content = hashlib.file_digest(stream, "sha256").hexdigest()
        elif path.is_dir():
            content = "directory"
        else:
            raise InstallError(f"请先移出无法备份的特殊文件 {path}。")
        digest.update(json.dumps([name, content]).encode("ascii"))
    return digest.hexdigest()


def backup_skills(runtime_dir: Path, backups: list[tuple[Path, Path]], record: dict) -> dict:
    # 比较已移到暂存区的原件。旧安装没有摘要，按可能有改动处理。
    hashes = record.get("skill_digests") or {}
    changed = {target.name: backup / "contents" for target, backup in backups
               if target != runtime_dir and skill_digest(backup / "contents") != hashes.get(target.name)}
    if not changed:
        return {}
    with tempfile.NamedTemporaryFile(dir=runtime_dir.parent, prefix="notetofilm-skills-", suffix=".tar.gz",
                                     delete=False) as stream:
        path = Path(stream.name)
        try:
            with tarfile.open(fileobj=stream, mode="w:gz", dereference=False) as archive:
                for name, source in changed.items():
                    archive.add(source, arcname=name)
        except BaseException:
            stream.close()
            path.unlink(missing_ok=True)
            raise
    return {"skills_backup": str(path), "backed_up_skills": list(changed)}


def reject_source_symlinks(root: Path) -> None:
    for path in root.rglob("*"):
        if path.is_symlink():
            raise InstallError(f"源码中含有符号链接 {path.relative_to(SOURCE_ROOT)}，请使用完整的源码包。")


def ignore_generated(_path: str, names: list[str]) -> set[str]:
    local_names = {"local", "private", "secrets", "credentials"}
    patterns = (".env*", "*.private.*", "*.local.*", "*.key", "*.pem", "*.p12", "*.pfx", "credentials.json", "secrets.json")
    return {name for name in names if name in {"__pycache__", ".pytest_cache", ".DS_Store"}
            or name.endswith((".pyc", ".pyo")) or name.lower() in local_names
            or any(fnmatch.fnmatch(name.lower(), pattern) for pattern in patterns)}


def runtime_sources() -> list[Path]:
    """安装入口与兼容层作为同一个版本交付。"""
    sources = [SOURCE_ROOT / "runtime" / name for name in (MODULE, LEGACY_MODULE)]
    for source in sources:
        reject_source_symlinks(source)
        required = ("__init__.py", "__main__.py", "cli.py") if source.name == MODULE else ("__init__.py", "__main__.py")
        for name in required:
            if not (source / name).is_file():
                raise InstallError(f"NoteToFilm CLI 源码缺少 {source.name}/{name}，请重新解压完整的源码包。")
    return sources


def run_checked(args: list[str], label: str) -> str:
    # 子进程都是独立环境的 Python。-I 会忽略 PYTHONUTF8，需同时约定写端和读端的编码。
    completed = subprocess.run([args[0], "-X", "utf8", *args[1:]], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               encoding="utf-8", errors="replace", check=False)
    if completed.returncode:
        # Do not echo package-index URLs or environment-derived connection strings.
        raise InstallError(f"{label}失败，退出码为 {completed.returncode}。")
    return completed.stdout.strip()


def check_dependencies(python: Path, *, with_audio: bool, with_render: bool, with_web: bool) -> None:
    checks = (
        (with_audio, "Edge TTS", "import edge_tts"),
        (with_render, "Pillow", "import PIL"),
        (with_web, "Playwright", "from playwright.sync_api import sync_playwright"),
    )
    for enabled, name, statement in checks:
        if enabled:
            run_checked([str(python), "-I", "-c", statement], f"检查 CLI 环境中的 {name}")


def same_command(command: Path, shortcut: Path) -> bool:
    if shortcut == command:
        return True
    if shortcut.is_symlink():
        # 升级过程中目标可能暂时移走，按直接指向的路径识别自己的链接。
        return os.name != "nt" and Path(os.path.abspath(shortcut.parent / os.readlink(shortcut))) == command
    return (os.name == "nt" and shortcut.is_file() and command.is_file()
            and shortcut.stat().st_size == command.stat().st_size and shortcut.read_bytes() == command.read_bytes())


def command_paths(runtime_dir: Path, bin_dir: Path | None, skills_dir: Path | None) -> tuple[Path, Path | None]:
    command = runtime_dir / "bin" / ("ntf.cmd" if os.name == "nt" else "ntf")
    if bin_dir is None:
        return command, None
    shortcut = bin_dir.resolve() / command.name
    if shortcut != command and any(root and shortcut.is_relative_to(root) for root in (SOURCE_ROOT, runtime_dir, skills_dir)):
        raise InstallError("--bin-dir 请选源码、运行环境和技能目录之外的命令目录。")
    if shortcut.parent.exists() and not shortcut.parent.is_dir():
        raise InstallError(f"--bin-dir 需要目录，请检查 {shortcut.parent}。")
    if os.path.lexists(shortcut) and not same_command(command, shortcut):
        raise InstallError(f"命令已被占用，未覆盖 {shortcut}。请换一个 --bin-dir 或省略此选项后使用 ntf_command。")
    return command, shortcut


def windows_launcher(python: Path) -> bytes:
    # 批处理文件逐行读取。先切换代码页，再读取含中文路径的行，结束时还原调用方的代码页。
    path = str(python).replace("%", "%%")
    return ("@setlocal DisableDelayedExpansion\r\n"
            "@set \"_NTF_CP=\"\r\n"
            "@for /f \"tokens=2 delims=:\" %%P in ('chcp') do @set \"_NTF_CP=%%P\"\r\n"
            "@chcp 65001 >nul\r\n"
            f'@"{path}" -I -X utf8 -m notetofilm_cli %*\r\n'
            "@set \"_NTF_STATUS=%errorlevel%\"\r\n"
            "@if defined _NTF_CP chcp %_NTF_CP% >nul\r\n"
            "@exit /b %_NTF_STATUS%\r\n").encode("utf-8")


def write_windows_shortcut(shortcut: Path, payload: bytes, previous: bytes | None) -> None:
    if previous is None:
        stream = shortcut.open("xb")
        try:
            with stream:
                stream.write(payload)
        except BaseException:
            shortcut.unlink(missing_ok=True)
            raise
        return
    with tempfile.TemporaryDirectory(prefix=".ntf-bin-", dir=shortcut.parent) as tmp:
        staged = Path(tmp) / shortcut.name
        staged.write_bytes(payload)
        if shortcut.is_symlink() or not shortcut.is_file() or shortcut.read_bytes() != previous:
            raise InstallError(f"升级期间命令发生变化，未覆盖 {shortcut}。请检查 --bin-dir。")
        staged.replace(shortcut)


def expose_command(command: Path, shortcut: Path | None, previous: bytes | None = None) -> None:
    if shortcut is None:
        return
    if not command.is_file():
        raise InstallError(f"找不到 {command}，请用 --upgrade 完整升级运行环境。")
    if same_command(command, shortcut):
        return
    shortcut.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        # Windows 的普通用户可能没有创建符号链接的权限。
        write_windows_shortcut(shortcut, command.read_bytes(), previous)
    else:
        shortcut.symlink_to(command)


def write_runtime_reference(skill: Path, command: Path, python: Path, locations: dict[str, str], version: str) -> None:
    source = (SOURCE_ROOT / "shared/runtime.md").read_text(encoding="utf-8")
    data = {
        "plugin": PLUGIN_NAME,
        "version": version,
        "ntf_command": str(command),
        "python_module_argv": [str(python), "-I", "-m", "notetofilm_cli"],
        "skill_locations": locations,
    }
    text = "# 已安装的 NoteToFilm CLI\n\n使用下面的实际位置。调用时把命令与参数作为独立参数传入。\n\n```json\n"
    text += json.dumps(data, ensure_ascii=False, indent=2) + "\n```\n\n"
    text += source.split("\n", 1)[1]
    (skill / "references/runtime.md").write_text(text, encoding="utf-8")


def write_metadata(directory: Path, version: str, extras: dict) -> None:
    directory.mkdir()
    metadata = f"Metadata-Version: 2.1\nName: notetofilm-cli\nVersion: {version}\nRequires-Python: >=3.11\n"
    for extra, requirements in extras.items():
        metadata += f'Provides-Extra: {extra}\n'
        metadata += ''.join(f'Requires-Dist: {requirement}; extra == "{extra}"\n' for requirement in requirements)
    (directory/'METADATA').write_text(metadata,encoding='utf-8')
    (directory/'INSTALLER').write_text('notetofilm-cli-isolated-installer\n',encoding='utf-8')
    (directory/'entry_points.txt').write_text('[console_scripts]\nntf = notetofilm_cli.cli:main\n',encoding='utf-8')
    (directory/'RECORD').write_text('',encoding='utf-8')


def update_runtime_code(runtime_dir: Path, command: Path, shortcut: Path | None) -> dict:
    """Replace owned CLI code and package metadata while preserving its interpreter and dependencies."""
    if runtime_dir == SOURCE_ROOT or runtime_dir in SOURCE_ROOT.parents or SOURCE_ROOT in runtime_dir.parents:
        raise InstallError('请用 --runtime-dir 指定已有的 CLI 安装目录，安装目录和源码目录不能重叠。')
    record = owned_target(runtime_dir, RUNTIME_MARKER, True)
    check_pairing(record, runtime_dir, None)
    marker=runtime_dir/RUNTIME_MARKER
    previous_marker=marker.read_bytes()
    python=runtime_dir/'venv'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    if not python.is_file(): raise InstallError('找不到已安装的 Python 解释器，请移除 --code-only 并用 --upgrade 完整升级。')
    location=json.loads(run_checked([str(python),'-I','-c',
        'import json,sys,sysconfig; print(json.dumps({"purelib":sysconfig.get_path("purelib"),"prefix":sys.prefix}))'],
        '检查已安装的 CLI 环境'))
    purelib=Path(location['purelib']).resolve()
    if not purelib.is_relative_to(runtime_dir.resolve()) or Path(location['prefix']).resolve() != (runtime_dir/'venv').resolve():
        raise InstallError('解释器不属于当前安装目录，请检查 --runtime-dir。')
    migrating = record["plugin"] == LEGACY_PLUGIN
    previous = LEGACY_MODULE if migrating else MODULE
    installed = [purelib / previous]
    if not migrating and os.path.lexists(purelib / LEGACY_MODULE):
        installed.append(purelib / LEGACY_MODULE)
    if any(p.is_symlink() or not p.is_dir() for p in installed):
        raise InstallError("已安装的 CLI 包缺失或指向符号链接，请检查 --runtime-dir 后用 --upgrade 完整升级。")
    if migrating and (os.path.lexists(purelib / MODULE) or any(purelib.glob(f"{MODULE}-*.dist-info"))):
        raise InstallError("旧环境中已有单独的 notetofilm-cli 安装，请先核对运行目录。")
    manifest=json.loads((SOURCE_ROOT/'plugin.json').read_text(encoding='utf-8'))
    project=tomllib.loads((SOURCE_ROOT/'pyproject.toml').read_text(encoding='utf-8'))['project']
    if manifest.get('name') != PLUGIN_NAME or project.get('name') != PLUGIN_NAME or project['version'] != manifest['version']:
        raise InstallError('请核对 pyproject.toml 和 plugin.json 中的 NoteToFilm CLI 名称与版本。')
    version=manifest['version']
    sources = runtime_sources()
    old_metadata=list(purelib.glob(f'{previous}-*.dist-info'))
    if any(p.is_symlink() or not p.is_dir() for p in old_metadata):
        raise InstallError('请检查 Python 包的 .dist-info 目录，升级时不能使用文件或符号链接。')
    new_metadata=purelib/f'notetofilm_cli-{version}.dist-info'
    backup=runtime_dir/'code-backups'/('code_'+uuid.uuid4().hex[:12])
    installed_new=[];moved=[]
    with tempfile.TemporaryDirectory(prefix='.ntf-code-update-',dir=purelib) as temporary:
        staging=Path(temporary)
        for source in sources:
            shutil.copytree(source, staging / source.name, ignore=ignore_generated)
        write_metadata(staging/'new-metadata',version,project.get('optional-dependencies',{}))
        old=staging/'previous';old.mkdir()
        (old/'installation.json').write_bytes(previous_marker)
        try:
            for target in [*installed,*old_metadata]:
                saved=old/target.name;target.rename(saved);moved.append((target,saved))
            for source in sources:
                target = purelib / source.name
                (staging / source.name).rename(target)
                installed_new.append(target)
            (staging/'new-metadata').rename(new_metadata);installed_new.append(new_metadata)
            run_checked([str(python),'-I','-m','notetofilm_cli','--help'],'启动升级后的 NoteToFilm CLI')
            if migrating:
                run_checked([str(python), '-I', '-m', LEGACY_MODULE, '--help'], '检查旧版 ntf 入口')
            check_dependencies(python, with_audio=record.get('with_audio', False),
                               with_render=record.get('with_render', False), with_web=record.get('with_web', False))
            updated={**record,'plugin':PLUGIN_NAME,'version':version,'last_update':'code_only'}
            json_write(marker,updated)
            backup.parent.mkdir(exist_ok=True)
            old.rename(backup)
            try:
                expose_command(command, shortcut)
            except BaseException:
                backup.rename(old)
                raise
        except BaseException:
            for target in reversed(installed_new):
                if target.exists(): shutil.rmtree(target)
            for target,saved in reversed(moved):
                if saved.exists(): saved.rename(target)
            marker.write_bytes(previous_marker)
            raise
    return {'status':'updated',**updated,'environment_reused':True,'dependencies_changed':False,
            'backup':str(backup),'client_registration':'none'}


def selected_dependencies(extras: dict, *, with_audio: bool, with_render: bool, with_web: bool) -> list[str]:
    """Requirements for the optional features the user asked to install."""
    dependencies = []
    for name, enabled in (('audio', with_audio), ('render', with_render), ('web', with_web)):
        if enabled:
            if not extras.get(name):
                raise InstallError(f'pyproject.toml 缺少 {name} 可选依赖声明，请检查源码包。')
            dependencies.extend(extras[name])
    return dependencies


def install(skills_dir: Path | None, runtime_dir: Path, *, upgrade: bool, with_audio: bool | None = None,
            with_render: bool | None = None, with_web: bool | None = None, runtime_only: bool = False,
            code_only: bool = False, bin_dir: Path | None = None) -> dict:
    command, shortcut = command_paths(runtime_dir, bin_dir, skills_dir)
    python = runtime_dir / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    entry = {"python_module_argv": [str(python), "-I", "-m", "notetofilm_cli"]}
    if shortcut is not None:
        entry["bin_command"] = str(shortcut)
    if code_only:
        if not upgrade or not runtime_only or skills_dir is not None or any(
                value is not None for value in (with_audio, with_render, with_web)):
            raise InstallError('请将 --code-only 与 --runtime-only --upgrade 一起使用，并移除 --skills-dir、--with-* 和 --without-*。')
        return {**update_runtime_code(runtime_dir, command, shortcut), **entry}
    previous = None
    if (os.name == "nt" and upgrade and shortcut is not None and shortcut != command
            and shortcut.is_file() and command.is_file()):
        # command_paths 已核对外部入口归属。安装结束时只允许替换这个版本。
        previous = command.read_bytes()
    if sys.version_info < (3, 11):
        raise InstallError("请使用 Python 3.11 或更高版本运行安装器。")
    if not runtime_only and skills_dir is None:
        raise InstallError("只安装 NoteToFilm CLI 请加 --runtime-only，同时安装七个 Skill 请指定 --skills-dir。")
    if runtime_only and skills_dir is not None:
        raise InstallError("--runtime-only 和 --skills-dir 只能选一个。")
    skill_names = () if runtime_only else SKILL_NAMES
    if skills_dir is not None and (skills_dir == runtime_dir or skills_dir in runtime_dir.parents or runtime_dir in skills_dir.parents):
        raise InstallError("请为 --skills-dir 和 --runtime-dir 选择互不嵌套的两个目录。")
    for target in [p for p in (skills_dir, runtime_dir) if p is not None]:
        if target == SOURCE_ROOT or target in SOURCE_ROOT.parents or SOURCE_ROOT in target.parents:
            raise InstallError("请把 NoteToFilm CLI 和 Skill 安装到源码目录以外，安装目录也不能包含源码目录。")
    if skills_dir is not None and (skills_dir.is_symlink() or (skills_dir.exists() and not skills_dir.is_dir())):
        raise InstallError("请用 --skills-dir 指定实际目录，避免使用文件或符号链接。")
    manifest = json.loads((SOURCE_ROOT / "plugin.json").read_text(encoding="utf-8"))
    if manifest.get("name") != PLUGIN_NAME:
        raise InstallError("请检查源码包中 plugin.json 的 name 字段，应为 notetofilm-cli。")
    version = manifest["version"]
    extras = tomllib.loads((SOURCE_ROOT / 'pyproject.toml').read_text(encoding='utf-8'))['project'].get('optional-dependencies', {})
    sources = runtime_sources()
    prior = owned_target(runtime_dir, RUNTIME_MARKER, upgrade)
    if upgrade:
        check_pairing(prior, runtime_dir, skills_dir)
    targets = [runtime_dir]
    for name in skill_names:
        source = SOURCE_ROOT / ".agents/skills" / name
        if not (source / "SKILL.md").is_file():
            raise InstallError(f"找不到 {name} 的 SKILL.md，请检查源码包。")
        reject_source_symlinks(source)
        target = skills_dir / name
        owner = owned_target(target, SKILL_MARKER, upgrade)
        if upgrade and owner.get("runtime_dir") != str(runtime_dir):
            raise InstallError(f"{target} 指向另一套运行环境，请核对原 --skills-dir 和 --runtime-dir。")
        targets.append(target)

    def feature(name: str, choice: bool | None) -> bool:
        enabled = prior.get("with_" + name, False) if choice is None else choice
        if not isinstance(enabled, bool):
            raise InstallError(f"请检查安装记录中的 with_{name}，或用 --with-{name} / --without-{name} 明确选择。")
        return enabled

    with_audio = feature("audio", with_audio)
    with_render = feature("render", with_render)
    with_web = feature("web", with_web)
    dependencies = selected_dependencies(extras, with_audio=with_audio, with_render=with_render, with_web=with_web)

    backups: list[tuple[Path, Path]] = []
    created: list[Path] = []
    saved = {}
    try:
        if skills_dir is not None:
            skills_dir.mkdir(parents=True, exist_ok=True)
        runtime_dir.parent.mkdir(parents=True, exist_ok=True)
        for target in targets:
            if target.exists():
                backup = Path(tempfile.mkdtemp(prefix=f".{target.name}-previous-", dir=target.parent))
                target.rename(backup / "contents")
                backups.append((target, backup))
        if upgrade and skills_dir is not None:
            saved = backup_skills(runtime_dir, backups, prior)

        runtime_dir.mkdir()
        created.append(runtime_dir)
        env_dir = runtime_dir / "venv"
        venv.EnvBuilder(with_pip=bool(dependencies), symlinks=os.name != "nt").create(env_dir)
        purelib = Path(run_checked([str(python), "-I", "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"], "读取 NoteToFilm CLI 的独立 Python 环境")).resolve()
        if not purelib.is_relative_to(runtime_dir.resolve()):
            raise InstallError("Python 环境位于安装目录之外，请检查 --runtime-dir。")
        purelib.mkdir(parents=True, exist_ok=True)
        for source in sources:
            shutil.copytree(source, purelib / source.name, ignore=ignore_generated)
        info_dir = purelib / f"notetofilm_cli-{version}.dist-info"
        write_metadata(info_dir,version,extras)

        command.parent.mkdir()
        if os.name == "nt":
            command.write_bytes(windows_launcher(python))
        else:
            command.write_text(f'#!/bin/sh\nexec {shlex.quote(str(python))} -I -m notetofilm_cli "$@"\n', encoding="utf-8")
            command.chmod(0o755)
        if dependencies:
            run_checked([str(python), "-I", "-m", "pip", "install", "--disable-pip-version-check", "--no-cache-dir", *dependencies], "安装所选的 CLI 依赖")
        check_dependencies(python, with_audio=with_audio, with_render=with_render, with_web=with_web)

        locations = {name: str(skills_dir / name) for name in skill_names}
        record = {"plugin": PLUGIN_NAME, "version": version, "runtime_dir": str(runtime_dir), "ntf_command": str(command)}
        for name in skill_names:
            target = skills_dir / name
            created.append(target)
            shutil.copytree(SOURCE_ROOT / ".agents/skills" / name, target, ignore=ignore_generated)
            write_runtime_reference(target, command, python, locations, version)
            json_write(target / SKILL_MARKER, record)
        json_write(runtime_dir / RUNTIME_MARKER, {**record, "skills_dir": str(skills_dir) if skills_dir else None,
                   "skills": list(skill_names), "with_audio": with_audio, "with_render": with_render, "with_web": with_web,
                   "skill_digests": {name: skill_digest(skills_dir / name) for name in skill_names},
                   "runtime_only": runtime_only})
        # This checks the installed code, not the source checkout.
        run_checked([str(python), "-I", "-m", "notetofilm_cli", "--help"], "启动已安装的 NoteToFilm CLI")
        expose_command(command, shortcut, previous)
    except BaseException:
        for target in reversed(created):
            if target.exists():
                shutil.rmtree(target)
        for target, backup in reversed(backups):
            (backup / "contents").rename(target)
            backup.rmdir()
        if saved:
            Path(saved["skills_backup"]).unlink(missing_ok=True)
        raise
    for _target, backup in backups:
        shutil.rmtree(backup)
    return {"status": "installed", **record, **entry, **saved, "skills_dir": str(skills_dir) if skills_dir else None,
            "skills": list(skill_names), "with_audio": with_audio, "with_render": with_render, "with_web": with_web,
            "client_registration": "none" if runtime_only else "skills_directory_only"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skills-dir", help="在客户端的技能目录安装七个 Skill，保留其他技能")
    parser.add_argument("--runtime-dir", required=True, help="指定 NoteToFilm CLI 的独立安装目录，升级时使用原目录")
    parser.add_argument("--bin-dir", help="在指定目录创建 ntf 快捷入口。选择 PATH 中的目录即可直接运行")
    for name, description in (("audio", "Edge TTS 配音依赖"), ("render", "Pillow 字幕、图文和联系表依赖"),
                              ("web", "Playwright 网页渲染依赖，另需 Chrome 或 Chromium")):
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--with-" + name, action="store_true", default=None, help="安装 " + description)
        group.add_argument("--without-" + name, dest="with_" + name, action="store_false", default=None,
                           help="取消安装 " + description)
    parser.add_argument("--runtime-only", action="store_true", help="只安装 NoteToFilm CLI，跳过七个 Skill")
    parser.add_argument("--upgrade", action="store_true", help="沿用原目录、安装方式和未明确更改的功能，备份改过的 Skill")
    parser.add_argument('--code-only',action='store_true',help='配合 --runtime-only --upgrade 更新 CLI 代码，复用解释器与依赖并备份旧代码')
    args = parser.parse_args(argv)
    try:
        result = install(absolute_path(args.skills_dir) if args.skills_dir else None, absolute_path(args.runtime_dir),
                         upgrade=args.upgrade, with_audio=args.with_audio, with_render=args.with_render,
                         with_web=args.with_web, runtime_only=args.runtime_only, code_only=args.code_only,
                         bin_dir=absolute_path(args.bin_dir) if args.bin_dir else None)
    except (InstallError, OSError, ValueError) as exc:
        print(json.dumps({"status": "error", "code": "installation_failed", "message": str(exc)}, ensure_ascii=os.name == "nt" and not sys.stdout.isatty()))
        return 1
    print(json.dumps(result, ensure_ascii=os.name == "nt" and not sys.stdout.isatty(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
