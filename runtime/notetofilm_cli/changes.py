"""为审片定位变化。按显示时间扫描，报告采样帧间的差异，不评判内容。"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from fractions import Fraction
import math

from .errors import NTFError
from .review_frames import video_clock, video_frames

DEFAULT_FPS = 6
MAX_SAMPLES = 18_000
MAX_SIDE = 768
TILE = 16
PIXEL_DELTA = 24
STRONG = [255 if i > PIXEL_DELTA else 0 for i in range(256)]
SQUARE = [i * i for i in range(256)]


class ReviewWindow:
    """时间相对首个显示帧。窗口左闭右开，开头可落在已有帧的显示期内。"""

    def __init__(self, source, info, start=None, end=None, *, strict=False, require_duration=False):
        if info['kind'] != 'video':
            raise NTFError('review_parameters', '变化分析和事件取帧需要视频文件。')
        if any(not math.isfinite(v) or isinstance(v, bool) for v in (start, end) if v is not None):
            raise NTFError('review_parameters', '查看窗口须使用有限的秒数。')
        self.source, self.info = source, info
        self.times, self.duration, self.origin = video_clock(
            source, info, until=end, strict=strict, require_duration=require_duration)
        self.start = Fraction(str(self.align_time(start))) if start is not None else Fraction(0)
        self.end = min(self.duration, Fraction(str(self.align_time(end)))) if end is not None else self.duration
        if not 0 <= self.start < self.end:
            raise NTFError('review_parameters', '检查 --start 和 --end，窗口须与片长相交且起点早于终点。')
        self.first = self.at(self.start)
        self.last = bisect_left(self.times, float(self.end)) - 1

    def align_time(self, moment):
        """累加镜长可能与帧时间相差几个浮点末位。窗口、事件和前后取样按同一帧界对齐。"""
        at = float(moment)
        i = bisect_left(self.times, at)
        for stamp in self.times[max(0, i - 1):i + 1]:
            if math.isclose(at, stamp, rel_tol=1e-12):
                return stamp
        return at

    def at(self, moment):
        return bisect_right(self.times, self.align_time(moment)) - 1

    def seconds(self, index):
        return self.times[index]

    def samples(self, fps):
        if isinstance(fps, bool) or not math.isfinite(fps) or not 0 < fps <= 30:
            raise NTFError('review_parameters', '变化分析的 --fps 须大于 0 且不超过 30。')
        step = 1 / Fraction(str(fps))
        count = math.ceil((self.end - self.start) / step)
        if count > MAX_SAMPLES:
            raise NTFError('review_too_many_samples', f'扫描超过 {MAX_SAMPLES} 个采样时点，请降低 --fps 或用 --start 和 --end 分段查看。')
        # 小数形式的终点可能略大于整帧时刻，向上取整后仍须排除窗口外的帧。
        return sorted({min(self.last, self.at(self.start + n * step)) for n in range(count)} | {self.last})


def _regions(active, width, height):
    """分开远处的变化，避免一行字幕和一个图标拉出整屏大框。裁区向外多带一格。"""
    boxes = []
    while active:
        seed = active.pop()
        group = [seed]
        for x, y in group:
            for col in range(x - 1, x + 2):
                for row in range(y - 1, y + 2):
                    if (col, row) in active:
                        active.remove((col, row))
                        group.append((col, row))
        xs, ys = zip(*group)
        left, top = max(0, min(xs) - 1) * TILE, max(0, min(ys) - 1) * TILE
        right, bottom = min(width, (max(xs) + 2) * TILE), min(height, (max(ys) + 2) * TILE)
        boxes.append((-len(group), [left / width, top / height, (right - left) / width, (bottom - top) / height]))
    return [box for _, box in sorted(boxes)[:3]]


def _weak_edges(before, after, candidates):
    """在弱变化格中找细线和字形。用亮度的二阶矩算 SSIM，不依赖 NumPy。"""
    from PIL import ImageChops
    x, y = before.convert('L'), after.convert('L')
    difference = ImageChops.difference(x, y)
    mx, my = (im.convert('F').reduce(TILE) for im in (x, y))
    xx, yy, dd = (im.point(SQUARE, mode='F').reduce(TILE) for im in (x, y, difference))
    c1, c2 = (.01 * 255) ** 2, (.03 * 255) ** 2
    for xy in candidates:
        a, b = mx.getpixel(xy), my.getpixel(xy)
        variance = max(0, xx.getpixel(xy) + yy.getpixel(xy) - a*a - b*b)
        # Var(X-Y) = Var(X) + Var(Y) - 2 Cov(X,Y)
        contrast = 1 - (dd.getpixel(xy) - (a - b)**2) / (variance + c2)
        if contrast * (2*a*b + c1) / (a*a + b*b + c1) < .9:
            yield xy


def difference(before, after):
    """保留小面积强变化和成片的轻微色差。整屏运动时只看全景。"""
    from PIL import ImageChops
    if before.size != after.size:
        raise NTFError('review_decode', '窗口内画幅发生变化，请按画幅分段查看。')
    r, g, b = ImageChops.difference(before, after).split()
    delta = ImageChops.lighter(ImageChops.lighter(r, g), b)
    if delta.getextrema()[1] < 8:
        return None
    mask = delta.point(STRONG)
    # reduce 对边缘的不满格按实际面积取平均。满格中约 4 个强变化像素即可触发。
    density = mask.reduce(TILE)
    means = delta.reduce(TILE)
    active, weak = set(), []
    for i, (count, mean) in enumerate(zip(density.tobytes(), means.tobytes())):
        xy = (i % density.width, i // density.width)
        if count >= 4 or mean >= 12:
            active.add(xy)
        elif mean >= 1:
            weak.append(xy)
    if weak:
        active.update(_weak_edges(before, after, weak))
    if not active:
        return None
    share = len(active) / (density.width * density.height)
    return {'strong_pixel_share': round(mask.histogram()[255] / (delta.width * delta.height), 7),
            'changed_tile_share': round(share, 6),
            'regions': _regions(active, *delta.size) if share < .4 else []}


def scan_changes(window, fps, scenes):
    """只保留前一帧和最近一次明显变化后的画面，累积慢变化。"""
    indices = window.samples(fps)
    spans = [(sid, window.align_time(start), window.align_time(end)) for sid, (start, end) in scenes.items()]
    pairs = []
    previous = anchor = None
    for index, image in video_frames(window.source, window.info, indices, max_side=MAX_SIDE):
        if previous is not None:
            first, reference = previous
            diff = difference(reference, image)
            if not diff and anchor[0] != first:
                first, reference = anchor
                diff = difference(reference, image)
            if diff:
                a, b = window.seconds(first), window.seconds(index)
                pairs.append({'before_frame': first, 'after_frame': index, 'before_seconds': a, 'after_seconds': b,
                              'scene_ids': [sid for sid, start, end in spans if start <= b and end > a],
                              **diff})
                anchor = (index, image)
        else:
            anchor = (index, image)
        previous = (index, image)
    summary = {'start_seconds': float(window.start), 'end_seconds': float(window.end),
               'fps': fps, 'sampled_frames': len(indices), 'analysis_size': list(previous[1].size),
               'tile_size': TILE, 'pixel_delta': PIXEL_DELTA, 'detected_pairs': len(pairs)}
    return summary, pairs


def ranked_changes(pairs, limit, *, local=False):
    """按时间分段轮流选取。放大图优先选有局部细节的时刻，保留其他运动供全景查看。"""
    if not pairs:
        return []
    def score(pair):
        strength = pair['changed_tile_share'] + pair['strong_pixel_share']
        if not local:
            return strength
        boxes = [r for r in pair['regions'] if r[2] * r[3] < .4]
        if not boxes:
            return 0
        # 体量相近时，优先看画面主体，减少底部字幕反复占满对照图。
        body = any(y + h / 2 < .82 for _, y, _, h in boxes)
        return (1 if body else .5) * (pair['strong_pixel_share'] + .001) / (.025 + pair['changed_tile_share'])

    start = pairs[0]['before_seconds']
    span = pairs[-1]['after_seconds'] - start
    buckets = {}
    for pair in pairs:
        bucket = min(limit - 1, int(limit * (pair['after_seconds'] - start) / span))
        buckets.setdefault(bucket, []).append(pair)
    ranked = []
    for group in buckets.values():
        group.sort(key=score, reverse=True)
        ranked.extend(enumerate(group))
    return [p for _, p in sorted(ranked, key=lambda item: (item[0], -score(item[1])))]


def change_report(source, info, *, fps=None, start=None, end=None, timeline=None, window=None):
    from .io import read_json
    from .preview import _timeline
    if window is None:
        window = ReviewWindow(source, info, start, end, require_duration=bool(timeline))
    scenes = _timeline(read_json(timeline), float(window.duration), info.get('fps') or 30) if timeline else {}
    report, pairs = scan_changes(window, DEFAULT_FPS if fps is None else fps, scenes)
    report['items'] = sorted(ranked_changes(pairs, 100)[:100], key=lambda p: p['after_frame'])
    report['omitted_pairs'] = len(pairs) - len(report['items'])
    return report
