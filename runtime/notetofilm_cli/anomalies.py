"""定位值得复看的瞬态画面和声音中断。所有时点都相对原片第一帧。"""
from __future__ import annotations

from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass
from heapq import merge
import re

from .changes import TILE, _regions, difference
from .errors import NTFError
from .io import read_json
from .media import run_media_command
from .preview import _timeline
from .review_frames import video_frames
from .review_media import audio_window


MAX_SIDE = 320
MAX_ITEMS = 100
CONTEXT = .5
BRIEF = .25
LUMA_JUMP = 50
MIN_CHANGE = .0005
GAP_MIN, GAP_MAX, GAP_DB = .03, .4, -55


@dataclass
class _Run:
    """相邻的近似相同画面，只保留一帧。stop 是下一段的起始帧。"""
    first: int
    stop: int
    image: object
    gray: object
    incoming: float
    luma: float
    extreme: str | None


def _delta(a, b):
    from PIL import ImageChops
    if a.size != b.size:
        raise NTFError('review_decode', '窗口内画幅发生变化，请按画幅分段查看。')
    r, g, b = ImageChops.difference(a, b).split()
    histogram = ImageChops.lighter(ImageChops.lighter(r, g), b).histogram()
    pixels = a.width * a.height
    return sum(histogram[8:]) / pixels, sum(histogram[32:]) / pixels


def _runs(window, indices):
    current = None
    for index, image in video_frames(window.source, window.info, indices, max_side=MAX_SIDE):
        incoming = 0.0
        if current is not None:
            # 和段首比较，缓慢移动不会因相邻两帧差异太小而一直算作同一帧。
            changed, incoming = _delta(current.image, image)
            if changed < .0001:
                current.stop = index + 1
                continue
            yield current
        gray = image.convert('L')
        hist = gray.histogram()
        pixels = image.width * image.height
        extreme = None
        if sum(hist[:17]) >= pixels * .98:
            extreme = 'black_flash'
        elif sum(hist[239:]) >= pixels * .98:
            extreme = 'white_flash'
        mean = sum(i * count for i, count in enumerate(hist)) / pixels
        current = _Run(index, index + 1, image, gray, incoming, mean, extreme)
    if current is not None:
        yield current


def _local_flash(a, b, c):
    """背景在动时，找中间帧相对两侧都明显突变、而两侧相似的局部。"""
    from PIL import ImageChops
    edges = ImageChops.darker(ImageChops.difference(a, b), ImageChops.difference(b, c))
    excess = ImageChops.subtract(edges, ImageChops.difference(a, c))
    grid = excess.point([0] * 64 + [255] * 192).reduce(TILE)
    if grid.getextrema()[1] < 128:
        return []
    active = set()
    for i, density in enumerate(grid.tobytes()):
        x, y = i % grid.width, i // grid.width
        area = min(TILE, b.width - x * TILE) * min(TILE, b.height - y * TILE)
        if density * area >= 128 * TILE * TILE:
            active.add((x, y))
    return _regions(active, b.width, b.height)


def _transient(left, middle, right):
    if min(middle.incoming, right.incoming) < MIN_CHANGE:
        return None, None
    if middle.extreme and middle.extreme not in (left.extreme, right.extreme):
        return middle.extreme, []
    # A → B → A。只有前后状态的差异远小于进入和离开 B 的差异，才提示回退。
    _, residual = _delta(left.image, right.image)
    if residual <= min(middle.incoming, right.incoming) * .15:
        return ('single_frame' if middle.stop - middle.first == 1 else 'brief_return'), None
    if middle.stop - middle.first == 1:
        regions = _local_flash(left.gray, middle.gray, right.gray)
        if regions:
            return 'single_frame', regions
    return None, None


def _visual_events(window, indices, summary):
    runs = _runs(window, indices)
    left, middle = None, next(runs)
    summary['analysis_size'] = list(middle.image.size)
    returning = False
    while middle is not None:
        right = next(runs, None)
        start = window.seconds(middle.first)
        end = window.seconds(middle.stop) if middle.stop < len(window.times) else float(window.duration)
        count = middle.stop - middle.first
        span = end - start
        kind, regions = None, None
        if left and right and span <= BRIEF + 1e-8:
            kind, regions = _transient(left, middle, right)
        if kind:
            if regions is None:
                diff = difference(left.image, middle.image)
                regions = diff['regions'] if diff else []
            yield {'kind': kind, 'start_seconds': start, 'end_seconds': end, 'first_frame': middle.first,
                   'frame_count': count, 'changed_share': round(middle.incoming, 6),
                   'regions': regions}
        elif left:
            if not returning and abs(middle.luma - left.luma) >= LUMA_JUMP:
                yield {'kind': 'brightness_jump', 'start_seconds': start,
                       'end_seconds': window.seconds(middle.first + 1) if count > 1 else end,
                       'first_frame': middle.first, 'luma_delta': round(middle.luma - left.luma, 2)}
            # 排除整片静止、片头片尾和连续静态页。长停留另有 --scan 的冻结检测。
            if (not returning and right and count >= 3 and .09 <= span < 1
                    and left.stop - left.first == right.stop - right.first == 1
                    and min(middle.incoming, right.incoming) >= MIN_CHANGE):
                yield {'kind': 'repeated_frames', 'start_seconds': start, 'end_seconds': end,
                       'first_frame': middle.first, 'frame_count': count}
        returning = bool(kind)
        left, middle = middle, right


def _audio_events(window, track, start, end):
    index = track['index']
    # ametadata 只在重新出现声音时给出 silence_end，排除自然收尾。多读两侧以判别窗口边缘。
    filters = (audio_window(window.origin + start, end - start)
               + f',silencedetect=n={GAP_DB}dB:d={GAP_MIN},ametadata=mode=print:file=-')
    raw = run_media_command(['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-copyts', '-i', str(window.source),
                             '-map', f'0:{index}', '-vn', '-af', filters, '-f', 'null', '-'], timeout=900)
    silence = None
    for name, value in re.findall(r'^lavfi\.silence_(start|end)=([-.+0-9eE]+)', raw.stdout, re.MULTILINE):
        if name == 'start':
            silence = float(value)
        elif silence is not None:
            finish = float(value)
            if silence > .001 and GAP_MIN - .0001 <= finish - silence <= GAP_MAX + .0001:
                yield {'kind': 'audio_gap', 'stream_index': index, 'start_seconds': round(start + silence, 6),
                       'end_seconds': round(start + finish, 6)}
            silence = None


def anomaly_report(window, tracks, *, timeline=None):
    duration = float(window.duration)
    scenes = _timeline(read_json(timeline), duration, window.info.get('fps') or 30) if timeline else {}
    start, end = float(window.start), float(window.end)
    lo, hi = max(0, start - CONTEXT), min(duration, end + CONTEXT)
    indices = range(window.at(lo), min(len(window.times), bisect_left(window.times, hi) + 1))
    result = {'start_seconds': start, 'end_seconds': end, 'duration_seconds': duration, 'analyzed_frames': len(indices),
              'first_frame': indices.start, 'last_frame': indices.stop - 1,
              'audio_stream_indices': [track['index'] for track in tracks],
              'thresholds': {'brief_seconds': BRIEF, 'luma_jump': LUMA_JUMP, 'min_changed_share': MIN_CHANGE,
                             'gap_min_seconds': GAP_MIN, 'gap_max_seconds': GAP_MAX, 'gap_db': GAP_DB}}
    events = [_visual_events(window, indices, result)]
    events.extend(_audio_events(window, track, lo, hi) for track in tracks)
    counts, items = Counter(), []
    for event in merge(*events, key=lambda item: item['start_seconds']):
        a, b = event['start_seconds'], event['end_seconds']
        if a >= end or b <= start:
            continue
        counts[event['kind']] += 1
        if len(items) < MAX_ITEMS:
            event['review_start_seconds'] = max(0.0, a - CONTEXT)
            event['review_end_seconds'] = min(duration, b + CONTEXT)
            event['scene_ids'] = [sid for sid, (left, right) in scenes.items() if a < right and b > left]
            items.append(event)
    result.update(items=items, counts=dict(counts), detected=sum(counts.values()),
                  omitted=sum(counts.values()) - len(items))
    return result
