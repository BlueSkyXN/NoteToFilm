"""按镜头分别匹配画面和声音。工程内按文件内容共享，历史合成保留自己的输入记录。"""
from __future__ import annotations

from functools import cached_property
import os
from pathlib import Path
import re

from .errors import NTFError
from .io import digest, file_digest
from .media import run_media_command
from .project import check_id


POOL = Path("cache/segments")
LAYERS = {"video": ("mov",), "audio": ("wav", "flac")}


def flac_support():
    """FFmpeg 的编解码器和裸 FLAC 封装可以分别裁掉。只查能力表，不生成媒体。"""
    flags = []
    for option in ("-codecs", "-formats"):
        table = run_media_command(["ffmpeg", "-hide_banner", option]).stdout
        # 两张表的前两列都是 D（读）和 E（写），缺失时为点号或空格。
        row = re.search(r"^ ([D. ])([E. ])\S*[ \t]+flac[ \t]", table, re.MULTILINE)
        flags.append(row.groups() if row else ("", ""))
    return {"read": all(d == "D" for d, _ in flags), "write": all(e == "E" for _, e in flags)}


def segment_keys(raw, scene, settings, *, legacy=False):
    """音量、配音和声音策略只影响音轨。旧版两种 MOV 的指纹保留原算法。"""
    visuals, native_parts = [], []
    for ref, visual in zip(raw["visuals"], scene["visuals"], strict=True):
        native = (visual["kind"] == "video" and visual["metadata"]["has_audio"]
                  and scene["audio_policy"] in ("native", "mix"))
        window = {k: visual[k] for k in ("trim_start", "speed", "source_used_seconds", "duration_seconds")}
        item = {"sha256": ref["sha256"], **window}
        visuals.append({**item, **{k: visual[k] for k in ("kind", "fit", "frames")}})
        if legacy:
            visuals[-1]["native_volume"] = scene["native_volume"] if native else None
        if scene["audio_policy"] in ("native", "mix"):
            native_parts.append({**item, "volume": scene["native_volume"]} if native else visual["duration_seconds"])
    duration = scene["duration_seconds"]
    video = digest({"format": 1 if legacy else 2, "visuals": visuals, "duration_seconds": duration,
                    **{k: settings[k] for k in ("width", "height", "fps_expression")}})
    audio = scene["audio"]
    voice = None if not audio else {"sha256": raw["audio"]["sha256"], "volume": audio["volume"],
                                    "start_seconds": audio["start_seconds"]}
    if legacy:
        return {"picture_key": video, "scene_key": digest([video, scene["audio_policy"], voice])}
    return {"video_key": video, "audio_key": digest([2, duration, scene["audio_policy"], native_parts, voice])}


def cache_name(entry, layer):
    """只认可固定目录与登记摘要对应的文件名，不把任意路径当作缓存。"""
    sha = entry.get(f"{layer}_sha256")
    name = entry.get(f"{layer}_path")
    if not isinstance(sha, str) or not re.fullmatch("[0-9a-f]{64}", sha) or not isinstance(name, str):
        return None
    # 0.16 的独立音轨只有 WAV，登记中还没有 audio_format。
    extension = entry.get("audio_format", "wav") if layer == "audio" else "mov"
    if extension not in LAYERS[layer]:
        return None
    pattern = rf"{POOL.as_posix()}/{sha}(?:-[1-9][0-9]*)?\.{extension}"
    return name if re.fullmatch(pattern, name) else None


def _verified(project, name, sha):
    if name is None:
        return None
    try:
        path = project.root / name
        if path == project.path(path) and path.is_file() and file_digest(path) == sha:
            return path
    except (OSError, ValueError, RuntimeError):
        pass
    return None


def _publish(project, source, sha, undo):
    """在工程事务内移动新文件。碰到内容异常或链接时保留原件，另用新位置。"""
    pool = project.root / POOL
    try:
        regular = pool.resolve() == pool
    except (OSError, RuntimeError):
        regular = False
    if not regular:
        raise NTFError("cache_directory", "请使用工程内的普通目录 cache/segments，移走目录链接后再合成。")
    pool.mkdir(parents=True, exist_ok=True)
    number = 0
    while True:
        suffix = f"-{number}" if number else ""
        target = pool / f"{sha}{suffix}{source.suffix}"
        if not os.path.lexists(target):
            source.replace(target)
            undo.callback(target.replace, source)
            break
        if _verified(project, target.relative_to(project.root), sha):
            source.unlink()
            break
        number += 1
    return target.relative_to(project.root).as_posix()


def segment_index(project, manifest, timeline, tracks, undo):
    index = {}
    for i, (raw, scene, paths) in enumerate(zip(manifest["scenes"], timeline["scenes"], tracks, strict=True)):
        entry = {"format": 2, "index": i, **segment_keys(raw, scene, timeline["output"])}
        for layer in LAYERS:
            source = paths[layer]
            extension = source.suffix[1:]
            if extension not in LAYERS[layer]:
                raise NTFError("cache_format", "请检查镜头缓存的画面和声音格式后重新合成。")
            if layer == "audio":
                entry["audio_format"] = extension
            if source.parent == project.root / POOL:
                # 命中缓存时直接读取原文件，不向新版本复制媒体。
                name = source.relative_to(project.root).as_posix()
                sha = source.name[:64]
                if not _verified(project, name, sha):
                    raise NTFError("cache_changed", "合成期间共用片段发生变化，请重新合成。")
            else:
                sha = file_digest(source)
                name = _publish(project, source, sha, undo)
            entry[f"{layer}_path"] = name
            entry[f"{layer}_sha256"] = sha
        index[scene["id"]] = entry
    return index


class Reuse:
    def __init__(self, project, render_id):
        check_id(render_id, "render ID")
        record = project.state["renders"].get(render_id)
        if not isinstance(record, dict):
            raise NTFError("reuse_render_missing", "请用 ntf trace PROJECT 核对要复用的版本 ID。")
        self.project = project
        self.render_id = render_id
        self.index = record.get("segment_cache") if record.get("rendered") else None
        self.report = {"from": render_id, "scene": [], "picture": [], "audio": [], "rebuild": [], "reasons": {}}

    @cached_property
    def flac(self):
        return flac_support()

    def _legacy(self, entry, raw, scene, settings):
        i = entry.get("index")
        if type(i) is not int or i < 0:
            return {}, "invalid_cache"
        directory = Path("renders") / self.render_id / "segments" / f"scene_{i:04d}"
        keys = segment_keys(raw, scene, settings, legacy=True)
        hits = {}
        for layer in ("picture", "scene"):
            if entry.get(f"{layer}_key") != keys[f"{layer}_key"]:
                return hits, f"{layer}_changed"
            path = _verified(self.project, directory / f"{layer}.mov", entry.get(f"{layer}_sha256"))
            if not path:
                return hits, f"{layer}_unavailable"
            hits[layer] = path
        return hits, None

    def lookup(self, raw, scene, settings):
        sid = scene["id"]
        entry = self.index.get(sid) if isinstance(self.index, dict) else None
        hits = {}
        reason = "no_cache" if not self.index else "new_scene"
        if isinstance(entry, dict) and entry.get("format") == 2:
            keys = segment_keys(raw, scene, settings)
            reasons = []
            for layer in LAYERS:
                if entry.get(f"{layer}_key") != keys[f"{layer}_key"]:
                    reasons.append(f"{layer}_changed")
                    continue
                path = _verified(self.project, cache_name(entry, layer), entry.get(f"{layer}_sha256"))
                if path and path.suffix == ".flac" and not self.flac["read"]:
                    reasons.append("audio_decoder_unavailable")
                elif path:
                    hits[layer] = path
                else:
                    reasons.append(f"{layer}_unavailable")
            reason = ",".join(reasons)
        elif isinstance(entry, dict) and "format" not in entry:
            hits, reason = self._legacy(entry, raw, scene, settings)
        if len(hits) == 2:
            level = "scene"
        elif "audio" in hits:
            level = "audio"
        else:
            level = "picture" if hits else "rebuild"
        self.report[level].append(sid)
        if level != "scene":
            self.report["reasons"][sid] = reason
        return hits


def cache_references(renders):
    """只从成功的新格式合成登记建立引用关系。同一文件可能在多个镜头和多个版本中出现。"""
    objects = {}
    for rid, record in renders.items():
        if not isinstance(record, dict) or not record.get("rendered"):
            continue
        index = record.get("segment_cache")
        if not isinstance(index, dict):
            continue
        for entry in index.values():
            if not isinstance(entry, dict) or entry.get("format") != 2:
                continue
            for layer in LAYERS:
                name = cache_name(entry, layer)
                if name is None:
                    continue
                row = objects.setdefault(name, {"layer": layer, "sha256": entry[f"{layer}_sha256"],
                                                "references": 0, "renders": [], "last_rendered_at": ""})
                if layer == "audio":
                    row["audio_format"] = entry.get("audio_format", "wav")
                row["references"] += 1
                if not row["renders"] or row["renders"][-1] != rid:
                    row["renders"].append(rid)
                row["last_rendered_at"] = max(row["last_rendered_at"], str(record.get("created_at", "")))
    return objects
