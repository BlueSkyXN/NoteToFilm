"""可选的审片取帧策略和局部对照图，普通联系表继续按固定间隔取帧。"""
from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from fractions import Fraction
import math
from pathlib import Path

from .changes import ranked_changes, scan_changes
from .compare import _crop_frame, _fit
from .errors import NTFError
from .io import read_json
from .review_frames import video_frames


def _number(value):
    return type(value) is int or isinstance(value, float) and math.isfinite(value)


def _event_time(value, n, window, scenes):
    if not isinstance(value, dict):
        if not _number(value) or not 0 <= Fraction(str(value)) < window.duration:
            raise NTFError('sheet_events', f'第 {n} 个事件的 time 需要片内秒数，或镜号 scene 和镜内秒数 offset。')
        return value
    scene, offset = value.get('scene'), value.get('offset')
    if (set(value) != {'scene', 'offset'} or not isinstance(scene, str) or not scene
            or not _number(offset) or offset < 0):
        raise NTFError('sheet_events', f'第 {n} 个事件的 time 对象只需镜号 scene 和非负的镜内秒数 offset。')
    if not scenes:
        raise NTFError('sheet_events', f'第 {n} 个事件按镜号定位，请用 --timeline 提供本版成片的时间表。')
    if scene not in scenes:
        raise NTFError('sheet_events', f'第 {n} 个事件找不到镜头 {scene}，请核对镜号和本版时间表。')
    start, end = scenes[scene]
    # 先按输入的十进制秒数相加，避免 0.7 + 0.11 落到 --start 0.81 之前。
    moment = Fraction(str(start)) + Fraction(str(offset))
    if moment >= Fraction(str(end)) or math.isclose(float(moment), end, rel_tol=1e-12):
        raise NTFError('sheet_events', f'第 {n} 个事件超出镜头 {scene}，请按本版镜内动作调整 offset，不含镜头终点。')
    # 多次累加镜长时，恰好在帧边界的事件可能差几个浮点末位。对齐显示时间，不按平均帧率推算。
    at = float(moment)
    i = bisect_left(window.times, at)
    for stamp in window.times[max(0, i - 1):i + 1]:
        if math.isclose(at, stamp, rel_tol=1e-12):
            at = stamp
            break
    if Fraction(str(at)) >= window.duration:
        raise NTFError('sheet_events', f'第 {n} 个事件超出画面时长，请核对镜头 {scene} 和本版时间表。')
    return at


def _read_events(path, window, scenes):
    data = read_json(Path(path).expanduser())
    events = data.get('events') if isinstance(data, dict) else None
    if not isinstance(events, list) or not 1 <= len(events) <= 600:
        raise NTFError('sheet_events', '事件文件需要 events 数组，含 1–600 个事件。')
    result = []
    for n, event in enumerate(events, 1):
        value = event.get('time') if isinstance(event, dict) else None
        t = _event_time(value, n, window, scenes)
        for key in ('subject', 'type', 'expected'):
            if key in event and not isinstance(event[key], str):
                raise NTFError('sheet_events', f'第 {n} 个事件的 {key} 须为文字。')
        crop = event.get('crop')
        if crop is not None:
            if not (isinstance(crop, list) and len(crop) == 4 and all(map(_number, crop))
                    and 0 <= crop[0] < 1 and 0 <= crop[1] < 1 and 0 < crop[2] <= 1 - crop[0] + 1e-9
                    and 0 < crop[3] <= 1 - crop[1] + 1e-9):
                raise NTFError('sheet_events', f'第 {n} 个事件的 crop 须为画面内的 [x, y, 宽, 高]，按 0–1 比例。')
        moment = Fraction(str(t))
        if not window.start <= moment < window.end:
            continue
        indices = [window.at(max(window.start, moment - Fraction(1, 4))), window.at(moment),
                   min(window.last, window.at(moment + Fraction(1, 4)))]
        item = {k: event[k] for k in ('subject', 'type', 'expected', 'crop') if k in event}
        if isinstance(value, dict):
            item['anchor'] = value
        result.append({**item, 'time': t, 'id': f'E{n}', 'frame_indices': indices,
                       'frame_times': [window.seconds(i) for i in indices]})
    if not result:
        raise NTFError('sheet_events', '查看窗口内没有事件，请检查 time、--start 和 --end。')
    return result


def _coverage(window, scenes, selected, budget):
    # 留出大部分位置给变化。优先保留分镜起点，空白较长时补均匀取样。
    # 时间表以秒数存储，容许换算到分数时间时的一微秒舍入差。
    starts = {bisect_left(window.times, t - 1e-6)
              for t, _ in scenes.values() if float(window.start) <= t < float(window.end)}
    starts = sorted(i for i in starts if window.first <= i <= window.last and i not in selected)
    room = (budget - len(selected)) // 3
    count = min(room, len(starts))
    for n in range(count):
        i = starts[n * len(starts) // count]
        selected[i].add('scene')
    count = min((budget - len(selected)) // 3, math.ceil((window.end - window.start) / 5) - 1)
    for n in range(1, count + 1):
        i = window.at(window.start + (window.end - window.start) * n / (count + 1))
        selected[i].add('coverage')


def _shared_crop(a, b):
    """两个框大部分重合时取并集，三帧用相同裁区。"""
    x, y, w, h = a
    u, v, s, t = b
    left, top = min(x, u), min(y, v)
    width, height = max(x + w, u + s) - left, max(y + h, v + t) - top
    if min(w * h, s * t) >= .65 * width * height:
        return [left, top, width, height]
    return None


def _local_details(items, limit):
    # 优先给每个时点留一个位置，再补同一时点的其它区域。闪现又消失时保留中间帧。
    rows = []
    for column in range(3):
        for pair in items:
            regions = [r for r in pair['regions'] if r[2] * r[3] < .65]
            if column >= len(regions):
                continue
            crop = regions[column]
            a, b = pair['before_frame'], pair['after_frame']
            if rows:
                ids, indices, previous = rows[-1]
                if len(indices) == 2 and a == indices[-1] and (combined := _shared_crop(previous, crop)):
                    rows[-1] = (ids + [pair['id']], indices + [b], combined)
                    continue
            if len(rows) < limit:
                rows.append(([pair['id']], [a, b], crop))
    return sorted(rows, key=lambda row: row[1][0])


def plan_review(window, *, fps, scenes, adaptive, changes, events, budget):
    selected = defaultdict(set)
    details = []
    requested = _read_events(events, window, scenes) if events is not None else []
    for event in requested:
        indices = event['frame_indices']
        for index in indices:
            selected[index].add(event['id'])
        if event.get('crop'):
            details.append(([event['id']], indices, event['crop']))
    if adaptive or changes:
        selected[window.first].add('start')
        selected[window.last].add('end')
    if len(selected) > budget:
        raise NTFError('sheet_budget', f'事件和窗口边界需要 {len(selected)} 帧，请增大 --budget 或缩小查看窗口。',
                       {'required': len(selected), 'budget': budget})
    meta = {'budget': budget, 'events': requested, 'mode': 'events'}
    if adaptive or changes:
        meta['mode'] = 'changes' if changes else 'adaptive'
        _coverage(window, scenes, selected, budget)
        summary, pairs = scan_changes(window, fps, scenes)
        # 画面一直动时，优先跨时段查看；局部对照需要同时保留前后两帧。
        count = min(max(2, math.ceil((window.end - window.start) * 3)), budget)
        items = []
        slots = max(1, (budget - len(selected)) // (2 if changes else 1))
        for pair in ranked_changes(pairs, min(count, slots), local=changes):
            a, b = pair['before_frame'], pair['after_frame']
            needed = {a, b} if changes else {b}
            if len(selected) + len(needed.difference(selected)) > budget:
                continue
            items.append(pair)
            for i in needed:
                selected[i].add('change')
            if len(items) >= count:
                break
        items.sort(key=lambda p: p['after_frame'])
        for n, pair in enumerate(items, 1):
            pair['id'] = f'C{n}'
            selected[pair['after_frame']].add(pair['id'])
            if changes:
                selected[pair['before_frame']].add(pair['id'])
        if changes:
            local = _local_details(items, budget // 2)
            details.extend(local)
            summary['omitted_regions'] = sum(len(p['regions']) for p in items) - sum(len(row[0]) for row in local)
        meta['changes'] = {**summary, 'items': items, 'omitted_pairs': len(pairs) - len(items)}
    meta['selected_frames'] = len(selected)
    frames = [{'frame_index': i, 'time_seconds': window.seconds(i), 'reasons': sorted(selected[i])} for i in sorted(selected)]
    return frames, details, meta


def _locator(image, region, size):
    from PIL import ImageDraw
    overview = _fit(image, size)
    scale = min(size[0] / image.width, size[1] / image.height)
    w, h = max(1, round(image.width * scale)), max(1, round(image.height * scale))
    x, y, rw, rh = region
    left = (size[0] - w) // 2 + round(x * w)
    top = (size[1] - h) // 2 + round(y * h)
    right, bottom = left + max(2, round(rw * w)) - 1, top + max(2, round(rh * h)) - 1
    draw = ImageDraw.Draw(overview)
    draw.rectangle((left - 1, top - 1, right + 1, bottom + 1), outline=(34, 28, 16), width=3)
    draw.rectangle((left, top, right, bottom), outline=(255, 190, 40), width=2)
    return overview


def prepare_images(window, frames, details, work, output, cell_width, quality, font):
    """缩略图与局部图从同一张原帧分别取，避免把缩略图再放大。"""
    from PIL import Image
    requests = defaultdict(list)
    for n, (_, indices, region) in enumerate(details):
        for col, index in enumerate(indices, 1):
            requests[index].append((n, col, region))
    width = min(640, max(320, cell_width))
    size = (width, round(width * .6))
    by_index = {f['frame_index']: f for f in frames}
    for index, image in video_frames(window.source, window.info, by_index):
        frame = by_index[index]
        frame['path'] = work / f'view_{index}.png'
        thumb = image.resize((cell_width, max(1, round(cell_width * image.height / image.width))),
                             Image.Resampling.LANCZOS)
        thumb.save(frame['path'])
        for n, col, region in requests[index]:
            try:
                crop = _crop_frame(image, region)
            except NTFError as exc:
                raise NTFError('sheet_events', f'{details[n][0][0]} 的裁区不足一个像素，请增大 crop。') from exc
            _fit(crop, size).save(work / f'{n}_{col}.png')
            # 全景对准要看的状态。两帧时为 After，三帧时为 At 或 During。
            if col == 2:
                _locator(image, region, size).save(work / f'{n}_0.png')
    return _detail_boards(window, details, work, output, size, quality, font)


def _detail_boards(window, details, work, output, size, quality, font):
    from PIL import Image, ImageDraw
    boards = []
    width, height = size
    gap, label = 6, 26
    for prefix, columns, name in (('E', 4, 'events'), ('C', 4, 'changes'), ('C', 3, 'changes')):
        rows = [(n, row) for n, row in enumerate(details) if row[0][0].startswith(prefix) and len(row[1]) + 1 == columns]
        for first in range(0, len(rows), 4):
            batch = rows[first:first + 4]
            board = Image.new('RGB', (columns * (width + gap) + gap, (height + label + gap) * len(batch) + gap),
                              (24, 24, 24))
            draw = ImageDraw.Draw(board)
            records = []
            for i, (n, (ids, indices, crop)) in enumerate(batch):
                y = i * (height + label + gap) + gap
                times = [window.seconds(j) for j in indices]
                headers = ['Before', 'At' if prefix == 'E' else 'During', 'After'] if columns == 4 else ['Before', 'After']
                titles = [f"{'/'.join(ids)}   Overview   {times[1]:.3f}s"]
                titles.extend(f'{title}   {t:.3f}s' for title, t in zip(headers, times))
                for col, title in enumerate(titles):
                    x = gap + col * (width + gap)
                    with Image.open(work / f'{n}_{col}.png') as part:
                        board.paste(part, (x, y + label))
                    color = (255, 207, 98) if col == 0 else (240, 240, 240)
                    draw.text((x + 3, y + 2), title, font=font, fill=color)
                records.append({'ids': ids, 'frame_times': times, 'crop': crop})
            number = sum(page['kind'] == name for page in boards) + 1
            target = output / f'{name}_{number:03d}.jpg'
            board.save(target, quality=quality)
            boards.append({'kind': name, 'path': str(target), 'rows': records})
    return boards
