"""按稳定镜头 ID 比较历史合成或只读预排。内容使用镜头内时间，单列全片位置变化。"""
from __future__ import annotations

from .compose import plan_timeline
from .errors import NTFError
from .io import file_digest, read_json
from .runner import _prepare_manifest
from .segments import Reuse
from .trace import _input_file, _layers, _pairs, _pick, load_render


def _saved(project, renders, rid):
    version, timeline, snapshot = load_render(project, renders, rid)
    if snapshot is None:
        raise NTFError("diff_snapshot_missing", "缺少 inputs.json，无法比较该版输入。可用 ntf trace 查看镜头窗口。")
    hashes = renders[rid].get("artifact_sha256", {})
    for field in ("inputs", "timeline"):
        name = version[field]["path"]
        if hashes and (not isinstance(hashes, dict) or hashes.get(name) != file_digest(project.path(name))):
            raise NTFError("diff_modified", "输入快照或时间表与合成记录不符，请恢复该版原文件。", {"render": rid, "file": field})
    return snapshot, timeline, {"id": rid, "rendered": version["rendered"], "verified_snapshot": bool(hashes)}


def _local(events, start):
    return [{**event, **{k: round(event[k] - start, 9) for k in ("start_seconds", "end_seconds")}}
            for event in events]


def _media(project, raw, planned):
    path = _input_file(project, raw["path"], planned["path"])["path"]
    return {"path": path, **_pick(raw, "asset_id", "sha256")}


def _view(project, snapshot, timeline):
    manifest = snapshot["manifest"]
    board = {s["id"]: s for s in snapshot.get("storyboard", {}).get("scenes", [])}
    settings = {f"output.{k}": v for k, v in timeline["output"].items()
                if k not in ("selected_text_renderer", "fps_expression")}
    background = []
    for ref, layer in _pairs(_layers(manifest.get("background_audio")), _layers(timeline.get("background_audio"))):
        background.append({**_media(project, ref, layer),
                           **{k: v for k, v in layer.items() if k not in ("metadata", "path")}})
    settings["background_audio"] = background
    tracks = {}
    for track in ("subtitles", "native_subtitles"):
        for cue in timeline.get(track, []):
            tracks.setdefault((track, cue["scene_id"]), []).append(cue)
    scenes = {}
    for raw, scene in _pairs(manifest["scenes"], timeline["scenes"]):
        sid, start = scene["id"], scene["start_seconds"]
        visuals = [{**_media(project, ref, visual),
                    **_pick(visual, "kind", "trim_start", "speed", "source_used_seconds", "fit", "frames")}
                   for ref, visual in _pairs(raw["visuals"], scene["visuals"])]
        audio = scene.get("audio")
        if audio:
            audio = {**_media(project, raw["audio"], audio), **_pick(audio, "start_seconds", "volume", "duration_seconds")}
        fields = {**_pick(scene, "duration_seconds", "audio_policy", "native_volume", "transition"),
                  "visuals": visuals, "audio": audio, "text_overlays": _local(scene.get("text_overlays", []), start)}
        for track in ("subtitles", "native_subtitles"):
            fields[track] = _local(tracks.get((track, sid), []), start)
        for key in ("narration", "speech_text"):
            fields[f"storyboard.{key}"] = board.get(sid, {}).get(key)
        scenes[sid] = {"fields": fields, "window": [round(start, 9), round(scene["end_seconds"], 9)]}
    return scenes, settings


def _changes(left, right):
    return sorted(key for key in left.keys() | right.keys() if left.get(key) != right.get(key))


def _values(left, right, fields):
    return {key: {"before": left.get(key), "after": right.get(key)} for key in fields}


def _compare(before, after, expected):
    old, old_settings = before
    new, new_settings = after
    common = [sid for sid in new if sid in old]
    previous = [sid for sid in old if sid in new]
    added = [sid for sid in new if sid not in old]
    removed = [sid for sid in old if sid not in new]
    reordered = [sid for sid, was in zip(common, previous) if sid != was]
    direct = set(added + removed + reordered)
    changed, shifted = [], []
    for sid in common:
        fields = _changes(old[sid]["fields"], new[sid]["fields"])
        windows = {"id": sid, "before": old[sid]["window"], "after": new[sid]["window"]}
        if fields:
            direct.add(sid)
            changed.append({**windows, "fields": fields,
                            "values": _values(old[sid]["fields"], new[sid]["fields"], fields)})
        if windows["before"][0] != windows["after"][0]:
            shifted.append(windows)
    global_changes = _changes(old_settings, new_settings)
    review = set(new) if global_changes else direct | {r["id"] for r in shifted}
    for scenes in (old, new):
        previous_id = None
        for sid, item in scenes.items():
            if (previous_id and item["fields"].get("transition", {}).get("duration_seconds")
                    and (sid in direct or previous_id in direct)):
                review.update((previous_id, sid))
            previous_id = sid
    result = {"added": added, "removed": removed, "reordered": reordered, "changed": changed,
              "shifted": shifted, "global_changes": global_changes,
              "global_values": _values(old_settings, new_settings, global_changes),
              "unchanged": [sid for sid in common if sid not in direct and old[sid]["window"] == new[sid]["window"]],
              "review_scenes": [sid for sid in new if sid in review]}
    if expected:
        unknown = set(expected) - old.keys() - new.keys()
        if unknown:
            raise NTFError("diff_scene_missing", "预期修改的镜头在两版中都不存在，请核对 ID。", {"ids": sorted(unknown)})
        result["unexpected_scenes"] = sorted(direct - set(expected))
    return result


def diff_project(project, base, *, target=None, manifest=None, expected=None):
    renders = project.state["renders"]
    try:
        old, left, source = _saved(project, renders, base)
        if manifest is not None:
            resolved = _prepare_manifest(project, project.resolve(read_json(manifest)))
            right, _ = plan_timeline(project.root, resolved)
            new = {"manifest": resolved, "storyboard": project.storyboard}
            destination = {"manifest": str(manifest), "rendered": False}
        else:
            new, right, destination = _saved(project, renders, target)
        result = _compare(_view(project, old, left), _view(project, new, right), expected)
        if manifest is not None:
            reuse = Reuse(project, base)
            for raw, scene in _pairs(resolved["scenes"], right["scenes"]):
                reuse.lookup(raw, scene, right["output"])
            result["reuse"] = reuse.report
        return {"from": source, "to": destination, "duration_seconds": {
            "before": left["duration_seconds"], "after": right["duration_seconds"]}, **result}
    except (AttributeError, KeyError, TypeError, OverflowError) as exc:
        raise NTFError("diff_invalid", "请检查两版时间表、输入快照及清单中的镜头和媒体字段。") from exc
