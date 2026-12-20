"""导出本机审片文件和时间映射，不读取或修改制作工程。"""
from __future__ import annotations

from bisect import bisect_left
import json
import math
import os
from pathlib import Path
import tempfile

from .changes import ReviewWindow
from .errors import NTFError
from .media import probe, run_media_command
from .review_frames import video_clock


def _audio_track(info, index, no_audio, audio_only):
    if no_audio:
        return None
    tracks = info['audio_streams']
    if index is not None:
        for track in tracks:
            if track['index'] == index:
                return track
        raise NTFError('review_audio_stream', '请从 inspect 的 audio_streams 中选择音轨的文件流索引。',
                       {'available': [track['index'] for track in tracks]})
    if audio_only and not tracks:
        raise NTFError('review_audio_stream', '原片没有音轨，请选择含有声音的文件。')
    return tracks[0] if tracks else None


def audio_window(start_pts_seconds, duration):
    # 用首帧时钟移位。对晚起的声音补前导静音，保留音频时间戳中的间断。
    return (f'asetpts=PTS-round(({start_pts_seconds:.9f})/TB),atrim=start=0:end={duration:.9f},'
            'aresample=async=1:first_pts=0:min_hard_comp=0.01')


def _video_args(window, width, duration_us, proxy):
    # 起点可以在一帧的显示期内。只改首帧的显示起点和末帧的显示时长，保留中间帧的间距。
    offset_us = round((window.origin + float(window.start)) * 1_000_000)
    limit = f'min(iw,{width})' if width else 'iw'
    filters = (f'trim=start_frame={window.first}:end_frame={window.last + 1},settb=AVTB,'
               f"setpts='if(eq(N,0),0,PTS-({offset_us}))',scale='trunc({limit}/2)*2':-2:flags=lanczos")
    # 禁用 B 帧后，包的顺序和显示顺序相同。末包按请求的终点收齐，含单帧切片。
    packet = f"setts=duration='if(eq(N,{window.last - window.first}),{duration_us}-PTS,DURATION)'"
    return ['-map', f"0:{window.info['video_stream_index']}", '-vf', filters,
            '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '25' if proxy else '18',
            '-pix_fmt', 'yuv420p', '-bf', '0', '-fps_mode', 'passthrough',
            '-enc_time_base:v', '1:1000000', '-video_track_timescale', '1000000', '-bsf:v', packet]


def _verify_frames(window, path, info):
    actual, length, origin = video_clock(path, info, strict=True)
    expected_count = window.last - window.first + 1
    if len(actual) != expected_count:
        raise NTFError('review_timing', '导出帧数与原片区间不同，请核对原片时间戳。',
                       {'expected': expected_count, 'actual': len(actual)})
    start = float(window.start)
    drift = max(abs(t + origin - max(0, window.seconds(window.first + n) - start))
                for n, t in enumerate(actual))
    if drift > .000003 or abs(float(length) - float(window.end - window.start)) > .000003:
        raise NTFError('review_timing', '导出视频的显示时间与原片不符，请核对时间基和 FFmpeg 版本。',
                       {'max_drift_seconds': drift, 'duration_seconds': float(length)})
    return {'first_frame': window.first, 'first_frame_seconds': window.seconds(window.first),
            'last_frame': window.last, 'frame_count': len(actual), 'max_drift_seconds': drift}


def publish_review(media, target, report, data):
    staged = media.parent / 'mapping.json'
    staged.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    # 同卷创建新目录项，另一进程刚写入同名目标时保留对方的文件。
    try:
        os.link(media, target)
        try:
            os.link(staged, report)
        except OSError:
            if target.samefile(media):
                target.unlink()
            raise
    except FileExistsError as exc:
        raise NTFError('output_exists', '目标媒体或时间映射已存在，请换一个输出文件名。') from exc


def export_media(source, output, *, start=None, end=None, width=None, proxy=False,
                 audio_only=False, audio_stream=None, no_audio=False):
    source = Path(source).expanduser().resolve()
    output = Path(output).expanduser().absolute()
    report = output.with_name(output.name + '.json')
    if audio_only and (no_audio or width is not None or proxy):
        raise NTFError('review_parameters', '--audio-only 只用于截取声音，请去掉 --no-audio 和 --width。')
    if width is not None and (type(width) is not int or not 16 <= width <= 8192 or width % 2):
        raise NTFError('review_parameters', '--width 需要 16 至 8192 之间的偶数。')
    if proxy and width is None:
        width = 960
    suffix = output.suffix.lower()
    if suffix not in (('.wav', '.m4a') if audio_only else ('.mp4',)):
        raise NTFError('review_parameters', '视频请输出 .mp4，--audio-only 请输出 .wav 或 .m4a。')
    if source in (output.resolve(), report.resolve()):
        raise NTFError('output_input_collision', '输出会覆盖原片，请换一个文件名。')
    if any(os.path.lexists(path) for path in (output, report)):
        raise NTFError('output_exists', '目标媒体或时间映射已存在，请换一个输出文件名。')
    if not proxy and (any(v is None or isinstance(v, bool) or not math.isfinite(v) for v in (start, end))
                      or not 0 <= start < end):
        raise NTFError('review_parameters', '请用秒指定区间，要求 0 ≤ --start < --end。')

    info = probe(source, include_streams=True)
    if info['kind'] != 'video' and not (audio_only and info['kind'] == 'audio'):
        raise NTFError('review_parameters', '请选择视频文件。只有声音的文件请用 clip --audio-only。')
    track = _audio_track(info, audio_stream, no_audio, audio_only)
    if info['kind'] == 'video':
        window = ReviewWindow(source, info, start, end, strict=True)
        origin, length = window.origin, float(window.duration)
    else:
        origin = track['start_seconds'] or 0
        length = track['duration_seconds'] or info['duration_seconds']
    if proxy:
        start, end = 0.0, length
    if end > length + .000001:
        raise NTFError('review_parameters', '截取终点超过原片时长，请缩短区间。', {'duration_seconds': length})
    end = min(length, end)
    duration = end - start
    if duration < .001:
        raise NTFError('review_parameters', '截取区间至少需要 1 毫秒。')
    args = ['ffmpeg', '-hide_banner', '-nostdin', '-v', 'error', '-xerror', '-abort_on', 'empty_output_stream',
            '-n', '-copyts', '-i', str(source), '-map_metadata', '-1', '-map_chapters', '-1']
    if not audio_only:
        # 从事件时刻加减上下文得到的浮点值可能落到帧界前几个 ulp。
        # 以输出时钟的一微秒为容差，避免首帧和下一帧都被写到零点。
        window.first = window.at(start + .000001)
        window.last = bisect_left(window.times, end - .000001) - 1
        args += _video_args(window, width, round(duration * 1_000_000), proxy)
    if track:
        filters = audio_window(origin + start, duration)
        filters += f',apad=whole_dur={duration:.9f},atrim=duration={duration:.9f}'
        args += ['-map', f"0:{track['index']}", '-af', filters]
        args += ['-c:a', 'pcm_s16le'] if suffix == '.wav' else ['-c:a', 'aac', '-b:a', '160k']
    if suffix != '.wav':
        args += ['-movflags', '+faststart', '-movie_timescale', '1000000']
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix='.ntf-review-') as tmp:
        staged = Path(tmp) / ('review' + suffix)
        run_media_command([*args, str(staged)], timeout=1800)
        actual = probe(staged)
        if actual['kind'] != ('audio' if audio_only else 'video') or actual['has_audio'] != bool(track):
            raise NTFError('review_timing', '导出文件缺少所选的画面或音轨，请检查所选区间。')
        result = {'operation': 'proxy' if proxy else 'clip', 'source': str(source), 'output': str(output),
                  'report': str(report), 'source_start_seconds': start, 'source_end_seconds': end,
                  'duration_seconds': actual['duration_seconds'], 'source_size_bytes': info['size_bytes'],
                  'output_size_bytes': actual['size_bytes'], 'audio_stream_index': track['index'] if track else None,
                  'video_stream_index': None if audio_only else info['video_stream_index']}
        if not audio_only:
            result.update(width=actual['width'], height=actual['height'],
                          frames=_verify_frames(window, staged, actual))
        if track:
            result['audio_duration_seconds'] = actual.get('audio_duration_seconds')
            result['audio_gap_policy'] = 'pad_silence'
            if not result['audio_duration_seconds'] or abs(result['audio_duration_seconds'] - duration) > .002:
                raise NTFError('review_timing', '导出声音与截取区间的时长不符，请核对所选音轨。')
        publish_review(staged, output, report, result)
    return result
