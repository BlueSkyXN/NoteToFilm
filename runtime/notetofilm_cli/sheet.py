"""Timestamped contact sheets that let an Agent look through a video by time."""
from __future__ import annotations

import math
import re
import shutil
import tempfile
from pathlib import Path

from .errors import NTFError
from .io import atomic_json, read_json
from .media import probe, run_media_command

MAX_FRAMES = 600


def _label_font(size):
    from PIL import ImageFont
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _read_timeline(path, info):
    from .preview import _timeline
    data = read_json(path)
    windows = _timeline(data, info.get('duration_seconds'), info.get('fps') or 30)
    transitions = {}
    for scene in data['scenes']:
        transition = scene.get('transition') if isinstance(scene.get('transition'), dict) else {}
        seconds = transition.get('duration_seconds', 0) or 0
        transitions[scene['id']] = (str(transition.get('type', 'cut')),
                                    float(seconds) if isinstance(seconds, (int, float)) and math.isfinite(seconds) else 0.0)
    cues = []
    for cue in data.get('subtitles', []) if isinstance(data.get('subtitles'), list) else []:
        if isinstance(cue, dict) and isinstance(cue.get('text'), str) and all(
                isinstance(cue.get(k), (int, float)) and not isinstance(cue.get(k), bool) for k in ('start_seconds', 'end_seconds')):
            cues.append((float(cue['start_seconds']), float(cue['end_seconds']), cue['text']))
    return windows, transitions, cues


def _windows(info, start, end, cuts, cut_padding, timeline):
    duration = info['duration_seconds']
    if cuts:
        if timeline is None:
            raise NTFError('sheet_parameters', '--cuts 需要同时提供 --timeline。')
        windows, transitions, _ = timeline
        ordered = sorted(windows.items(), key=lambda item: item[1][0])
        result = []
        for (previous, _), (scene_id, (scene_start, _)) in zip(ordered, ordered[1:]):
            kind, seconds = transitions.get(scene_id, ('cut', 0.0))
            label = f'cut {previous}>{scene_id}' + ('' if kind == 'cut' else f' {kind} {seconds:g}s')
            result.append({'label': label, 'start_seconds': max(0.0, scene_start - cut_padding),
                           'end_seconds': min(duration, scene_start + seconds + cut_padding)})
        if not result:
            raise NTFError('sheet_parameters', '时间表只有一个镜头，没有可查看的剪点。')
        return result
    start = 0.0 if start is None else start
    end = duration if end is None else min(end, duration)
    if not 0 <= start < end:
        raise NTFError('sheet_parameters', '查看窗口须位于视频时长之内，且起点早于终点。')
    return [{'label': 'full' if start == 0 and end == duration else 'window',
             'start_seconds': start, 'end_seconds': end}]


def _fixed_frames(source, window, fps, cell_width, quality, frames_dir):
    start, end = window['start_seconds'], window['end_seconds']

    # 按窗口起点划分取样间隔，保留每格首帧在全片中的原始时间戳。
    def bucket(stamp):
        return f'floor(({stamp}-{start:.12f})*{fps:g}+1e-6)'

    select = f"select='isnan(prev_selected_t)+gt({bucket('t')},{bucket('prev_selected_t')})'"
    # 变帧率视频的首个新帧可能晚于起点。直接按全片时间截断，避免从该帧再算一遍窗口时长。
    log = run_media_command(['ffmpeg', '-hide_banner', '-nostdin', '-copyts', '-start_at_zero',
                             '-ss', f'{start:.6f}', '-i', str(source), '-an',
                             '-vf', f'trim=end={end:.6f},{select},showinfo,scale={cell_width}:-2', '-fps_mode', 'vfr',
                             '-q:v', str(quality), str(frames_dir / 'f_%05d.jpg')], timeout=600).stderr
    # pts_time 是格式化的显示值。用整数 PTS 和时间基判定剪点两侧的镜号与字幕。
    base = re.search(r'Parsed_showinfo.*?config in time_base:\s*(\d+)/(\d+)', log)
    num, den = map(int, base.groups()) if base else (0, 0)
    ticks = re.findall(r'Parsed_showinfo.*?\bpts:\s*(-?\d+)', log)
    files = sorted(frames_dir.glob('f_*.jpg'))
    if not files or len(ticks) != len(files) or not num or not den:
        raise NTFError('sheet_no_frames', '该窗口没有解出可标注时间的画面；检查起止时间或源视频。',
                       {'window': window, 'frames': len(files), 'timestamps': len(ticks)})
    return [{'path': path, 'time_seconds': int(tick) * num / den} for path, tick in zip(files, ticks)]


def contact_sheet(source, *, output, fps=None, start=None, end=None, timeline=None, cuts=False,
                  cut_padding=.5, cell_width=320, columns=4, max_cells=24, jpeg_quality=80,
                  adaptive=False, changes=False, events=None, budget=None):
    """Write JPEG contact sheets plus sheet.json; frames are labelled with source time and scene IDs."""
    try:
        from PIL import Image, ImageDraw
    except ImportError as exc:
        raise NTFError('render_dependency_missing', '联系表需要 render 依赖中的 Pillow。') from exc
    from .changes import DEFAULT_FPS, ReviewWindow
    review = adaptive or changes or events is not None
    if review and cuts:
        raise NTFError('sheet_parameters', '剪点联系表请单独使用 --cuts，自动选帧或事件检查另选输出目录。')
    if budget is not None and (not review or type(budget) is not int or not 2 <= budget <= MAX_FRAMES):
        raise NTFError('sheet_parameters', f'--budget 只用于 --adaptive、--changes 或 --events，取 2–{MAX_FRAMES}。')
    if events is not None and not (adaptive or changes) and fps is not None:
        raise NTFError('sheet_parameters', '单独按事件取帧由事件时间决定，请去掉 --fps 或加 --adaptive。')
    if fps is None:
        fps = DEFAULT_FPS if review else 2.0
    numbers = [v for v in (fps, start, end, cut_padding) if v is not None]
    if any(isinstance(v, bool) or not math.isfinite(v) for v in numbers) or not 0 < fps <= 30 or cut_padding < 0:
        raise NTFError('sheet_parameters', '采样帧率须在 0–30 之间，窗口与剪点余量须为有限的非负秒数。')
    if not 80 <= cell_width <= 960 or not 1 <= columns <= 8 or not columns <= max_cells <= 64 or not 1 <= jpeg_quality <= 95:
        raise NTFError('sheet_parameters', '使用 80–960 的格宽、1–8 列、每张不超过 64 格及 1–95 的 JPEG 质量。')
    source = Path(source).expanduser().resolve()
    info = probe(source)
    if info['kind'] != 'video' or not info.get('duration_seconds'):
        raise NTFError('sheet_parameters', '联系表只处理可测得时长的视频。')
    output = Path(output).expanduser().resolve()
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise NTFError('output_exists', '选择一个空目录保存联系表，保留之前的查看记录。')
    if source.is_relative_to(output):
        raise NTFError('output_input_collision', '联系表目录不能包含源视频。')
    if review:
        # 事件和变化以首个显示帧为零点，时间表也须按同一画面时钟核对。
        clock = ReviewWindow(source, info, start, end, require_duration=bool(timeline))
        info = {**info, 'duration_seconds': float(clock.duration)}
    parsed = _read_timeline(timeline, info) if timeline else None
    if not review:
        windows = _windows(info, start, end, cuts, cut_padding, parsed)
        planned = sum(max(1, math.ceil((w['end_seconds'] - w['start_seconds']) * fps)) for w in windows)
        if planned > MAX_FRAMES:
            raise NTFError('sheet_too_many_frames', f'本次约需 {planned} 帧，超过 {MAX_FRAMES}；降低 --fps 或缩小查看窗口。',
                           {'planned_frames': planned, 'limit': MAX_FRAMES})
    quality = max(2, min(31, round(31 - jpeg_quality * 29 / 95)))
    font, small = _label_font(15), _label_font(13)
    scene_windows, _, cues = parsed if parsed else ({}, {}, [])
    result = {'video': str(source), 'media': {k: info.get(k) for k in ('duration_seconds', 'width', 'height', 'fps', 'has_audio')},
              'fps': fps, 'timeline': str(Path(timeline).expanduser().resolve()) if timeline else None,
              'windows': [], 'sheets': []}
    rate_label = f'{fps:g} fps'
    if review:
        from .review_sheet import plan_review, prepare_images
        frames, details, meta = plan_review(clock, fps=fps, scenes=scene_windows,
                                            adaptive=adaptive, changes=changes, events=events, budget=budget or 96)
        result.update(meta)
        if meta['mode'] == 'events':
            result['fps'] = None
            rate_label = 'event times'
        else:
            rate_label = f'scan {fps:g} fps'
        windows = [{'label': meta['mode'], 'start_seconds': float(clock.start), 'end_seconds': float(clock.end)}]
    output.mkdir(parents=True, exist_ok=True)
    sheet_number = 0
    work = Path(tempfile.mkdtemp(prefix='frames-', dir=output))
    try:
        for index, window in enumerate(windows, 1):
            frames_dir = work / f'w{index:03d}'
            frames_dir.mkdir()
            if review:
                result['detail_sheets'] = prepare_images(clock, frames, details, frames_dir, output,
                                                         cell_width, jpeg_quality, font)
            else:
                frames = _fixed_frames(source, window, fps, cell_width, quality, frames_dir)
            for frame in frames:
                # 起点和终点使用相同的微秒容差，避免硬切首帧仍带着前一镜的编号和字幕。
                t = frame['time_seconds'] + 1e-6
                frame['scene_ids'] = [sid for sid, (a, b) in scene_windows.items() if a <= t < b]
                frame['subtitle'] = next((text for a, b, text in cues if a <= t < b), None)
            record = {**window, 'sheets': []}
            for first in range(0, len(frames), max_cells):
                batch = frames[first:first + max_cells]
                sheet_number += 1
                with Image.open(batch[0]['path']) as sample:
                    cell_w, cell_h = sample.size
                label_h, header_h, gap = 22, 26, 4
                rows = math.ceil(len(batch) / columns)
                sheet = Image.new('RGB', (columns * (cell_w + gap) + gap, header_h + rows * (cell_h + label_h + gap) + gap), (24, 24, 24))
                draw = ImageDraw.Draw(sheet)
                draw.text((gap + 2, 5), f"{window['label']}  {window['start_seconds']:.2f}-{window['end_seconds']:.2f}s  "
                          f"{rate_label}  part {first // max_cells + 1}", fill=(235, 235, 235), font=font)
                for n, frame in enumerate(batch):
                    x = gap + (n % columns) * (cell_w + gap)
                    y = header_h + (n // columns) * (cell_h + label_h + gap)
                    with Image.open(frame['path']) as image:
                        sheet.paste(image.convert('RGB'), (x, y))
                    scenes = '/'.join(frame['scene_ids'])
                    caption = f"{frame['time_seconds']:.2f}s  {scenes}"
                    if review:
                        tags = [r for r in frame['reasons'] if r.startswith(('E', 'C'))]
                        caption = f"{frame['time_seconds']:.3f}s  {scenes}  {' '.join(tags[:4])}".rstrip()
                        if len(tags) > 4:
                            caption += f' +{len(tags) - 4}'
                        while draw.textlength(caption, font=small) > cell_w - 6:
                            caption = caption[:-1]
                    draw.text((x + 3, y + cell_h + 3), caption, fill=(255, 214, 102), font=small)
                target = output / f'sheet_{sheet_number:03d}.jpg'
                sheet.save(target, quality=jpeg_quality)
                entry = {'path': str(target), 'window': window['label'],
                         'frames': [{k: v for k, v in f.items() if k != 'path'} for f in batch]}
                record['sheets'].append(str(target))
                result['sheets'].append(entry)
            result['windows'].append(record)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    atomic_json(output / 'sheet.json', result)
    result['sheet_json'] = str(output / 'sheet.json')
    return result
