"""审片用显示时间。按帧号取图，变帧率和非零起点也能对齐到正在显示的帧。"""
from __future__ import annotations

from fractions import Fraction
from itertools import chain
import json
import math
import re
import shutil
import subprocess
import tempfile
import threading

from .errors import NTFError
from .media import run_media_command


def video_times(source, info, *, until=None):
    times, duration, _ = video_clock(source, info, until=until)
    return times, duration


def video_clock(source, info, *, until=None, strict=False, require_duration=False):
    """返回相对首帧的时间、片长及首帧在容器中的时间，供声音和画面对齐。"""
    stream = str(info['video_stream_index'])
    # 短窗口只索引到窗口之后。有重排或帧间长停顿时，先确认确实跨过了终点。
    partial = until is not None and 0 < until < info['duration_seconds'] - 2
    interval = ['-read_intervals', f'%+{until + 2:.6f}'] if partial else []
    probe_result = run_media_command(
        ['ffprobe', '-v', 'error', '-threads', 'auto', '-select_streams', stream, *interval, '-show_entries',
         'stream=time_base,start_pts,duration_ts:stream_tags=DURATION:frame=best_effort_timestamp,duration,pkt_duration',
         '-of', 'json', str(source)], timeout=300)
    if strict and probe_result.stderr.strip():
        raise NTFError('review_decode', '建立时间索引时遇到解码错误，请先用 inspect --decode 核对原片。',
                       {'stderr': probe_result.stderr[-2000:]})
    data = json.loads(probe_result.stdout)
    frames = data.get('frames', [])
    try:
        ticks = [int(frame['best_effort_timestamp']) for frame in frames]
        stream_info = data['streams'][0]
        unit = Fraction(stream_info['time_base'])
        first, last = ticks[0], ticks[-1]
    except (KeyError, IndexError, ValueError, TypeError, ZeroDivisionError):
        raise NTFError('compare_no_frame', '视频缺少可定位画面的时间戳。', {'input': str(source)}) from None
    if unit <= 0 or any(b < a or (strict and b == a) for a, b in zip(ticks, ticks[1:])):
        raise NTFError('compare_no_frame', '视频帧的显示时间顺序无效。', {'input': str(source)})
    if partial and ((last - first) * unit < until or
                    ((strict or require_duration) and stream_info.get('duration_ts') is None)):
        # 只有容器时长时，非零起点或较长的其他轨道会把片尾算得过晚。
        return video_clock(source, info, strict=strict)

    duration = Fraction(str(info['duration_seconds']))
    if stream_info.get('duration_ts') is not None:
        duration = (int(stream_info.get('start_pts', first)) + int(stream_info['duration_ts']) - first) * unit
    elif not partial:
        last_duration = frames[-1].get('duration') or frames[-1].get('pkt_duration')
        if last_duration and int(last_duration) > 0:
            duration = (last - first + int(last_duration)) * unit
            # Matroska 常以毫秒为刻度，60 fps 的末帧可能记成 16 或 17 ms。
            # 仅在一个刻度内用该轨的结束标记消除舍入差，不用其他轨道的片尾延长画面。
            tag = stream_info.get('tags', {}).get('DURATION', '')
            match = re.fullmatch(r'(\d{1,8}):([0-5]\d):([0-5]\d(?:\.\d{1,9})?)', tag)
            if strict and match:
                h, m, s = match.groups()
                length = 3600 * int(h) + 60 * int(m) + Fraction(s) - first * unit
                if length > (last - first) * unit and abs(length - duration) <= min(unit, Fraction(1, 1000)):
                    duration = length
    if duration <= 0:
        raise NTFError('media_duration_unknown', '视频缺少有效的显示时长。')
    # 先用原始时间基换算，再按 JSON 对外提供的浮点秒数检索。否则 1/30 写回命令时
    # 会变成略小的十进制分数，二分查找会误取上一帧。
    return [float((tick - first) * unit) for tick in ticks], duration, float(first * unit)


def _select_expr(indices):
    # FFmpeg 对表达式深度有限制。按帧号二分，避免把数百个 eq 连成左深树。
    if len(indices) <= 12:
        return '+'.join(f'eq(n,{i})' for i in indices)
    mid = len(indices) // 2
    return f'if(lt(n,{indices[mid]}),{_select_expr(indices[:mid])},{_select_expr(indices[mid:])})'


def _selection(indices):
    # 只回读少数原帧时精确选择。长片的分析帧避免把数千个 eq 写进命令行。
    if len(indices) <= 600:
        return _select_expr(indices), indices
    first, last = indices[0], indices[-1]
    # 最后一帧通常不在取样网格上。变帧率时步长可退化为 1，由读取端跳过多余帧。
    step = math.gcd(*(b - a for a, b in zip(indices, indices[1:-1])))
    expr = f'between(n,{first},{last - 1})*not(mod(n-{first},{step}))+eq(n,{last})'
    return expr, chain(range(first, last, step), [last])


def video_frames(source, info, indices, *, max_side=None):
    """按序解码选中的 RGB 帧。PPM 自带旋转后的尺寸，无需暂存长片的原始帧序列。"""
    try:
        from PIL import Image
    except ImportError as exc:
        raise NTFError('render_dependency_missing', '画面变化分析需要 render 依赖中的 Pillow。') from exc
    if not shutil.which('ffmpeg'):
        raise NTFError('media_tool_missing', '需要 FFmpeg 才能读取视频帧。')
    if isinstance(indices, range) and indices.step == 1:
        # 连续逐帧检查直接用范围，不为长片构建帧号集合和 select 表达式。
        decoded = wanted = indices
        vf = f'trim=start_frame={indices.start}:end_frame={indices.stop}'
    else:
        selected = sorted(set(indices))
        wanted = set(selected)
        expr, decoded = _selection(selected)
        vf = f"trim=end_frame={selected[-1] + 1},select='{expr}'"
    if max_side:
        vf += (f",scale='min(iw,{max_side})':'min(ih,{max_side})'"
               ":force_original_aspect_ratio=decrease:flags=area")
    args = ['ffmpeg', '-hide_banner', '-v', 'error', '-nostdin', '-i', str(source),
            '-map', f"0:{info['video_stream_index']}", '-vf', vf, '-fps_mode', 'passthrough',
            '-pix_fmt', 'rgb24', '-c:v', 'ppm', '-f', 'image2pipe', '-']
    missing = len(wanted)
    with tempfile.TemporaryFile() as log, subprocess.Popen(args, stdout=subprocess.PIPE, stderr=log) as proc:
        timer = threading.Timer(900, proc.kill)
        timer.start()
        try:
            pipe = proc.stdout
            for index in decoded:
                if pipe.readline() != b'P6\n':
                    break
                w, h = map(int, pipe.readline().split())
                if pipe.readline() != b'255\n':
                    break
                data = pipe.read(w * h * 3)
                if len(data) != w * h * 3:
                    break
                if index in wanted:
                    missing -= 1
                    yield index, Image.frombytes('RGB', (w, h), data)
            if missing or proc.wait():
                log.seek(0)
                raise NTFError('review_decode', '没有完整解出审片所需的帧，请检查源视频和 FFmpeg。',
                               {'missing': missing, 'stderr': log.read().decode(errors='replace')[-2000:]})
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()
