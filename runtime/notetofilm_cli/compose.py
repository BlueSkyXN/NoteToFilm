"""Render project-local images/video and independent audio with FFmpeg.

Inputs are never changed. Separate tracks use lossless audio so that joining
many scenes does not accumulate independent AAC encoder padding. AAC encoding
happens once, when the final MP4 is written. Overlap transitions are explicit.
"""

from __future__ import annotations

import json
import math
import re
import os
import tempfile
from contextlib import ExitStack
from fractions import Fraction
from pathlib import Path

from .errors import NTFError
from .media import probe, project_path, read_subtitles, run_media_command, subtitles_text


def _value(value, name, *, minimum=0, positive=False):
    if isinstance(value, bool):
        raise NTFError("compose_invalid", f"{name} must be a finite number.")
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise NTFError("compose_invalid", f"{name} must be a finite number.") from exc
    if not math.isfinite(result) or (minimum is not None and result < minimum) or (positive and result <= 0):
        raise NTFError("compose_invalid", f"{name} is outside the supported range.")
    return result


def _seconds(value):
    return f"{value:.9f}".rstrip("0").rstrip(".") or "0"


def _transition(raw, fps):
    if raw is None or raw == 'cut':
        return {'type': 'cut', 'duration_seconds': 0, 'frames': 0}
    if not isinstance(raw, dict):
        raise NTFError('transition_invalid', 'Use cut or an object with type and duration_seconds.')
    kind = raw.get('type')
    if kind == 'cut' and raw.get('duration_seconds', 0) == 0:
        return {'type': 'cut', 'duration_seconds': 0, 'frames': 0}
    if kind not in ('fade', 'dissolve', 'wipeleft', 'wiperight', 'slideleft', 'slideright'):
        raise NTFError('transition_invalid', 'Supported transitions: cut, fade, dissolve, wipeleft, wiperight, slideleft, slideright.')
    duration = _value(raw.get('duration_seconds'), 'transition.duration_seconds', positive=True)
    frames = math.ceil(duration * fps - 1e-8)
    allow = raw.get('allow_narration_overlap', False)
    if not isinstance(allow, bool):
        raise NTFError('transition_invalid', 'allow_narration_overlap must be true or false.')
    return {'type': kind, 'duration_seconds': frames / fps, 'requested_duration_seconds': duration,
            'frames': frames, 'allow_narration_overlap': allow}


OUTPUT_FIELDS = (
    "width", "height", "fps", "subtitles_mode", "audio_tracks", "subtitle_font", "subtitle_font_size",
    "subtitle_renderer", "subtitle_font_file", "subtitle_font_index", "audio_loudness_lufs", "audio_true_peak_db",
)


def _settings(manifest):
    raw = manifest.get("output", {})
    if not isinstance(raw, dict):
        raise NTFError("compose_invalid", "output must be an object.")
    from .audio_post import _one_typo_apart
    for key in raw:
        if key in OUTPUT_FIELDS or not isinstance(key, str):
            continue
        # 与背景轨相同，仅拦截明显的拼写错误，给扩展字段留下空间。
        match = next((name for name in OUTPUT_FIELDS
                      if _one_typo_apart(key.lower().replace("_", ""), name.replace("_", ""))), None)
        if match:
            raise NTFError("unknown_field", f"无法识别 output.{key}，请核对是否要写 {match}。",
                           {"field": key, "path": f"output.{key}", "suggested": match})
    width, height = raw.get("width", 1920), raw.get("height", 1080)
    for name, value in (("width", width), ("height", height)):
        if isinstance(value, bool) or not isinstance(value, int) or value < 16 or value > 8192 or value % 2:
            raise NTFError("compose_invalid", f"Output {name} must be an even integer between 16 and 8192.")
    try:
        fps_fraction = Fraction(str(raw.get("fps", 30)))
        fps = float(fps_fraction)
    except (ValueError, ZeroDivisionError, OverflowError) as exc:
        raise NTFError("compose_invalid", "Output fps must be a positive number or fraction.") from exc
    if not math.isfinite(fps) or not 1 <= fps <= 120:
        raise NTFError("compose_invalid", "Output fps must be between 1 and 120.")
    mode = raw.get("subtitles_mode", "sidecar")
    if mode not in ("sidecar", "burn", "embed", "none"):
        raise NTFError("compose_invalid", "subtitles_mode must be sidecar, burn, embed, or none.")
    audio_tracks = raw.get("audio_tracks", "single")
    if audio_tracks not in ("single", "dual"):
        raise NTFError("compose_invalid", "audio_tracks must be single or dual.")
    font = raw.get("subtitle_font", "sans-serif")
    if not isinstance(font, str) or not re.fullmatch(r"[\w .-]{1,100}", font):
        raise NTFError("compose_invalid", "subtitle_font must be a plain font family name.")
    font_size = _value(raw.get("subtitle_font_size", 22), "subtitle_font_size", positive=True)
    if font_size > 100:
        raise NTFError("compose_invalid", "subtitle_font_size must be at most 100 ASS units.")
    renderer = raw.get("subtitle_renderer", "auto")
    if renderer not in ("auto", "libass", "pillow"):
        raise NTFError("compose_invalid", "subtitle_renderer must be auto, libass, or pillow.")
    font_file = raw.get("subtitle_font_file")
    if font_file is not None and (not isinstance(font_file, str) or not font_file.strip()):
        raise NTFError("compose_invalid", "subtitle_font_file must be a local font file path.")
    font_index = raw.get("subtitle_font_index", 0)
    if isinstance(font_index, bool) or not isinstance(font_index, int) or font_index < 0:
        raise NTFError("compose_invalid", "subtitle_font_index must be a nonnegative integer face index within the font collection.")
    loudness = raw.get('audio_loudness_lufs')
    peak = _value(raw.get('audio_true_peak_db', -2), 'audio_true_peak_db', minimum=None)
    if not -9 <= peak <= 0:
        raise NTFError('compose_invalid', 'audio_true_peak_db must be between -9 and 0.')
    if loudness is not None:
        loudness = _value(loudness, 'audio_loudness_lufs', minimum=None)
        if not -70 <= loudness <= -5:
            raise NTFError('compose_invalid', 'audio_loudness_lufs must be between -70 and -5.')
    return {"width": width, "height": height, "fps": fps, "fps_expression": str(fps_fraction),
            "subtitles_mode": mode, "audio_tracks": audio_tracks, "subtitle_font": font, "subtitle_font_size": font_size,
            "subtitle_renderer": renderer, "subtitle_font_file": font_file, "subtitle_font_index": font_index,
            "audio_loudness_lufs": loudness, "audio_true_peak_db": peak}


def _plan_scene(root, raw, settings, start, cache):
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not raw["id"].strip():
        raise NTFError("compose_invalid", "Every scene needs a nonempty string id.")
    scene_id = raw["id"]
    audio_raw = raw.get("audio") or {}
    if not isinstance(audio_raw, dict):
        raise NTFError("compose_invalid", f"Scene {scene_id}: audio must be an object.")
    policy = raw.get("audio_policy", "edge_tts" if audio_raw.get("path") else "silent")
    if policy not in ("edge_tts", "native", "mix", "silent"):
        raise NTFError("compose_invalid", f"Scene {scene_id}: unknown audio_policy.")

    def inspect(value):
        path = project_path(root, value)
        if str(path) not in cache:
            cache[str(path)] = probe(path)
        return path, cache[str(path)]

    audio = None
    audio_end = 0.0
    if audio_raw.get("path"):
        if policy not in ("edge_tts", "mix"):
            raise NTFError("audio_policy_conflict", f"Scene {scene_id}: native/silent must not supply a narration audio path.")
        path, info = inspect(audio_raw["path"])
        if not info["has_audio"]:
            raise NTFError("audio_missing", f"Scene {scene_id}: selected narration file has no audio.")
        duration = info.get("audio_duration_seconds") or info.get("duration_seconds")
        if not duration:
            raise NTFError("media_duration_unknown", f"Scene {scene_id}: narration duration is unavailable.")
        audio_start = _value(audio_raw.get("start_seconds", 0), "audio.start_seconds")
        volume = _value(audio_raw.get("volume", raw.get("narration_volume", 1)), "narration_volume")
        audio = {"path": str(path), "duration_seconds": duration, "start_seconds": audio_start,
                 "volume": volume, "metadata": info}
        audio_end = audio_start + duration
    elif policy in ("edge_tts", "mix"):
        raise NTFError("audio_missing", f"Scene {scene_id}: {policy} requires a narration audio file.")
    explicit = raw.get("duration_seconds")
    explicit = _value(explicit, "scene.duration_seconds", positive=True) if explicit is not None else None
    tail = _value(raw["tail_seconds"], "tail_seconds") if raw.get("tail_seconds") is not None else 0
    if explicit is not None and explicit + 1e-6 < audio_end:
        raise NTFError("narration_would_be_truncated", f"Scene {scene_id}: duration is shorter than the actual narration.",
                       {"minimum_duration_seconds": audio_end, "requested_duration_seconds": explicit})
    raw_visuals = raw.get("visuals")
    if not isinstance(raw_visuals, list) or not raw_visuals:
        raise NTFError("compose_invalid", f"Scene {scene_id}: at least one visual is required.")
    visuals = []
    for item in raw_visuals:
        if not isinstance(item, dict):
            raise NTFError("compose_invalid", "Each visual must be an object.")
        path, info = inspect(item.get("path"))
        if info["kind"] not in ("image", "video"):
            raise NTFError("visual_type_invalid", f"Scene {scene_id}: selected visual is not an image or video.")
        if item.get("kind") and item["kind"] != info["kind"]:
            raise NTFError("visual_type_invalid", "Visual kind does not match the actual file.")
        trim = _value(item.get("trim_start", 0), "trim_start")
        if info["kind"] == "image" and trim:
            raise NTFError("compose_invalid", "Static images cannot have a trim_start.")
        source_available = info.get("duration_seconds", 0) - trim if info["kind"] == "video" else None
        if source_available is not None and source_available <= 0:
            raise NTFError("visual_trim_invalid", f"Scene {scene_id}: trim_start is beyond the video end.")
        speed = item.get('speed', 1)
        if speed != 'fit':
            speed = _value(speed, 'visual.speed', positive=True)
            if not .01 <= speed <= 100:
                raise NTFError('compose_invalid', 'visual.speed must be between 0.01 and 100, or fit.')
        source_window = item.get('source_duration_seconds', source_available)
        if info['kind'] == 'image':
            if speed != 1 or source_window is not None:
                raise NTFError('compose_invalid', 'speed and source_duration_seconds apply to video visuals.')
        else:
            source_window = _value(source_window, 'visual.source_duration_seconds', positive=True)
            if source_window > source_available + 1e-6:
                raise NTFError('visual_trim_invalid', f'Scene {scene_id}: selected source range exceeds the video.')
        available = source_window / speed if source_window is not None and speed != 'fit' else None
        duration = item.get("duration_seconds")
        duration = _value(duration, "visual.duration_seconds", positive=True) if duration is not None else None
        hold = item.get("hold", False)
        if not isinstance(hold, bool) and hold != "freeze":
            raise NTFError("compose_invalid", "hold must be true, false, or 'freeze'.")
        fit = item.get("fit", "contain")
        if fit not in ("contain", "cover"):
            raise NTFError("compose_invalid", "Visual fit must be contain or cover.")
        visuals.append({"path": str(path), "kind": info["kind"], "metadata": info, "trim_start": trim,
                        "available_seconds": available, "requested_duration_seconds": duration,
                        "source_available_seconds": source_available, "source_window_seconds": source_window,
                        "speed": speed, "speed_mode": 'fit' if speed == 'fit' else 'fixed',
                        "fit": fit, "explicit_hold": hold is True or hold == "freeze"})
    if policy == "native" and not any(v["kind"] == "video" and v["metadata"]["has_audio"] for v in visuals):
        raise NTFError("native_audio_missing", f"Scene {scene_id}: no selected video contains native audio.")
    if len(visuals) == 1:
        visual = visuals[0]
        if explicit is not None:
            target = explicit
        elif visual["requested_duration_seconds"] is not None:
            target = max(visual["requested_duration_seconds"], audio_end) + tail
        elif audio:
            target = audio_end + tail
        elif visual["available_seconds"] is not None:
            target = visual["available_seconds"] + tail
        else:
            raise NTFError("duration_required", f"Scene {scene_id}: provide an output duration for a silent still or speed:fit visual.")
        if visual["requested_duration_seconds"] is None:
            visual["requested_duration_seconds"] = target
    else:
        for visual in visuals:
            if visual["requested_duration_seconds"] is None and visual["available_seconds"] is not None:
                visual["requested_duration_seconds"] = visual["available_seconds"]
        missing = [i for i, v in enumerate(visuals) if v["requested_duration_seconds"] is None]
        known = sum(v["requested_duration_seconds"] or 0 for v in visuals)
        target = explicit if explicit is not None else max(known, audio_end) + tail
        if missing:
            if missing != [len(visuals) - 1] or target <= known:
                raise NTFError("duration_required", f"Scene {scene_id}: specify each visual duration; only a final still may fill a known remainder.")
            visuals[-1]["requested_duration_seconds"] = target - known
    total = sum(v["requested_duration_seconds"] for v in visuals)
    if total > target + 1e-6:
        raise NTFError("scene_duration_conflict", f"Scene {scene_id}: visual durations exceed scene duration; trim the selected visuals explicitly.")
    if total < target - 1e-6:
        if not visuals[-1]["explicit_hold"]:
            raise NTFError("visual_gap_unplanned", f"Scene {scene_id}: visuals end before narration/scene; set hold:true on the final visual or add material.",
                           {"gap_seconds": target - total})
        visuals[-1]["requested_duration_seconds"] += target - total
    fps = settings["fps"]
    previous_frame = 0
    cumulative = 0.0
    for visual in visuals:
        requested = visual["requested_duration_seconds"]
        available = visual["available_seconds"]
        if available is not None and requested > available + 1e-6 and not visual["explicit_hold"]:
            raise NTFError("visual_too_short", f"Scene {scene_id}: video is shorter than required; explicitly allow a last-frame hold or add another visual.",
                           {"available_seconds": available, "required_seconds": requested})
        cumulative += requested
        end_frame = math.ceil(cumulative * fps - 1e-8)
        frames = end_frame - previous_frame
        if frames < 1:
            raise NTFError("visual_too_short", "A visual must occupy at least one output frame.")
        rendered = frames / fps
        if visual['speed_mode'] == 'fit':
            visual['speed'] = visual['source_window_seconds'] / rendered
            if not .01 <= visual['speed'] <= 100:
                raise NTFError('compose_invalid', 'Fitting the source range requires a speed outside 0.01–100; choose another range or duration.')
            available = rendered
            visual['available_seconds'] = rendered
        source_used = min(rendered * visual['speed'], visual['source_window_seconds']) if available is not None else None
        visual.update(start_seconds=previous_frame / fps, frames=frames, duration_seconds=rendered,
                      source_used_seconds=source_used,
                      source_end_seconds=visual['trim_start'] + source_used if source_used is not None else None,
                      hold_seconds=max(0.0, requested - available) if available is not None else 0.0,
                      frame_padding_seconds=max(0.0, rendered - max(requested, available)) if available is not None else 0.0)
        previous_frame = end_frame
    duration = previous_frame / fps
    native_volume = _value(raw.get("native_volume", 0.25 if policy == "mix" else 1), "native_volume")
    cues = []
    subtitle_path = None
    subtitle_offset = _value(raw.get("subtitles_offset_seconds", audio["start_seconds"] if audio else 0),
                             "subtitles_offset_seconds", minimum=None)
    if "subtitles" in raw and not isinstance(raw["subtitles"], bool):
        raise NTFError("compose_invalid", f"Scene {scene_id}: subtitles must be true or false.")
    if raw.get("subtitles_path") and raw.get("subtitles", True):
        subtitle_path = project_path(root, raw["subtitles_path"])
        for cue in read_subtitles(subtitle_path):
            local_start = cue["start_seconds"] + subtitle_offset
            local_end = cue["end_seconds"] + subtitle_offset
            if local_start < -1e-6 or local_end > duration + 0.001:
                raise NTFError("subtitle_out_of_range", f"Scene {scene_id}: subtitle timing lies outside the actual scene window.",
                               {"cue_start_seconds": local_start, "cue_end_seconds": local_end, "scene_duration_seconds": duration})
            cues.append({**cue, "scene_id": scene_id, "start_seconds": start + max(0, local_start),
                         "end_seconds": start + local_end})
    native_cues, native_subtitle_path = [], None
    if raw.get("native_subtitles_path"):
        native_subtitle_path = project_path(root, raw["native_subtitles_path"])
        for cue in read_subtitles(native_subtitle_path):
            if cue["start_seconds"] < -1e-6 or cue["end_seconds"] > duration + 0.001:
                raise NTFError("subtitle_out_of_range", f"Scene {scene_id}: native subtitle timing lies outside the actual scene window.",
                               {"cue_start_seconds": cue["start_seconds"], "cue_end_seconds": cue["end_seconds"],
                                "scene_duration_seconds": duration})
            native_cues.append({**cue, "scene_id": scene_id, "start_seconds": start + max(0, cue["start_seconds"]),
                                "end_seconds": start + cue["end_seconds"]})
    overlays = raw.get("text_overlays", [])
    if not isinstance(overlays, list):
        raise NTFError("compose_invalid", "text_overlays must be an array.")
    planned_overlays = []
    for overlay in overlays:
        if not isinstance(overlay, dict) or not isinstance(overlay.get("text"), str) or not overlay["text"].strip():
            raise NTFError("compose_invalid", "Each text overlay requires nonempty text.")
        begin = _value(overlay.get("start_seconds", 0), "text_overlay.start_seconds")
        end = _value(overlay.get("end_seconds", duration), "text_overlay.end_seconds", positive=True)
        position = overlay.get("position", "top-left")
        if position not in ("top-left", "top-right", "top-center", "bottom-left", "bottom-right"):
            raise NTFError("compose_invalid", "Text overlay position must be top-left, top-right, top-center, bottom-left, or bottom-right.")
        if not begin < end <= duration + 1e-6:
            raise NTFError("overlay_out_of_range", "Text overlay timing lies outside its scene window.")
        planned_overlays.append({"text": overlay["text"], "position": position,
                                 "start_seconds": start + begin, "end_seconds": start + end})
    return {"id": scene_id, "start_seconds": start, "end_seconds": start + duration,
            "duration_seconds": duration, "requested_duration_seconds": target, "frames": previous_frame,
            "visuals": visuals, "audio": audio, "audio_policy": policy, "native_volume": native_volume,
            "subtitles_path": str(subtitle_path) if subtitle_path else None,
            "subtitles_offset_seconds": subtitle_offset, "subtitle_count": len(cues),
            "native_subtitles_path": str(native_subtitle_path) if native_subtitle_path else None,
            "native_subtitles": native_cues, "text_overlays": planned_overlays}, cues


def _ffmpeg():
    return ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-threads", "1",
            "-filter_threads", "1", "-filter_complex_threads", "1"]


def _tempo(speed):
    """Use bounded atempo stages so native sound changes duration without pitch shifts."""
    stages = []
    while speed > 2 + 1e-9:
        stages.append('atempo=2')
        speed /= 2
    while speed < .5 - 1e-9:
        stages.append('atempo=0.5')
        speed *= 2
    if abs(speed - 1) > 1e-9:
        stages.append(f'atempo={_seconds(speed)}')
    return ','.join(stages)


def _render_visual(visual, settings, output):
    duration = visual["duration_seconds"]
    duration_arg = _seconds(duration)
    source_duration = visual['source_used_seconds'] if visual["kind"] == "video" else duration
    args = _ffmpeg()
    if visual["kind"] == "image":
        args += ["-loop", "1", "-framerate", settings["fps_expression"]]
    args += ["-i", visual["path"]]
    width, height = settings["width"], settings["height"]
    if visual["fit"] == "contain":
        geometry = (f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                    f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black")
    else:
        geometry = (f"scale={width}:{height}:force_original_aspect_ratio=increase:force_divisible_by=2,"
                    f"crop={width}:{height}")
    trim = (f"trim=start={_seconds(visual['trim_start'])}:duration={_seconds(source_duration)},"
            f"setpts=(PTS-STARTPTS)/{_seconds(visual['speed'])}")
    vf = (f"[0:v:0]setpts=PTS-STARTPTS,{trim},{geometry},setsar=1,fps={settings['fps_expression']},"
          f"tpad=stop_mode=clone:stop_duration={duration_arg},trim=duration={duration_arg},setpts=PTS-STARTPTS[v]")
    args += ["-filter_complex", vf, "-map", "[v]", "-c:v", "libx264",
             "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-threads", "1",
             "-r", settings["fps_expression"], "-frames:v", str(visual["frames"]),
             "-an", "-t", duration_arg,
             "-video_track_timescale", "90000", str(output)]
    run_media_command(args)


def _concat_list(paths, destination, *, windows=None):
    lines = []
    previous = 0
    for index, path in enumerate(paths):
        relative = Path(path).relative_to(destination.parent).as_posix()
        # These are generated filenames, never caller-provided names.
        if not re.fullmatch(r"[A-Za-z0-9_./-]+", relative):
            raise NTFError("compose_invalid", "Internal concat path is not representable.")
        lines.append(f"file '{relative}'")
        if windows is not None:
            # 按时间表指定下段起点，避免沿用旧 MOV 中过短的轨道时长。按累计边界取整。
            part = windows[index]
            end = round((part["start_seconds"] + part["duration_seconds"]) * 1_000_000)
            lines.append(f"duration {(end - previous) / 1_000_000:.6f}")
            previous = end
    destination.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _copy_picture(settings, visuals):
    """拼接独立编码的片段时保留显示顺序，让解码时钟连续。"""
    args = ["-c:v", "copy"]
    # 当前 libx264 配置最多提前两帧解码，只有一两帧的片段却从 DTS=0 开始。
    delay = 2
    if any(v["frames"] <= delay for v in visuals):
        # DTS 按包顺序递增。把每个原始 PTS 对齐到最近的显示帧，保留 B 帧的重排顺序。
        step = f'(1/(TB*({settings["fps_expression"]})))'
        args += ["-bsf:v", f"setts=pts=round(round(PTS/{step})*{step}):dts=round((N-{delay})*{step})"]
    return args


def _render_picture(scene, settings, directory):
    segments = []
    for index, visual in enumerate(scene["visuals"]):
        path = directory / f"visual_{index:04d}.mov"
        _render_visual(visual, settings, path)
        segments.append(path)
    picture = directory / "video.mov"
    listing = directory / "visuals.txt"
    _concat_list(segments, listing, windows=scene["visuals"])
    run_media_command(_ffmpeg() + ["-f", "concat", "-safe", "1", "-i", str(listing), "-map", "0:v:0", "-an"]
                      + _copy_picture(settings, scene["visuals"])
                      + ["-t", _seconds(scene["duration_seconds"]), str(picture)])
    return picture


def _sound_codec(output):
    if output.suffix == ".flac":
        # concat 沿用首段的解码参数。固定块长，避免后面的镜头因块更大而丢失声音。
        return ["-map_metadata", "-1", "-c:a", "flac", "-compression_level", "5",
                "-sample_fmt", "s16", "-frame_size", "4608", "-metadata_header_padding", "0"]
    return ["-c:a", "pcm_s16le"]


def _render_sound(scene, output):
    """在镜头内处理原声和旁白，独立原声轨仍使用满音量。"""
    duration = _seconds(scene["duration_seconds"])
    policy = scene["audio_policy"]
    args = _ffmpeg()
    if policy == "silent":
        args += ["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={duration}"]
    else:
        if policy in ("native", "mix"):
            native = _render_native_audio(scene, output.parent / "source", volume=scene["native_volume"],
                                          destination=output if policy == "native" else None)
            if policy == "native":
                return native
            args += ["-i", str(native)]
        audio = scene["audio"]
        delay = int(math.floor(audio["start_seconds"] * 48000 + 0.5))
        voice = 1 if policy == "mix" else 0
        args += ["-i", audio["path"]]
        filters = (f"[{voice}:a:0]asetpts=PTS-STARTPTS,aresample=48000,"
                   f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
                   f"volume={_seconds(audio['volume'])},adelay=delays={delay}S:all=1,"
                   f"apad,atrim=duration={duration}[voice]")
        if policy == "mix":
            filters += (f";[0:a:0][voice]amix=inputs=2:duration=longest:dropout_transition=0:normalize=0,"
                        f"alimiter=limit=0.95:level=0:latency=1,apad,atrim=duration={duration}[a]")
        args += ["-filter_complex", filters, "-map", "[a]" if policy == "mix" else "[voice]"]
    run_media_command(args + _sound_codec(output) + ["-ar", "48000", "-ac", "2", "-t", duration, str(output)])
    return output


def _render_scene(scene, settings, directory, audio_format, cached=None):
    directory.mkdir(parents=True, exist_ok=True)
    cached = cached or {}
    video, audio = cached.get("video"), cached.get("audio")
    sound = directory / f"audio.{audio_format}"
    # 旧版镜头缓存是含声 MOV。首次沿用时抽取两条流，原文件保持原样。
    if "picture" in cached:
        video = directory / "video.mov"
        run_media_command(_ffmpeg() + ["-i", str(cached["picture"]), "-map", "0:v:0", "-c:v", "copy", str(video)])
    if "scene" in cached:
        audio = sound
        run_media_command(_ffmpeg() + ["-i", str(cached["scene"]), "-map", "0:a:0"]
                          + _sound_codec(audio) + [str(audio)])
    return {"video": video or _render_picture(scene, settings, directory),
            "audio": audio or _render_sound(scene, sound)}


def _cut_input(paths, stack, listing=None, *, windows=None):
    # 共用文件和新片段可能在不同目录。从它们的公共父目录写相对路径，保持 FFmpeg safe=1。
    if listing is None or not all(path.is_relative_to(listing.parent) for path in paths):
        parent = Path(os.path.commonpath([path.parent for path in paths]))
        with tempfile.NamedTemporaryFile(dir=parent, prefix="ntf-cut-", suffix=".txt", delete=False) as tmp:
            listing = Path(tmp.name)
        stack.callback(listing.unlink, missing_ok=True)
    _concat_list(paths, listing, windows=windows)
    return ["-f", "concat", "-safe", "1", "-i", str(listing)]


def _join_scenes(paths, scenes, settings, output):
    """Join already timed scene tracks; overlap video and audio by the same frames."""
    args = _ffmpeg() + ["-max_error_rate", "0"]
    graph = []
    for index, pair in enumerate(paths):
        args += ['-i', str(pair["video"]), '-i', str(pair["audio"])]
        graph += [f'[{2 * index}:v:0]settb=AVTB,setpts=PTS-STARTPTS,format=yuv444p[v{index}]',
                  f'[{2 * index + 1}:a:0]asetpts=PTS-STARTPTS[a{index}]']
    video, audio = 'v0', 'a0'
    for index, scene in enumerate(scenes[1:], 1):
        transition = scene['transition']
        vnext, anext = f'joined_v{index}', f'joined_a{index}'
        if transition['type'] == 'cut':
            graph.append(f'[{video}][{audio}][v{index}][a{index}]concat=n=2:v=1:a=1[{vnext}][{anext}]')
        else:
            duration, offset = _seconds(transition['duration_seconds']), _seconds(scene['start_seconds'])
            graph.append(f'[{video}][v{index}]xfade=transition={transition["type"]}:duration={duration}:offset={offset}[{vnext}]')
            graph.append(f'[{audio}][a{index}]acrossfade=d={duration}:c1=tri:c2=tri[{anext}]')
        video, audio = vnext, anext
    total = scenes[-1]['end_seconds']
    frames = round(total * settings['fps'])
    graph += [f'[{video}]fps={settings["fps_expression"]},trim=end_frame={frames},setpts=PTS-STARTPTS[vout]',
              f'[{audio}]apad,atrim=duration={_seconds(total)},asetpts=PTS-STARTPTS[aout]']
    args += ['-filter_complex', ';'.join(graph), '-map', '[vout]', '-map', '[aout]',
             '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p',
             '-r', settings['fps_expression'], '-frames:v', str(frames),
             '-c:a', 'pcm_s16le', '-ar', '48000', '-ac', '2', '-t', _seconds(total), str(output)]
    run_media_command(args)


def _render_native_audio(scene, directory, *, volume=1, destination=None):
    """按画面裁切、变速和停留窗口生成对应的原声音轨。"""
    directory.mkdir(parents=True, exist_ok=True)
    parts = []
    for index, visual in enumerate(scene["visuals"]):
        output = directory / f"native_{index:04d}.wav"
        duration = _seconds(visual["duration_seconds"])
        args = _ffmpeg()
        if visual["kind"] == "video" and visual["metadata"]["has_audio"]:
            tempo = _tempo(visual["speed"])
            chain = (f"[0:a:0]asetpts=PTS-STARTPTS,atrim=start={_seconds(visual['trim_start'])}:"
                     f"duration={_seconds(visual['source_used_seconds'])},asetpts=PTS-STARTPTS,"
                     + (tempo + "," if tempo else ""))
            args += ["-i", visual["path"]]
        else:
            chain = "[0:a:0]"
            args += ["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={duration}"]
        chain += ("aresample=48000,aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
                  f"volume={_seconds(volume)},apad,atrim=duration={duration},asetpts=PTS-STARTPTS[a]")
        run_media_command(args + ["-filter_complex", chain, "-map", "[a]", "-c:a", "pcm_s16le",
                                  "-ar", "48000", "-ac", "2", str(output)])
        parts.append(output)
    listing = directory / "native.txt"
    _concat_list(parts, listing)
    final = destination or directory / "native.wav"
    codec = _sound_codec(final) if final.suffix == ".flac" else ["-c", "copy"]
    run_media_command(_ffmpeg() + ["-f", "concat", "-safe", "1", "-i", str(listing)] + codec
                      + ["-t", _seconds(scene["duration_seconds"]), str(final)])
    return final


def _join_audio(paths, scenes, output):
    """Join scene audio with the same cuts and crossfades as the picture."""
    args, graph = _ffmpeg() + ["-max_error_rate", "0"], []
    for index, path in enumerate(paths):
        args += ["-i", str(path)]
        graph.append(f"[{index}:a:0]asetpts=PTS-STARTPTS[a{index}]")
    audio = "a0"
    for index, scene in enumerate(scenes[1:], 1):
        transition, joined = scene["transition"], f"joined{index}"
        if transition["type"] == "cut":
            graph.append(f"[{audio}][a{index}]concat=n=2:v=0:a=1[{joined}]")
        else:
            graph.append(f"[{audio}][a{index}]acrossfade=d={_seconds(transition['duration_seconds'])}:c1=tri:c2=tri[{joined}]")
        audio = joined
    total = _seconds(scenes[-1]["end_seconds"])
    graph.append(f"[{audio}]apad,atrim=duration={total},asetpts=PTS-STARTPTS[aout]")
    run_media_command(args + ["-filter_complex", ";".join(graph), "-map", "[aout]", "-c:a", "pcm_s16le",
                              "-ar", "48000", "-ac", "2", str(output)])


def _embed_subtitles(source, tracks, output):
    """Copy all picture and sound streams and add switchable mov_text subtitle tracks."""
    args = _ffmpeg() + ["-i", str(source)]
    for path, _ in tracks:
        args += ["-i", str(path)]
    args += ["-map", "0:v", "-map", "0:a"]
    for index, (_, title) in enumerate(tracks, 1):
        args += ["-map", f"{index}:s:0"]
    args += ["-c:v", "copy", "-c:a", "copy", "-c:s", "mov_text"]
    for index, (_, title) in enumerate(tracks):
        args += [f"-metadata:s:s:{index}", f"handler_name={title}", f"-metadata:s:s:{index}", "language=chi",
                 f"-disposition:s:{index}", "default" if index == 0 else "0"]
    run_media_command(args + ["-movflags", "+faststart", str(output)])


def _subtitle_warnings(timeline):
    # 两条独立字幕轨可以同时出现。每条轨上用结束最晚的一条检查嵌套重叠。
    for track in ("subtitles", "native_subtitles"):
        previous = None
        for cue in timeline[track]:
            if previous and cue["start_seconds"] < previous["end_seconds"] - 1e-6:
                yield {"code": "subtitle_overlap", "severity": "warning", "path": track,
                       "message": "同轨字幕重叠，请核对两条字幕是否需要同时显示。",
                       "details": {"scene_id": cue["scene_id"], "previous_scene_id": previous["scene_id"],
                                   "start_seconds": cue["start_seconds"],
                                   "end_seconds": min(previous["end_seconds"], cue["end_seconds"])}}
            if not previous or cue["end_seconds"] > previous["end_seconds"]:
                previous = cue


def plan_timeline(root, manifest):
    """按合成时同样的媒体元数据和时间规则计算，不创建输出目录或写入工程。"""
    if not isinstance(manifest, dict) or not isinstance(manifest.get("scenes"), list) or not manifest["scenes"]:
        raise NTFError("compose_invalid", "Manifest must contain a nonempty scenes list.")
    if manifest.get("transitions"):
        raise NTFError("compose_unsupported", "Specify each incoming transition in scene.transition; a separate transitions track is unsupported.")
    settings = _settings(manifest)
    scenes, cues, cache = [], [], {}
    cursor = 0.0
    seen = set()
    for raw in manifest["scenes"]:
        transition = _transition(raw.get('transition') if isinstance(raw, dict) else None, settings['fps'])
        overlap = transition['duration_seconds']
        if overlap and not scenes:
            raise NTFError('transition_invalid', 'The first scene has no previous scene to overlap.')
        scene, local_cues = _plan_scene(root, raw, settings, cursor - overlap, cache)
        scene['transition'] = transition
        if overlap:
            previous = scenes[-1]
            if overlap >= scene['duration_seconds'] or overlap + previous['transition']['duration_seconds'] >= previous['duration_seconds'] - 1e-8:
                raise NTFError('transition_too_long', 'Transitions must leave each scene at least one non-overlapped frame.')
            if previous['audio'] and scene['audio'] and not transition['allow_narration_overlap']:
                previous_end = previous['start_seconds'] + previous['audio']['start_seconds'] + previous['audio']['duration_seconds']
                current_start = scene['start_seconds'] + scene['audio']['start_seconds']
                if previous_end > current_start + 1e-6:
                    raise NTFError('transition_narration_overlap', '转场会让两段旁白同时讲话；缩短转场、留出前后停顿，或明确 allow_narration_overlap。')
            if any(a['end_seconds'] > b['start_seconds'] + 1e-6 and a['start_seconds'] < b['end_seconds'] - 1e-6
                   for a in cues if a['scene_id'] == previous['id'] for b in local_cues):
                raise NTFError('transition_subtitle_overlap', '转场会让两段旁白字幕重叠；请把字幕时点安排在各自可读窗口。')
            if any(a['position'] == b['position'] and a['end_seconds'] > b['start_seconds'] + 1e-6
                   and a['start_seconds'] < b['end_seconds'] - 1e-6
                   for a in previous['text_overlays'] for b in scene['text_overlays']):
                raise NTFError('transition_text_overlap', '转场会让同一位置的画面文字重叠；调整时点或位置。')
        if scene["id"] in seen:
            raise NTFError("compose_invalid", "Scene ids must be unique.")
        seen.add(scene["id"])
        scenes.append(scene)
        cues.extend(local_cues)
        cursor = scene["end_seconds"]
    cues.sort(key=lambda cue: (cue["start_seconds"], cue["end_seconds"]))
    native_cues = sorted((cue for scene in scenes for cue in scene["native_subtitles"]),
                         key=lambda cue: (cue["start_seconds"], cue["end_seconds"]))
    from .audio_post import plan_background
    voice_windows = [(s['start_seconds'] + s['audio']['start_seconds'],
                      s['start_seconds'] + s['audio']['start_seconds'] + s['audio']['duration_seconds'])
                     for s in scenes if s['audio']]
    background = plan_background(root, manifest.get('background_audio'), cursor, cache, voice_windows)
    timeline = {"schema_version": 1, "status": "planned", "output": settings, "duration_seconds": cursor,
                "scenes": scenes, "subtitles": cues, "native_subtitles": native_cues,
                "background_audio": background,
                "timing_source": "actual media metadata; output windows rounded up to complete frames"}
    return timeline, {Path(path) for path in cache}


def compose(project_root: Path, manifest: dict, output_dir: Path, render: bool = True, stems: bool = False,
            *, reuse=None, track_files=None) -> dict:
    """Plan and optionally render an explicit scene manifest.

    A video may be trimmed to a known narration window. Extending past its end
    needs ``hold: true``; this holds only the final image and pads native sound
    with silence. Subtitle times are local to narration by default, or local to
    the scene for native audio; ``subtitles_offset_seconds`` overrides that offset.
    ``stems`` also writes the scene audio and each background layer as WAV files.
    """
    root = Path(project_root).expanduser().resolve()
    output_dir = project_path(root, output_dir, must_exist=False)
    from .audio_post import final_audio_arguments
    timeline, inputs = plan_timeline(root, manifest)
    scenes, settings, cursor = timeline["scenes"], timeline["output"], timeline["duration_seconds"]
    cues, native_cues = timeline["subtitles"], timeline["native_subtitles"]
    background = timeline["background_audio"]
    video_path = output_dir / "video.mp4"
    timeline_path = output_dir / "timeline.json"
    subtitle_path = output_dir / "subtitles.srt" if cues and settings["subtitles_mode"] != "none" else None
    native_subtitle_path = (output_dir / "native_subtitles.srt"
                            if native_cues and settings["subtitles_mode"] != "none" else None)
    inputs.update(Path(s["subtitles_path"]) for s in scenes if s["subtitles_path"])
    inputs.update(Path(s["native_subtitles_path"]) for s in scenes if s["native_subtitles_path"])
    for generated in (video_path, timeline_path, subtitle_path, native_subtitle_path):
        if generated and generated in inputs:
            raise NTFError("output_input_collision", "Output files must not replace source media or subtitles.")
    if any(path.is_relative_to(output_dir) for path in inputs):
        raise NTFError("output_input_collision", "Use a separate render directory outside the selected source files.")
    if video_path.exists():
        raise NTFError("output_exists", "Choose a new render directory to preserve the existing MP4.")
    if output_dir.exists() and not output_dir.is_dir():
        raise NTFError("compose_invalid", "output_dir is not a directory.")
    output_dir.mkdir(parents=True, exist_ok=True)
    if subtitle_path:
        subtitle_path.write_text(subtitles_text(cues), encoding="utf-8")
    if native_subtitle_path:
        native_subtitle_path.write_text(subtitles_text(native_cues), encoding="utf-8")
    timeline_path.write_text(json.dumps(timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    result = {"video_path": None, "mp4_path": None, "timeline_path": str(timeline_path),
              "subtitles_path": str(subtitle_path) if subtitle_path else None,
              "native_subtitles_path": str(native_subtitle_path) if native_subtitle_path else None,
              "audio_tracks": settings["audio_tracks"],
              "duration_seconds": cursor, "scenes": scenes, "rendered": False}
    warnings = list(_subtitle_warnings(timeline))
    if warnings:
        result["warnings"] = warnings
    if not render:
        return result
    # Check the actual renderer before spending time encoding all scene segments.
    from .text_overlay import prepare_text_renderer, burn_text
    overlay_events = [event for scene in scenes for event in scene["text_overlays"]]
    burn_cues = cues if settings["subtitles_mode"] == "burn" else []
    try:
        text_renderer = prepare_text_renderer(root, settings, burn_cues, overlay_events)
    except NTFError as exc:
        timeline.update(status="failed", error={"code": exc.code, "message": str(exc)})
        timeline_path.write_text(json.dumps(timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        raise
    settings["selected_text_renderer"] = text_renderer
    segment_root = output_dir / "segments"
    segment_root.mkdir(exist_ok=True)
    playlists = ExitStack()
    try:
        from .segments import flac_support
        support = reuse.flac if reuse else flac_support()
        audio_format = "flac" if support["read"] and support["write"] else "wav"
        rendered = []
        wrote_wav = False
        for i, scene in enumerate(scenes):
            cached = reuse.lookup(manifest["scenes"][i], scene, settings) if reuse else None
            if audio_format == "wav" and not (cached and "audio" in cached):
                wrote_wav = True
            rendered.append(_render_scene(scene, settings, segment_root / f"scene_{i:04d}", audio_format, cached))
        if wrote_wav:
            result.setdefault("warnings", []).append({
                "code": "flac_unavailable", "severity": "warning", "path": "segment_cache",
                "message": "当前 FFmpeg 缺少 FLAC 读写支持，新生成的镜头声音已使用无损 WAV。",
                "details": support})
        if track_files is not None:
            track_files.extend(rendered)
        if reuse:
            result["reuse"] = reuse.report
        hard_cuts = all(scene['transition']['type'] == 'cut' for scene in scenes)
        if not hard_cuts:
            joined = segment_root / 'joined.mov'
            _join_scenes(rendered, scenes, settings, joined)
            picture_input = ['-i', str(joined)]
            audio_index = 0
            cut_samples = None
        else:
            picture_input = _cut_input([pair["video"] for pair in rendered], playlists,
                                       segment_root / "scenes.txt", windows=scenes)
            sounds = [pair["audio"] for pair in rendered]
            if len({path.suffix for path in sounds}) == 1:
                picture_input += _cut_input(sounds, playlists)
            else:
                # concat 解复用器要求所有片段编码一致。混排时分别解码后按镜头顺序连接。
                mixed = segment_root / "mixed_full.wav"
                _join_audio(sounds, scenes, mixed)
                picture_input += ["-i", str(mixed)]
            audio_index = 1
            cut_samples = round(cursor * 48000)
        partial = output_dir / "video.partial.mp4"
        audio_inputs, audio_filters, stem_labels = final_audio_arguments(
            settings, background, cursor, stems=stems, audio_index=audio_index, cut_samples=cut_samples)
        native_input = []
        if settings["audio_tracks"] == "dual":
            native_parts = [_render_native_audio(scene, segment_root / f"scene_{i:04d}") for i, scene in enumerate(scenes)]
            native_track = segment_root / "native_full.wav"
            _join_audio(native_parts, scenes, native_track)
            native_input = ['-i', str(native_track)]
        # 解码丢包时让 FFmpeg 返回失败，避免仅凭容器时长接受缺音的文件。
        args = _ffmpeg() + ["-max_error_rate", "0"] + picture_input + audio_inputs + native_input + ['-map', '0:v:0']
        if audio_filters:
            args += ['-filter_complex', audio_filters, '-map', '[master]']
        else:
            args += ['-map', f'{audio_index}:a:0']
        if native_input:
            args += ['-map', f"{audio_index + 1 + audio_inputs.count('-i')}:a:0",
                     '-metadata:s:a:0', 'handler_name=旁白混音', '-metadata:s:a:0', 'language=chi', '-disposition:a:0', 'default',
                     '-metadata:s:a:1', 'handler_name=原声', '-metadata:s:a:1', 'language=chi', '-disposition:a:1', '0']
        if text_renderer == "libass":
            style = (f"FontName={settings['subtitle_font']},FontSize={_seconds(settings['subtitle_font_size'])},"
                     "Outline=1,MarginV=16")
            args += ["-vf", f"subtitles=filename=subtitles.srt:force_style='{style}'", "-c:v", "libx264",
                     "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-threads", "1"]
        elif hard_cuts:
            args += _copy_picture(settings, (v for scene in scenes for v in scene["visuals"]))
        else:
            args += ["-c:v", "copy"]
        args += ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-t", _seconds(cursor),
                 "-movflags", "+faststart", str(partial)]
        stem_files = []
        if stem_labels:
            stem_dir = output_dir / "stems"
            stem_dir.mkdir(exist_ok=True)
            for name, label in stem_labels:
                stem_path = stem_dir / f"{name}.wav"
                args += ["-map", label, "-c:a", "pcm_s16le", "-ar", "48000", "-t", _seconds(cursor), str(stem_path)]
                stem_files.append({"name": name, "path": str(stem_path)})
        run_media_command(args, cwd=output_dir)
        if text_renderer == "pillow":
            with_text = output_dir / "video.text.partial.mp4"
            burn_text(partial, with_text, root, settings, cursor, burn_cues, overlay_events)
            partial = with_text
        if settings["subtitles_mode"] == "embed":
            tracks = [(path, title) for path, title in ((subtitle_path, "旁白字幕"), (native_subtitle_path, "原声字幕")) if path]
            if tracks:
                with_subtitles = output_dir / "video.subtitles.partial.mp4"
                _embed_subtitles(partial, tracks, with_subtitles)
                partial = with_subtitles
        actual = probe(partial)
        tolerance = .5 / settings["fps"] if hard_cuts else max(0.1, 1.1 / settings["fps"])
        if abs(actual["duration_seconds"] - cursor) > tolerance:
            raise NTFError("render_duration_mismatch", "Rendered duration differs from the planned frame timeline.",
                           {"planned_seconds": cursor, "actual_seconds": actual["duration_seconds"]})
        partial.replace(video_path)
        actual["path"] = str(video_path)
        timeline.update(status="rendered", rendered_media=actual)
        timeline_path.write_text(json.dumps(timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        result.update(video_path=str(video_path), mp4_path=str(video_path), duration_seconds=actual["duration_seconds"],
                      rendered=True, media=actual)
        if stem_files:
            result["stems"] = stem_files
        return result
    except NTFError as exc:
        timeline.update(status="failed", error={"code": exc.code, "message": str(exc)})
        timeline_path.write_text(json.dumps(timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        raise
    finally:
        playlists.close()
