"""审片用显示时间。按帧号取图，变帧率和非零起点也能对齐到正在显示的帧。"""
from __future__ import annotations

from fractions import Fraction
from itertools import chain
import json
import math
import shutil
import subprocess
import tempfile
import threading

from .errors import NTFError
from .media import run_media_command


def video_times(source, info, *, until=None):
    stream = str(info['video_stream_index'])
    # 短窗口只索引到窗口之后。有重排或帧间长停顿时，先确认确实跨过了终点。
    partial = until is not None and 0 < until < info['duration_seconds'] - 2
    interval = ['-read_intervals', f'%+{until + 2:.6f}'] if partial else []
    probe_result = run_media_command(
        ['ffprobe', '-v', 'error', '-threads', 'auto', '-select_streams', stream, *interval, '-show_entries',
         'stream=time_base,start_pts,duration_ts:frame=best_effort_timestamp,duration,pkt_duration',
         '-of', 'json', str(source)], timeout=300)
    data = json.loads(probe_result.stdout)
    frames = data.get('frames', [])
    try:
        ticks = [int(frame['best_effort_timestamp']) for frame in frames]
        stream_info = data['streams'][0]
        unit = Fraction(stream_info['time_base'])
        first, last = ticks[0], ticks[-1]
    except (KeyError, IndexError, ValueError, TypeError, ZeroDivisionError):
        raise NTFError('compare_no_frame', '视频缺少可定位画面的时间戳。', {'input': str(source)}) from None
    if unit <= 0 or any(b < a for a, b in zip(ticks, ticks[1:])):
        raise NTFError('compare_no_frame', '视频帧的显示时间顺序无效。', {'input': str(source)})
    if partial and (last - first) * unit < until:
        return video_times(source, info)

    duration = Fraction(str(info['duration_seconds']))
    if stream_info.get('duration_ts') is not None:
        duration = (int(stream_info.get('start_pts', first)) + int(stream_info['duration_ts']) - first) * unit
    elif not partial:
        last_duration = frames[-1].get('duration') or frames[-1].get('pkt_duration')
        if last_duration and int(last_duration) > 0:
            duration = (last - first + int(last_duration)) * unit
    if duration <= 0:
        raise NTFError('media_duration_unknown', '视频缺少有效的显示时长。')
    # 先用原始时间基换算，再按 JSON 对外提供的浮点秒数检索。否则 1/30 写回命令时
    # 会变成略小的十进制分数，二分查找会误取上一帧。
    return [float((tick - first) * unit) for tick in ticks], duration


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
    selected = sorted(set(indices))
    expr, decoded = _selection(selected)
    vf = f"trim=end_frame={selected[-1] + 1},select='{expr}'"
    if max_side:
        vf += (f",scale='min(iw,{max_side})':'min(ih,{max_side})'"
               ":force_original_aspect_ratio=decrease:flags=area")
    args = ['ffmpeg', '-hide_banner', '-v', 'error', '-nostdin', '-i', str(source),
            '-map', f"0:{info['video_stream_index']}", '-vf', vf, '-fps_mode', 'passthrough',
            '-pix_fmt', 'rgb24', '-c:v', 'ppm', '-f', 'image2pipe', '-']
    wanted = set(selected)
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
                    wanted.remove(index)
                    yield index, Image.frombytes('RGB', (w, h), data)
            if wanted or proc.wait():
                log.seek(0)
                raise NTFError('review_decode', '没有完整解出审片所需的帧，请检查源视频和 FFmpeg。',
                               {'missing': len(wanted), 'stderr': log.read().decode(errors='replace')[-2000:]})
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()
