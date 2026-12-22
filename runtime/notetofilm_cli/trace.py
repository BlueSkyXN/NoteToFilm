"""只读追溯一次合成的镜头和输入。合成后另行剪辑的文件有自己的时间表。"""
from __future__ import annotations

import math
from pathlib import Path, PureWindowsPath

from .errors import NTFError
from .io import read_json
from .preview import _timeline


def _pick(row, *keys):
    return {key: row[key] for key in keys if key in row}


def _file(project, name):
    if not isinstance(name, str) or not name:
        raise NTFError("trace_input_invalid", "输入快照缺少文件路径，请核对该版 inputs.json。")
    path = project.path(name)
    return {"path": path.relative_to(project.root).as_posix(), "exists": path.is_file()}


def _version(project, rid, record):
    video = record.get("video_path") or record.get("mp4_path")
    return {"id": rid, **_pick(record, "created_at", "duration_seconds"),
            "rendered": record.get("rendered", bool(video)),
            "video": _file(project, video) if video else None,
            "timeline": _file(project, record["timeline_path"]) if record.get("timeline_path") else None}


def _input_file(project, name, recorded):
    result = _file(project, name)
    parts = Path(result["path"]).parts
    # 工程搬家后时间表可能保留旧绝对路径，只核对路径末尾，实际文件以快照为准。
    recorded_parts = Path(recorded).parts if isinstance(recorded, str) else ()
    if isinstance(recorded, str) and PureWindowsPath(recorded).is_absolute():
        recorded_parts = PureWindowsPath(recorded).parts
    if not parts or recorded_parts[-len(parts):] != parts:
        raise NTFError("trace_mismatch", "输入快照和时间表引用了不同文件，请核对合成版本。")
    return result


def _source(project, assets, ref):
    # 显式 ID 是历史记录。只有路径时，单独标明当前登记表中唯一的同路径、同摘要候选。
    if not ref.get("sha256"):
        return {}
    if "asset_id" in ref:
        aid = ref["asset_id"]
    else:
        matches = [key for key, asset in assets.items()
                   if asset.get("path") == ref["path"] and asset.get("sha256") == ref["sha256"]]
        if len(matches) != 1:
            return {}
        aid = matches[0]
    asset = assets.get(aid) if isinstance(aid, str) else None
    if not asset or asset.get("path") != ref["path"] or asset.get("sha256") != ref["sha256"]:
        return {}
    source = asset.get("source", {})
    result = _pick(source, "type", "scene_id", "action_id", "attempt_id")
    if "asset_id" not in ref:
        result["matched_asset_id"] = aid
    for key in ("page", "file", "request_path"):
        if source.get(key):
            result[key] = _file(project, source[key])
    return result


def _media(project, assets, ref, planned, offset=0):
    if not isinstance(ref, dict) or not isinstance(planned, dict):
        raise NTFError("trace_mismatch", "输入快照与时间表中的媒体不匹配，请核对合成版本。")
    result = _input_file(project, ref.get("path"), planned.get("path"))
    for key in ("start_seconds", "duration_seconds"):
        value = planned.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            raise NTFError("trace_mismatch", "时间表缺少有效的媒体窗口，请核对 timeline.json。")
    start = offset + planned["start_seconds"]
    result.update(start_seconds=start, end_seconds=start + planned["duration_seconds"],
                  **_pick(ref, "asset_id", "sha256"),
                  **_pick(planned, "kind", "trim_start", "speed", "source_end_seconds", "hold_seconds"))
    source = _source(project, assets, ref)
    if source:
        result["source"] = source
    return result


def _layers(value):
    return value if isinstance(value, list) else ([] if value is None else [value])


def _pairs(refs, items):
    if not isinstance(refs, list) or not isinstance(items, list) or len(refs) != len(items):
        raise NTFError("trace_mismatch", "输入快照与时间表中的条目数不同，请核对合成版本。")
    return zip(refs, items)


def _active(item, at):
    # 累加帧窗口会产生 0.1 + 0.2 > 0.3 之类的误差，不能把切点判给前一镜。
    if at is None:
        return True
    start, end = (item.get(key) for key in ("start_seconds", "end_seconds"))
    if any(isinstance(t, bool) or not isinstance(t, (int, float)) or not math.isfinite(t) for t in (start, end)):
        raise NTFError("trace_mismatch", "时间表中的起止时刻无效，请核对 timeline.json。")
    return round(start, 9) <= round(at, 9) < round(end, 9)


def _overlap(left, right):
    return _active(left, right["start_seconds"]) or _active(right, left["start_seconds"])


def _detail(project, assets, scene, raw, board, at):
    start = scene["start_seconds"]
    row = _pick(scene, "id", "start_seconds", "end_seconds", "audio_policy", "subtitles_offset_seconds")
    row.update(_pick(board, "source_project", "source_scene"))
    visuals = (_media(project, assets, ref, window, start)
               for ref, window in _pairs(raw.get("visuals"), scene.get("visuals")))
    row["visuals"] = [item for item in visuals if _active(item, at)]
    if scene.get("audio"):
        audio = _media(project, assets, raw.get("audio"), scene["audio"], start)
        if _active(audio, at):
            row["audio"] = audio
    for key in ("subtitles_path", "native_subtitles_path"):
        if scene.get(key):
            row[key.removesuffix("_path")] = _input_file(project, raw.get(key), scene[key])
    row["text_overlays"] = [item for item in scene.get("text_overlays", []) if _active(item, at)]
    return row


def load_render(project, renders, render_id):
    """核对登记记录、镜头窗口和快照顺序，允许旧版只保留时间表。"""
    if render_id not in renders:
        raise NTFError("trace_render_missing", "找不到该合成记录，请用 ntf trace PROJECT 核对版本 ID。")
    record = renders[render_id]
    result = _version(project, render_id, record)
    if not result["timeline"] or not result["timeline"]["exists"]:
        raise NTFError("trace_timeline_missing", "找不到这版的时间表，请恢复对应的 timeline.json。")
    path = project.path(result["timeline"]["path"])
    timeline = read_json(path)
    try:
        windows = _timeline(timeline, record.get("duration_seconds"))
        registered = _timeline(record) if record.get("scenes") else None
    except NTFError as exc:
        raise NTFError("trace_mismatch", str(exc)) from exc
    if registered is not None and windows != registered:
        raise NTFError("trace_mismatch", "时间表与该版登记的镜头窗口不同，请恢复对应的 timeline.json。")
    inputs = path.with_name("inputs.json")
    result["inputs"] = _file(project, str(inputs))
    if not result["inputs"]["exists"]:
        return result, timeline, None

    snapshot = read_json(inputs)
    manifest = snapshot.get("manifest") if isinstance(snapshot, dict) else None
    rows = manifest.get("scenes") if isinstance(manifest, dict) else None
    if not isinstance(rows, list) or [s.get("id") if isinstance(s, dict) else None for s in rows] != list(windows):
        raise NTFError("trace_mismatch", "输入快照与该版镜头顺序不符，请核对 inputs.json 和 timeline.json。")
    if snapshot.get("manifest_path"):
        result["edit_manifest"] = _file(project, snapshot["manifest_path"])
    return result, timeline, snapshot


def trace_project(project, *, render_id=None, scene_id=None, at=None):
    state = project.state
    renders = state.get("renders", {})
    focused = scene_id is not None or at is not None
    if render_id is None:
        if focused:
            raise NTFError("trace_parameters", "先用 ntf trace PROJECT 列出版本，再用 --render ID 指定要定位的版本。")
        return {"renders": [_version(project, rid, record) for rid, record in renders.items()]}
    result, timeline, snapshot = load_render(project, renders, render_id)
    if at is not None and (not math.isfinite(at) or at < 0):
        raise NTFError("trace_parameters", "--at 需要非负、有限的秒数。")
    selected = [scene for scene in timeline["scenes"]
                if (scene_id is None or scene["id"] == scene_id) and _active(scene, at)]
    if not selected:
        raise NTFError("trace_no_match", "这版时间表没有匹配的镜头，请检查镜头 ID 或秒数，结束时刻不计入该镜头。")
    result["scenes"] = [_pick(scene, "id", "start_seconds", "end_seconds") for scene in selected]
    if not focused or snapshot is None:
        return result
    manifest = snapshot["manifest"]
    rows = manifest["scenes"]
    raw = {s["id"]: s for s in rows}
    storyboard = snapshot.get("storyboard")
    scenes = storyboard.get("scenes") if isinstance(storyboard, dict) else None
    board = {s["id"]: s for s in (scenes or []) if isinstance(s, dict) and isinstance(s.get("id"), str)}
    assets = state.get("assets", {})
    result["scenes"] = [_detail(project, assets, s, raw[s["id"]], board.get(s["id"], {}), at) for s in selected]
    layers = (_media(project, assets, ref, item) for ref, item in
              _pairs(_layers(manifest.get("background_audio")), _layers(timeline.get("background_audio"))))
    result["background_audio"] = [item for item in layers
                                  if _active(item, at) and any(_overlap(item, scene) for scene in selected)]
    return result
