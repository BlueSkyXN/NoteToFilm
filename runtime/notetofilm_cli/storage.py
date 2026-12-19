"""工程逻辑体积和合成临时文件。只处理已登记版本中能由时间表确定的输出。"""
from __future__ import annotations

from contextlib import nullcontext
import os
from pathlib import Path
import re
import stat

from .errors import NTFError
from .io import file_digest, project_lock, read_json
from .trace import load_render


def _temporary(timeline, reuse):
    """与 compose 的写入分支对应。picture.mov 和 scene.mov 始终留给返修。"""
    output = timeline["output"]
    dual = output.get("audio_tracks") == "dual"
    cached = set(reuse.get("scene", [])) | set(reuse.get("picture", []))
    transition = False
    for i, scene in enumerate(timeline["scenes"]):
        folder = f"segments/scene_{i:04d}"
        transition |= scene.get("transition", {}).get("type", "cut") != "cut"
        if scene["id"] not in cached:
            yield f"{folder}/visuals.txt"
            for j in range(len(scene["visuals"])):
                yield f"{folder}/visual_{j:04d}.mov"
        if dual:
            yield f"{folder}/native.txt"
            yield f"{folder}/native.wav"
            for j in range(len(scene["visuals"])):
                yield f"{folder}/native_{j:04d}.wav"
    yield "segments/joined.mov" if transition else "segments/scenes.txt"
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
    for name in _temporary(timeline, record.get("reuse", {})):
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


def _references(root, files, state, skipped):
    """只读工程记录和编辑清单，保留直接引用、历史输入和链接指向的文件。"""
    references = set()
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

    def visit(value):
        if isinstance(value, dict):
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)
        elif isinstance(value, str) and "renders" in value.casefold():
            # 绝对路径可能来自搬家前的工程。按 renders/ 之后的相对路径保护同一份文件。
            normal = os.path.normpath(value.replace("\\", "/")).replace("\\", "/").casefold()
            start = normal.rfind("renders/")
            if start >= 0:
                references.add(normal[start:])

    visit(state)
    for name in skipped:
        path = root / name
        try:
            target = path.resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        if target.is_relative_to(root):
            alias = target.relative_to(root).as_posix().casefold()
            references.add(alias)
            if target.is_dir() and alias.startswith("renders/"):
                references.update(p.casefold() for p in files if p.casefold().startswith(alias + "/"))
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
    return references, sorted(invalid)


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
        expected = {base + name: "temporary" for name in _temporary(timeline, record.get("reuse", {}))}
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


def _scan(project, *, details=False, render_id=None):
    root = project.root
    files, skipped = _inventory(root)
    if "state.json" not in files:
        raise NTFError("storage_invalid", "请恢复工程内的 state.json 普通文件。")
    state = project.state
    if (not isinstance(state, dict) or state.get("schema_version") != 1
            or any(not isinstance(state.get(k), dict) for k in ("renders", "assets", "attempts", "actions"))):
        raise NTFError("storage_invalid", "请运行 ntf check 检查合成、素材和尝试记录。")
    renders = state["renders"]
    if render_id is not None and render_id not in renders:
        raise NTFError("storage_render_missing", "请用 ntf trace PROJECT 核对合成 ID。")
    references, invalid = _references(root, files, state, skipped)
    registered = {a["path"] for a in state["assets"].values() if isinstance(a, dict) and isinstance(a.get("path"), str)}
    deliveries, expected, blocked = set(), {}, []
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
    if details:
        result["entries"] = rows
    return result, candidates


def storage_project(project, *, details=False):
    return _scan(project, details=details)[0]


def clean_project(project, *, render_id=None, apply=False):
    if apply and (project.root / ".ntf.lock").is_symlink():
        raise NTFError("storage_invalid", "工程锁不能是符号链接，请核对工程路径。")
    with project_lock(project.root) if apply else nullcontext():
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
