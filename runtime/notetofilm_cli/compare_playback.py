"""截取两段动作的共同区间，按各自的显示时间导出离线同步回放页。"""
from __future__ import annotations

import base64
from bisect import bisect_left, bisect_right
from io import BytesIO
import json
import math
from pathlib import Path
import tempfile
import wave

from .changes import ReviewWindow
from .compare import _crop, _crop_frame, _parse_input
from .errors import NTFError
from .media import probe, run_media_command
from .review_frames import video_frames
from .review_media import audio_window, publish_review


def _timeline(windows, anchors, before, after):
    """事件可以落在一帧中间。保留该时刻，任一侧换帧时，另一侧继续显示当时的原帧。"""
    start = -min(before, *anchors)
    stop = min(after, *(float(w.duration) - a for w, a in zip(windows, anchors)))
    # 查首尾帧和并合两侧换帧时刻都在同一相对时钟上进行。不能拿舍入后的偏移加回原片。
    start, stop = round(start, 9), round(stop, 9)
    if stop <= 0 or stop - start < .001:
        raise NTFError('compare_parameters', '事件过于接近片尾或共同区间不足 1 毫秒，请调整事件或区间。')
    ticks = {start, 0.0}
    tracks = []
    for w, anchor in zip(windows, anchors):
        def offset(stamp):
            return round(stamp - anchor, 9)

        first = bisect_right(w.times, start, key=offset) - 1
        limit = bisect_left(w.times, stop, key=offset)
        offsets = [offset(t) for t in w.times[first:limit]]
        if not offsets or any(x >= y for x, y in zip(offsets, offsets[1:])):
            raise NTFError('review_timing', '无法区分回放区间的帧时间，请核对视频的显示时间戳。')
        tracks.append((first, offsets))
        ticks.update(offsets[1:])
    if sum(len(offsets) for _, offsets in tracks) > 1200:
        raise NTFError('compare_parameters', '两个区间合计超过 1200 帧，请缩短 --window。')
    steps = []
    for t in sorted(ticks):
        pair = [first + bisect_right(offsets, t) - 1 for first, offsets in tracks]
        # clip 用微秒时钟。同一次换帧可能被记成相差不到一微秒的两步。
        # 只有双方恰好各前进一帧才合并，保留起点、事件和每一张原帧。
        if (len(steps) >= 2 and t != 0 and steps[-1]['offset_seconds'] != 0
                and round(t - steps[-1]['offset_seconds'], 9) <= .000001
                and all(current == previous + 1 for previous, current in zip(steps[-2]['frames'], pair))):
            steps.pop()
        steps.append({'offset_seconds': t, 'frames': pair})
    return start, stop, steps


def _pictures(window, indices, region, max_side, remaining):
    frames = []
    # 小裁区要在原片上截取，随后才缩放。整幅画面直接让 FFmpeg 缩小。
    for _, frame in video_frames(window.source, window.info, indices, max_side=None if region else max_side):
        if region:
            frame = _crop_frame(frame, region)
            frame.thumbnail((max_side, max_side))
        remaining -= frame.width * frame.height
        if remaining < 0:
            raise NTFError('compare_parameters', '回放画面合计超过 9600 万像素，请缩短 --window 或减小 --cell-width。')
        buf = BytesIO()
        frame.save(buf, 'JPEG', quality=90)
        frames.append(base64.b64encode(buf.getvalue()).decode('ascii'))
    return frames, remaining


def _sound(window, stream, start, duration):
    """沿用 clip 的音画时钟。只带走窗口内的双声道采样，缺音区间补静音。"""
    filters = audio_window(window.origin + start, duration)
    filters += f',apad=whole_dur={duration:.9f},atrim=duration={duration:.9f}'
    pcm = run_media_command([
        'ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-copyts', '-i', window.source,
        '-map', f'0:{stream}', '-af', filters, '-ar', '48000', '-ac', '2', '-f', 's16le', '-',
    ], text=False).stdout
    if abs(len(pcm) / (48000 * 4) - duration) > .002 or not pcm:
        raise NTFError('review_timing', '试听音轨的实际时长与画面不符，请检查音轨或去掉 --with-audio。')
    buf = BytesIO()
    with wave.open(buf, 'wb') as wav:
        wav.setparams((2, 2, 48000, 0, 'NONE', 'NONE'))
        wav.writeframes(pcm)
    return base64.b64encode(buf.getvalue()).decode('ascii')


def compare_playback(inputs, *, output, before, after, with_audio=False, crop=None, labels=None, max_side=480):
    if len(inputs) != 2 or (labels is not None and len(labels) != 2):
        raise NTFError('compare_parameters', '回放需要两个视频。自定义标签时请依次给出两个 --label。')
    if not (math.isfinite(before) and math.isfinite(after) and before >= 0 and after > 0 and before + after <= 12):
        raise NTFError('compare_parameters', '--window 前段秒数须非负，后段须为正，合计最多 12 秒。')
    if not 120 <= max_side <= 960:
        raise NTFError('compare_parameters', '回放画面长边上限 --cell-width 须在 120–960 之间。')
    region = _crop(crop)
    output = Path(output).expanduser().resolve()
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise NTFError('output_exists', '选择一个空目录保存对比结果，保留之前的查看记录。')

    windows, anchors = [], []
    for raw in inputs:
        path, anchor = _parse_input(raw)
        if anchor is None:
            raise NTFError('compare_parameters', '请用 FILE@秒数 分别指定两个视频中的事件时刻。')
        info = probe(path)
        if info['kind'] != 'video':
            raise NTFError('compare_parameters', '同步回放只接受视频，比较静图时请去掉 --window。')
        window = ReviewWindow(path, info, end=anchor + after, strict=True)
        if anchor >= float(window.duration):
            raise NTFError('compare_parameters', '事件时刻须早于画面终点。', {'duration_seconds': float(window.duration)})
        windows.append(window)
        anchors.append(anchor)
    start, stop, steps = _timeline(windows, anchors, before, after)
    tracks, details, media = [], [], []
    remaining = 96_000_000  # 限制浏览器同时解码的画面总量。
    for i, (window, anchor) in enumerate(zip(windows, anchors)):
        indices = range(steps[0]['frames'][i], steps[-1]['frames'][i] + 1)
        frames, remaining = _pictures(window, indices, region, max_side, remaining)
        stream = window.info.get('audio_stream_index') if with_audio else None
        sound = _sound(window, stream, anchor + start, stop - start) if stream is not None else None
        media.append({'images': frames, 'audio': sound})
        track = {'label': labels[i] if labels else '', 'anchor_seconds': anchor,
                 'first_frame': indices.start, 'frame_count': len(indices), 'audio_stream_index': stream}
        tracks.append(track)
        details.append(dict(track, frame_times=window.times[indices.start:indices.stop]))

    summary = {'start_offset_seconds': start, 'end_offset_seconds': stop, 'crop': region,
               'anchor_step': next(i for i, step in enumerate(steps) if step['offset_seconds'] == 0),
               'step_count': len(steps), 'inputs': tracks}
    report = dict(summary, inputs=details, steps=steps)
    # 标签只作数据，不能结束 script 标签。页面不引用原片或本机路径。
    data = json.dumps(dict(report, media=media), allow_nan=False, separators=(',', ':')).replace('<', r'\u003c')
    template = Path(__file__).with_name('data') / 'compare.html'
    output.mkdir(parents=True, exist_ok=True)
    page, mapping = output / 'index.html', output / 'compare.json'
    with tempfile.TemporaryDirectory(dir=output, prefix='.ntf-compare-') as tmp:
        staged = Path(tmp) / 'index.html'
        staged.write_text(template.read_text(encoding='utf-8').replace('/*DATA*/', data), encoding='utf-8')
        publish_review(staged, page, mapping, report)
    return dict(summary, page=str(page), compare_json=str(mapping))
