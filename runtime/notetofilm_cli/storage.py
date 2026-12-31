"""工程逻辑体积和合成临时文件。只处理已登记版本中能由时间表确定的输出。"""
from __future__ import annotations

from contextlib import nullcontext
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import stat

from .errors import NTFError
from .io import file_digest, project_lock, read_json
from .segments import POOL, cache_name, cache_references
from .trace import load_render


def _temporary(timeline, reuse, index):
    """与 compose 的写入分支对应。旧版镜头和共享缓存均不属于合成临时文件。"""
    output = timeline["output"]
    dual = output.get("audio_tracks") == "dual"
    cached = set(reuse.get("scene", [])) | set(reuse.get("picture", []))
    sound_hits = set(reuse.get("scene", [])) | set(reuse.get("audio", []))
    transition = False
    audio_formats = set()
    for i, scene in enumerate(timeline["scenes"]):
        folder = f"segments/scene_{i:04d}"
        transition |= scene.get("transition", {}).get("type", "cut") != "cut"
        if scene["id"] not in cached:
            yield f"{folder}/visuals.txt"
            for j in range(len(scene["visuals"])):
                yield f"{folder}/visual_{j:04d}.mov"
        entry = index.get(scene["id"], {})
        if entry.get("format") == 2 and cache_name(entry, "audio"):
            audio_formats.add(entry.get("audio_format", "wav"))
        if (entry.get("format") == 2 and scene["id"] not in sound_hits
                and scene.get("audio_policy") in ("native", "mix")):
            yield f"{folder}/source/native.txt"
            if scene["audio_policy"] == "mix":
                yield f"{folder}/source/native.wav"
            for j in range(len(scene["visuals"])):
                yield f"{folder}/source/native_{j:04d}.wav"
        if dual:
            yield f"{folder}/native.txt"
            yield f"{folder}/native.wav"
            for j in range(len(scene["visuals"])):
                yield f"{folder}/native_{j:04d}.wav"
    yield "segments/joined.mov" if transition else "segments/scenes.txt"
    if not transition and len(audio_formats) > 1:
        yield "segments/mixed_full.wav"
    if dual:
        yield "segments/native_full.wav"
    pillow = output.get("selected_text_renderer") == "pillow"
    embed = output.get("subtitles_mode") == "embed" and (timeline.get("subtitles") or timeline.get("native_subtitles"))
    if pillow or embed:
        yield "video.partial.mp4"
    if pillow and embed:
        yield "video.text.partial.mp4"


def _identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)


def _remove(root, files):
    removed = []
    issues = []
    for name, before in files.items():
        target = root / name
        try:
            current = target.lstat()
            if (not stat.S_ISREG(current.st_mode) or current.st_nlink != 1
                    or _identity(current) != _identity(before) or target.resolve(strict=True) != target):
                issues.append({"path": name, "reason": "changed"})
                continue
            target.unlink()
            removed.append(name)
        except (OSError, RuntimeError) as exc:
            issues.append({"path": name, "reason": type(exc).__name__})
    return {"removed_files": len(removed), "removed_bytes": sum(files[p].st_size for p in removed), "issues": issues}


def finish_render(directory, timeline, record):
    """只在新目录成功登记后收尾。清理失败的文件可以稍后再检查。"""
    files = {}
    issues = []
    for name in _temporary(timeline, record.get("reuse", {}), record.get("segment_cache", {})):
        try:
            files[name] = (directory / name).lstat()
        except FileNotFoundError:
            continue
        except OSError as exc:
            issues.append({"path": name, "reason": type(exc).__name__})
    result = _remove(directory, files)
    result["issues"].extend(issues)
    return result


def _inventory(root):
    files, skipped = {}, []

    def failed(error):
        raise NTFError("storage_unreadable", "无法完整盘点工程，请检查目录和读取权限。") from error

    for directory, folders, names in os.walk(root, onerror=failed):
        for item in sorted(folders + names):
            path = Path(directory) / item
            name = path.relative_to(root).as_posix()
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode):
                skipped.append(name)
                if item in folders:
                    folders.remove(item)
            elif stat.S_ISREG(info.st_mode):
                files[name] = info
            elif not stat.S_ISDIR(info.st_mode):
                skipped.append(name)
    return files, skipped


def _references(root, files, state, skipped, *, frame_prefix=None):
    """只读工程记录和编辑清单，保留直接引用、历史输入和链接指向的文件。"""
    references = set()
    render_root_names = set()
    project_dir = PurePosixPath()
    directory_links = {root.as_posix().casefold(): {root.as_posix(): project_dir}}
    tmp_references = set()
    invalid = []
    documents = {"project.json", "workflow.json"}
    for name in [*files, *skipped]:
        editable = name.endswith(".json") and name != "state.json" and ("/" not in name or name.startswith("edit/"))
        snapshot = re.fullmatch(r"renders/[^/]+/inputs\.json|work/[^/]+/request\.json", name)
        if editable or snapshot or name == "sources/index.json":
            documents.add(name)
    for rid in state["renders"]:
        if re.fullmatch(r"r_[0-9a-f]{12}", rid):
            documents.add(f"renders/{rid}/inputs.json")

    def matches_render(value, candidate):
        # 只用盘点结果还原路径。遇到 .. 时，上一级是前一段链接目标的父目录。
        paths = {project_dir}
        for part in PurePosixPath(value).parts:
            if part == "..":
                paths = {p.parent for p in paths if p != project_dir}
                continue
            children = set()
            for path in paths:
                child = path / part
                name = child.as_posix()
                folded = name.casefold()
                links = directory_links.get(folded)
                if not links:
                    children.add(child)
                elif name in links:
                    children.add(links[name])
                else:
                    # 没有精确拼写时保留大小写等价的已知目标，不按盘点顺序挑一个。
                    children.update(links.values())
                    # candidate 已在普通文件清单中，其本身和各级目录也是真实路径。
                    if folded == candidate or candidate.startswith(folded + "/"):
                        children.add(PurePosixPath(folded))
            paths = children
        return any(p.as_posix().casefold() == candidate for p in paths)

    def visit(value):
        if isinstance(value, dict):
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)
        elif isinstance(value, str):
            if "/" not in value and "\\" not in value:
                return
            raw = value.replace("\\", "/")
            lower = raw.casefold()
            if not (frame_prefix or "renders" in lower or "cache" in lower or (render_root_names and "r_" in lower)):
                return
            # 绝对路径可能来自搬家前的工程。
            normal = os.path.normpath(raw).replace("\\", "/").casefold()
            if frame_prefix:
                if normal.startswith(frame_prefix):
                    references.add(normal)
                elif normal.startswith("/") or PureWindowsPath(normal).is_absolute():
                    start = normal.rfind("/" + frame_prefix)
                    if start >= 0:
                        references.add(normal[start + 1:])
                return
            if render_root_names:
                # 规范化路径只预筛候选，核对目录链接时保留原始拼写和父级步骤。
                parent, marker, rest = normal.rpartition("/r_")
                candidate = "renders" + marker + rest
                if marker and candidate in files and parent.rsplit("/", 1)[-1] in render_root_names:
                    if matches_render(raw, candidate):
                        references.add(candidate)
                    elif lower.startswith("/tmp/") and matches_render("/private" + raw, candidate):
                        tmp_references.add(candidate)
            for prefix in ("renders/", POOL.as_posix() + "/"):
                start = normal.rfind(prefix)
                if start >= 0:
                    references.add(normal[start:])

    for name in skipped:
        path = root / name
        try:
            target = path.resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        if target.is_relative_to(root):
            relative = target.relative_to(root).as_posix()
            alias = relative.casefold()
            references.add(alias)
            if target.is_dir():
                if not frame_prefix:
                    directory_links.setdefault(name.casefold(), {})[name] = PurePosixPath(relative)
                    # 盘点不进入目录链接，因此链接的工程内上级都是已知普通目录。
                    for parent in PurePosixPath(name).parents[:-1]:
                        spelling = parent.as_posix()
                        directory_links.setdefault(spelling.casefold(), {})[spelling] = parent
                    if alias == "renders":
                        render_root_names.add(path.name.casefold())
                if alias.startswith(("renders/", "cache")):
                    references.update(p.casefold() for p in files if p.casefold().startswith(alias + "/"))

    # 只排除可重建的缓存索引。被用作正式输入的同一文件仍然受保护。
    visit({k: v for k, v in state.items() if k != "renders"})
    for record in state["renders"].values():
        if isinstance(record, dict):
            visit({k: v for k, v in record.items() if k != "segment_cache"})
    seen = set()
    while documents:
        name = documents.pop()
        if name in seen:
            continue
        seen.add(name)
        if name not in files:
            invalid.append(name)
            continue
        try:
            data = read_json(root / name)
            visit(data)
        except (NTFError, RecursionError):
            invalid.append(name)
            continue
        if name.endswith("/inputs.json") and isinstance(data, dict):
            manifest_path = data.get("manifest_path")
            if isinstance(manifest_path, str) and (manifest_path in files or manifest_path in skipped):
                documents.add(manifest_path)
    # 仅当已盘点的目标经 /private/tmp 能匹配时，核对一次 macOS 的固定链接。
    if tmp_references:
        try:
            if os.readlink("/tmp") in ("private/tmp", "/private/tmp"):
                references.update(tmp_references)
        except OSError:
            pass
    return references, sorted(invalid)


def require_unused_frame_directory(project, directory):
    """帧可能未经素材登记，直接经分镜、编辑清单或历史快照进入合成。"""
    files, skipped, state = _read_project(project)
    prefix = directory.relative_to(project.root).as_posix().casefold() + "/"
    references, invalid = _references(project.root, files, state, skipped, frame_prefix=prefix)
    candidates = {name.casefold() for name in files if name.casefold().startswith(prefix)}
    used = sorted(references & (candidates | {prefix[:-1]}))
    if used or invalid:
        raise NTFError("output_input_collision", "目录中有工程引用，或无法核对全部记录。请换一个空目录抽帧。",
                       {"references": used[:10], "unreadable_records": invalid[:10]})


def _render_files(project, renders, rid, files):
    record = renders[rid]
    base = f"renders/{rid}/"
    if (not re.fullmatch(r"r_[0-9a-f]{12}", rid) or not isinstance(record, dict)
            or record.get("id") != rid or record.get("rendered") is not True
            or record.get("video_path") != base + "video.mp4"
            or record.get("timeline_path") != base + "timeline.json"):
        return {}, "not_completed"
    for name in ("video.mp4", "inputs.json", "timeline.json"):
        path = base + name
        if path not in files or not files[path].st_size:
            return {}, "missing_render_file"
    try:
        _, timeline, snapshot = load_render(project, renders, rid)
        if (not snapshot or timeline.get("status") != "rendered" or not record.get("scenes")
                or any(not isinstance(scene.get("visuals"), list) or not scene["visuals"] for scene in timeline["scenes"])):
            return {}, "invalid_render"
        if files[base + "video.mp4"].st_size != record["media"]["size_bytes"]:
            return {}, "render_modified"
        hashes = record.get("artifact_sha256")
        if hashes:
            for name in ("timeline.json", "inputs.json", "video.mp4"):
                path = base + name
                if hashes.get(path) != file_digest(project.root / path):
                    return {}, "render_modified"
        expected = {base + name: "temporary" for name in _temporary(timeline, record.get("reuse", {}), record.get("segment_cache", {}))}
        for i, scene in enumerate(timeline["scenes"]):
            entry = record.get("segment_cache", {}).get(scene["id"], {})
            for layer in ("picture", "scene"):
                indexed = entry.get("index") == i and entry.get(layer + "_sha256")
                expected[f"{base}segments/scene_{i:04d}/{layer}.mov"] = "cache" if indexed else "unindexed_segments"
        return expected, None
    except (NTFError, OSError, TypeError, ValueError, KeyError, AttributeError, OverflowError):
        return {}, "invalid_render"


def _category(name, deliveries, registered, attempts):
    if name in deliveries:
        return "delivery"
    if name in registered or name.startswith("assets/"):
        return "assets"
    if name.startswith("sources/"):
        return "sources"
    if name.startswith("work/"):
        return "attempts" if name.split("/")[1] in attempts else "work"
    if name in ("project.json", "workflow.json", "storyboard.json", "state.json", ".ntf.lock", "materials.md"):
        return "records"
    if re.fullmatch(r"renders/[^/]+/((inputs|timeline)\.json|(native_)?subtitles\.srt)", name):
        return "records"
    return "other"


def _count(totals, key, size):
    row = totals.setdefault(key, {"files": 0, "bytes": 0})
    row["files"] += 1
    row["bytes"] += size


def _read_project(project):
    root = project.root
    files, skipped = _inventory(root)
    if "state.json" not in files:
        raise NTFError("storage_invalid", "请恢复工程内的 state.json 普通文件。")
    state = project.state
    if (not isinstance(state, dict) or state.get("schema_version") != 1
            or any(not isinstance(state.get(k), dict) for k in ("renders", "assets", "attempts", "actions"))):
        raise NTFError("storage_invalid", "请运行 ntf check 检查合成、素材和尝试记录。")
    return files, skipped, state


def _scan(project, *, details=False, render_id=None):
    root = project.root
    files, skipped, state = _read_project(project)
    renders = state["renders"]
    if render_id is not None and render_id not in renders:
        raise NTFError("storage_render_missing", "请用 ntf trace PROJECT 核对合成 ID。")
    references, invalid = _references(root, files, state, skipped)
    registered = {a["path"] for a in state["assets"].values() if isinstance(a, dict) and isinstance(a.get("path"), str)}
    shared = cache_references(renders)
    deliveries, expected, blocked = set(), dict.fromkeys(shared, "cache"), []
    for rid, record in renders.items():
        if isinstance(record, dict) and record.get("rendered"):
            for key in ("video_path", "mp4_path", "subtitles_path", "native_subtitles_path"):
                if isinstance(record.get(key), str):
                    deliveries.add(record[key])
            if isinstance(record.get("stems"), list):
                deliveries.update(s["path"] for s in record["stems"] if isinstance(s, dict) and isinstance(s.get("path"), str))
        if render_id is not None and rid != render_id:
            continue
        paths, reason = _render_files(project, renders, rid, files)
        expected.update(paths)
        if reason and (render_id is not None or not isinstance(record, dict) or record.get("rendered") is not False):
            blocked.append({"render": rid, "reason": reason})
    totals, versions, attempts, candidates, protected, rows = {}, {}, {}, {}, [], []
    current = {row["current_attempt"] for row in state["actions"].values()
               if isinstance(row, dict) and isinstance(row.get("current_attempt"), str)}
    for name, info in sorted(files.items()):
        parts = name.split("/")
        rid = parts[1] if len(parts) >= 3 and parts[0] == "renders" else None
        if render_id is not None and rid != render_id:
            continue
        kind = expected.get(name) or _category(name, deliveries, registered, state["attempts"])
        if kind == "temporary":
            reason = None
            if invalid:
                reason = "incomplete_references"
            elif name.casefold() in references or name in deliveries or name in registered:
                reason = "referenced"
            elif info.st_nlink != 1:
                reason = "linked"
            elif info.st_mtime_ns > files[f"renders/{rid}/timeline.json"].st_mtime_ns:
                reason = "modified"
            if reason:
                kind = "protected"
                protected.append({"path": name, "reason": reason})
            else:
                candidates[name] = info
        _count(totals, kind, info.st_size)
        if rid:
            _count(versions, rid, info.st_size)
            row = versions[rid]
            record = renders.get(rid)
            row["status"] = ("rendered" if record.get("rendered") else "planned") if isinstance(record, dict) else "unregistered"
            row["cleanable_bytes"] = row.get("cleanable_bytes", 0) + (info.st_size if name in candidates else 0)
        # 尝试维度是按目录归集的交叉统计，不能和用途分类再次相加。
        tid = parts[1] if len(parts) >= 3 and parts[0] == "work" else None
        if len(parts) >= 4 and parts[0] == "assets":
            tid = parts[2]
        if tid in state["attempts"]:
            _count(attempts, tid, info.st_size)
            attempts[tid]["current"] = tid in current
        if details:
            rows.append({"path": name, "category": kind, "bytes": info.st_size})
    result = {"categories": totals, "renders": versions, "attempts": attempts,
              "files": sum(t["files"] for t in totals.values()),
              "bytes": sum(t["bytes"] for t in totals.values()), "cleanable_files": len(candidates),
              "cleanable_bytes": sum(i.st_size for i in candidates.values()), "protected": protected,
              "skipped": skipped, "blocked_renders": blocked, "unreadable_records": invalid}
    present = shared.keys() & files.keys()
    audio_formats = {}
    for name in sorted(present):
        if shared[name]["layer"] == "audio":
            _count(audio_formats, shared[name]["audio_format"], files[name].st_size)
    result["shared_cache"] = {"files": len(present), "bytes": sum(files[k].st_size for k in present),
                              "audio_formats": audio_formats,
                              "references": sum(shared[k]["references"] for k in present),
                              "missing_files": len(shared) - len(present)}
    if details:
        result["entries"] = rows
    return result, candidates


def storage_project(project, *, details=False):
    return _scan(project, details=details)[0]


def _write_lock(project, apply):
    if apply and (project.root / ".ntf.lock").is_symlink():
        raise NTFError("storage_invalid", "工程锁不能是符号链接，请核对工程路径。")
    return project_lock(project.root) if apply else nullcontext()


def clean_project(project, *, render_id=None, apply=False):
    with _write_lock(project, apply):
        report, candidates = _scan(project, render_id=render_id)
        result = {"applied": apply, "render": render_id,
                  "candidates": [{"path": name, "bytes": info.st_size} for name, info in candidates.items()],
                  **{k: report[k] for k in ("cleanable_files", "cleanable_bytes", "protected", "skipped",
                                             "blocked_renders", "unreadable_records")}}
        if apply:
            result.update(_remove(project.root, candidates))
            result["verification"] = {"passed": not (result["issues"] or report["unreadable_records"]
                                                       or report["blocked_renders"])}
        return result


def cache_project(project, *, max_bytes=None, apply=False):
    """核验共享缓存。按最后一次登记使用的时间预览回收，显式执行时重查文件身份。"""
    if (max_bytes is not None and max_bytes < 0) or (apply and max_bytes is None):
        raise NTFError("cache_parameters", "请用 --max-bytes 指定非负的目标字节数，先预览再加 --apply。")
    with _write_lock(project, apply):
        files, skipped, state = _read_project(project)
        objects = cache_references(state["renders"])
        references, invalid = _references(project.root, files, state, skipped)
        rows, candidates = [], {}
        total = sum(files[k].st_size for k in objects if k in files)
        remaining = total
        for name in sorted(objects, key=lambda k: (objects[k]["last_rendered_at"], k)):
            item = objects[name]
            info = files.get(name)
            row = {"path": name, **item, "bytes": info.st_size if info else 0}
            rows.append(row)
            if not info:
                row["status"] = "linked" if name in skipped else "missing"
                continue
            try:
                valid = file_digest(project.root / name) == item["sha256"]
            except OSError:
                row["status"] = "unreadable"
                continue
            if not valid:
                row["status"] = "modified"
            elif name.casefold() in references:
                row["status"] = "referenced"
            elif info.st_nlink != 1:
                row["status"] = "linked"
            else:
                row["status"] = "verified"
                if not invalid and max_bytes is not None and remaining > max_bytes:
                    candidates[name] = info
                    remaining -= info.st_size
        report = {"applied": apply, "max_bytes": max_bytes, "bytes": total, "objects": rows,
                  "candidates": list(candidates), "cleanable_bytes": total - remaining,
                  "projected_bytes": remaining, "unreadable_records": invalid}
        if apply:
            report.update(_remove(project.root, candidates))
            report["remaining_bytes"] = total - report["removed_bytes"]
            report["verification"] = {"passed": not invalid and not report["issues"]
                                      and report["remaining_bytes"] <= max_bytes}
        return report
