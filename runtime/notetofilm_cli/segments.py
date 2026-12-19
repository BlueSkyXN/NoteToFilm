"""按镜头复用已经渲染的中间文件。镜头位置、转场、文字和背景声在拼接时另算。"""
from __future__ import annotations

from .errors import NTFError
from .io import digest, file_digest
from .project import check_id


def segment_keys(raw, scene, settings):
    # 修改 _render_visual、_render_scene 的编码或混音规则时同步更新 format。
    visuals = []
    for ref, visual in zip(raw["visuals"], scene["visuals"], strict=True):
        native = (visual["kind"] == "video" and visual["metadata"]["has_audio"]
                  and scene["audio_policy"] in ("native", "mix"))
        visuals.append({"sha256": ref["sha256"], "native_volume": scene["native_volume"] if native else None,
                        **{k: visual[k] for k in ("kind", "trim_start", "speed", "fit", "source_used_seconds",
                                                  "duration_seconds", "frames")}})
    picture = digest({"format": 1, "visuals": visuals, "duration_seconds": scene["duration_seconds"],
                      **{k: settings[k] for k in ("width", "height", "fps_expression")}})
    audio = scene["audio"]
    voice = None if not audio else {"sha256": raw["audio"]["sha256"], "volume": audio["volume"],
                                    "start_seconds": audio["start_seconds"]}
    return {"picture_key": picture, "scene_key": digest([picture, scene["audio_policy"], voice])}


def segment_index(directory, manifest, result):
    index = {}
    for i, (raw, scene) in enumerate(zip(manifest["scenes"], result["scenes"], strict=True)):
        folder = directory / "segments" / f"scene_{i:04d}"
        index[scene["id"]] = {"index": i, **segment_keys(raw, scene, result["output"]),
                              "picture_sha256": file_digest(folder / "picture.mov"),
                              "scene_sha256": file_digest(folder / "scene.mov")}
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
        self.report = {"from": render_id, "scene": [], "picture": [], "rebuild": [], "reasons": {}}

    def _verified(self, entry, layer):
        i = entry.get("index")
        if type(i) is not int or i < 0:
            return None
        try:
            path = self.project.root / "renders" / self.render_id / "segments" / f"scene_{i:04d}" / f"{layer}.mov"
            if (path == self.project.path(path) and path.is_file()
                    and file_digest(path) == entry.get(f"{layer}_sha256")):
                return path
        except (OSError, NTFError, ValueError, RuntimeError):
            pass
        return None

    def lookup(self, raw, scene, settings):
        sid = scene["id"]
        entry = self.index.get(sid) if isinstance(self.index, dict) else None
        hits = {}
        reason = "no_cache" if not self.index else "new_scene"
        if isinstance(entry, dict):
            keys = segment_keys(raw, scene, settings)
            for layer in ("picture", "scene"):
                if entry.get(f"{layer}_key") != keys[f"{layer}_key"]:
                    reason = f"{layer}_changed"
                    break
                path = self._verified(entry, layer)
                if path is None:
                    reason = f"{layer}_unavailable"
                    break
                hits[layer] = path
        level = "scene" if "scene" in hits else "picture" if hits else "rebuild"
        self.report[level].append(sid)
        if level != "scene":
            self.report["reasons"][sid] = reason
        return hits
