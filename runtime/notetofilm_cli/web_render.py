"""Render a page that exposes window.render(t) frame by frame into a silent project video.

The page draws the complete picture for any time t (seconds); frames are captured in a headless
browser and encoded with FFmpeg. The approach follows the render(t) contract of garden-skills
motion-showreel (MIT); see THIRD_PARTY_NOTICES.md.
"""
from __future__ import annotations

import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
import threading
import uuid
from contextlib import contextmanager, suppress
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlencode

from .errors import NTFError
from .io import atomic_json, file_digest
from .media import probe
from .project import check_id
from .review_server import ReviewHandler

BROWSER_ARGS = ['--force-color-profile=srgb', '--font-render-hinting=none', '--hide-scrollbars',
                '--enable-gpu', '--ignore-gpu-blocklist', '--enable-unsafe-swiftshader',
                '--autoplay-policy=no-user-gesture-required'] + (['--use-angle=metal'] if sys.platform == 'darwin' else [])
READY = "() => typeof window.render === 'function' && (!('READY' in window) || window.READY === true)"
# render(t, frame)：frame.time 是这一帧的名义时刻，开 --subframes 时各子帧的 t 围绕它取样；页面按它选镜头，硬切处不混帧。
RENDER = "async ([t, frame]) => { await window.render(t, frame); }"
RENDER_AND_COLLECT = "async ([t, frame]) => { window.__ntfText.reset(); await window.render(t, frame); return window.__ntfText.collect(); }"
TEXT_HOOK = Path(__file__).with_name('data') / 'text_hook.js'
# Frames re-rendered by --range join the rest of the film, so a patch repeats these settings of the full render.
PATCH_SETTINGS = ('dpr', 'subframes', 'shutter')


class PageHandler(ReviewHandler):
    extensions_map = {**ReviewHandler.extensions_map, '.js': 'text/javascript', '.mjs': 'text/javascript',
                      '.json': 'application/json', '.svg': 'image/svg+xml', '.wasm': 'application/wasm',
                      '.woff2': 'font/woff2', '.woff': 'font/woff', '.ttf': 'font/ttf', '.otf': 'font/otf'}


def _difference(a, b):
    """Share of pixels whose largest channel change exceeds 24 levels (GPU antialiasing stays below)."""
    if a == b:
        return 0.0
    try:
        from PIL import Image, ImageChops
    except ImportError:
        return 1.0
    import io
    with Image.open(io.BytesIO(a)) as first, Image.open(io.BytesIO(b)) as second:
        if first.size != second.size:
            return 1.0
        red, green, blue = ImageChops.difference(first.convert('RGB'), second.convert('RGB')).split()
        histogram = ImageChops.lighter(ImageChops.lighter(red, green), blue).histogram()
        return sum(histogram[25:]) / (first.size[0] * first.size[1])


def subtitle_band(output, width, height):
    """Where a one-line burned-in subtitle sits, padded a little upward; None unless subtitles are burned in.
    Pillow captions sit 5% of the width above the bottom, libass ones MarginV=16 ASS units; auto may use either."""
    from .compose import _settings as checked
    settings = checked({'output': dict(output or {})})
    if settings['subtitles_mode'] != 'burn':
        return None
    font = max(1, round(settings['subtitle_font_size'] * height / 288))
    margin = max(4, round(width * .05))
    bands = []
    if settings['subtitle_renderer'] in ('pillow', 'auto'):
        bands.append((height - margin - max(1, round(font * 1.35)), height - margin))
    if settings['subtitle_renderer'] in ('libass', 'auto'):
        bottom = height - round(16 * height / 288)
        bands.append((bottom - round(font * 1.2), bottom))
    top = min(b[0] for b in bands) - max(2, round(font * .25))
    return {'x0': margin, 'y0': max(0, top), 'x1': width - margin, 'y1': max(b[1] for b in bands)}


def analyze_text(boxes, width, height, *, min_size_ratio=.025, bleed_size_ratio=.08, subtitles=None):
    """Classify text boxes: CUT (crossing the frame edge), BLEED (large display type crossing on purpose),
    OVERLAP (two different strings covering each other), TINY (too small to read) and SUBTITLE (inside the
    band where burned-in subtitles appear, when `subtitles` gives that band)."""
    # text that lies wholly outside the frame (a label the camera has already left) is not on screen at all
    visible = [b for b in boxes if b.get('alpha', 1) >= .3 and b['x1'] > b['x0'] and b['y1'] > b['y0']
               and b['x1'] > 0 and b['y1'] > 0 and b['x0'] < width and b['y0'] < height]
    issues = []
    for b in visible:
        outside = b['x0'] < -1 or b['y0'] < -1 or b['x1'] > width + 1 or b['y1'] > height + 1
        if outside and not b.get('clip'):
            kind = 'BLEED' if b.get('size', 0) >= height * bleed_size_ratio else 'CUT'
            issues.append({'type': kind, 'text': b['text'], 'box': [round(b[k]) for k in ('x0', 'y0', 'x1', 'y1')]})
        if b.get('size', 0) < height * min_size_ratio:
            issues.append({'type': 'TINY', 'text': b['text'], 'size_px': round(b.get('size', 0), 1),
                           'box': [round(b[k]) for k in ('x0', 'y0', 'x1', 'y1')]})
        if subtitles and b['x0'] < subtitles['x1'] and b['x1'] > subtitles['x0'] \
                and b['y0'] < subtitles['y1'] and b['y1'] > subtitles['y0']:
            issues.append({'type': 'SUBTITLE', 'text': b['text'], 'box': [round(b[k]) for k in ('x0', 'y0', 'x1', 'y1')]})
    for i, a in enumerate(visible):
        for b in visible[i + 1:]:
            if a['text'] == b['text']:
                continue
            w = min(a['x1'], b['x1']) - max(a['x0'], b['x0'])
            h = min(a['y1'], b['y1']) - max(a['y0'], b['y0'])
            if w <= 0 or h <= 0:
                continue
            smaller = min((a['x1'] - a['x0']) * (a['y1'] - a['y0']), (b['x1'] - b['x0']) * (b['y1'] - b['y0']))
            if w * h > .15 * smaller:
                issues.append({'type': 'OVERLAP', 'text': [a['text'], b['text']],
                               'box': [round(max(a['x0'], b['x0'])), round(max(a['y0'], b['y0'])),
                                       round(min(a['x1'], b['x1'])), round(min(a['y1'], b['y1']))]})
    return issues


def _mark_issues(png, issues, scale, target):
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return None
    import io
    colors = {'CUT': (230, 40, 40), 'OVERLAP': (240, 140, 0), 'TINY': (40, 120, 230), 'BLEED': (150, 150, 150),
              'SUBTITLE': (200, 40, 200)}
    with Image.open(io.BytesIO(png)) as image:
        marked = image.convert('RGB')
        draw = ImageDraw.Draw(marked)
        for issue in issues:
            x0, y0, x1, y1 = (v * scale for v in issue['box'])
            draw.rectangle((x0, y0, x1, y1), outline=colors[issue['type']], width=max(2, round(2 * scale)))
            draw.text((x0 + 3, max(0, y0 - 12 * scale)), issue['type'], fill=colors[issue['type']])
        marked.save(target)
    return target


def _pillow(feature):
    """Name the extra to install when a feature needs Pillow and it is absent."""
    try:
        from PIL import Image  # noqa: F401
    except ImportError as exc:
        raise NTFError('render_dependency_missing', f'{feature} 需要 render 依赖中的 Pillow。') from exc


def _average(images):
    """Equal-weight mean of PNG frames (motion blur from sub-frame samples)."""
    if len(images) == 1:
        return images[0]
    _pillow('--subframes')
    from PIL import Image
    import io
    mean = None
    for count, raw in enumerate(images, 1):
        with Image.open(io.BytesIO(raw)) as image:
            frame = image.convert('RGB')
            mean = frame if mean is None else Image.blend(mean, frame, 1 / count)
    out = io.BytesIO()
    mean.save(out, 'PNG', compress_level=1)
    return out.getvalue()


def _parse_range(value):
    """'START-END' in seconds → (start, end)."""
    if value is None:
        return None
    try:
        start, end = (float(v) for v in str(value).split('-', 1))
    except ValueError:
        raise NTFError('web_render_parameters', f'--range 写成 开始-结束 的秒数，例如 12.5-18：{value}') from None
    if not (math.isfinite(start) and math.isfinite(end)) or start < 0 or end <= start:
        raise NTFError('web_render_parameters', f'--range 的结束须晚于开始：{value}')
    return start, end


def _parse_ranges(value):
    """One 'START-END' or a list of them → sorted ranges with overlapping or touching ones merged, or None."""
    if value is None:
        return None
    items = [value] if isinstance(value, str) else list(value)
    if not items:
        return None
    merged = []
    for start, end in sorted(_parse_range(item) for item in items):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _range_fields(ranges):
    """Report one range as 'range' (as before) and several as 'ranges'."""
    if len(ranges) == 1:
        return {'range': list(ranges[0])}
    return {'ranges': [list(r) for r in ranges]}


def _frame_spans(ranges, fps, frames):
    """重绘显示区间与请求相交的帧。时间上分开的两段也可能落在同一帧。"""
    spans = []
    for start, end in ranges:
        first = math.floor(start * fps + 1e-8)
        last = math.ceil(min(end, frames / fps) * fps - 1e-8)
        if first >= last:
            raise NTFError('web_render_parameters', '区间没有可重绘的帧，请核对起止秒数和帧率。')
        if spans and first <= spans[-1][1]:
            spans[-1] = (spans[-1][0], max(last, spans[-1][1]))
        else:
            spans.append((first, last))
    return spans


def _matches_video(meta, settings, window):
    fps = settings['fps']
    return ((meta.get('width'), meta.get('height')) == (settings['width'], settings['height'])
            and math.isclose(meta.get('fps') or 0, fps, rel_tol=1e-6)
            and abs(meta['duration_seconds'] - window) < .5 / fps)


def _check_export(path, settings, window):
    meta = probe(path)
    if meta.get('has_audio') or not _matches_video(meta, settings, window):
        raise NTFError('web_render_mismatch', '请核对导出视频的画幅、帧率、时长和音轨。',
                       {'expected': window, 'actual': meta['duration_seconds'],
                        'expected_fps': settings['fps'], 'actual_fps': meta.get('fps')})


@contextmanager
def _media_pipe(args, *, encode):
    """标准错误单独落临时文件，避免 FFmpeg 等待日志管道腾出空间。"""
    with tempfile.TemporaryFile() as log:
        stream = {'stdin': subprocess.PIPE} if encode else {'stdout': subprocess.PIPE}
        process = subprocess.Popen(args, stderr=log, **stream)
        pipe = process.stdin if encode else process.stdout
        try:
            yield pipe
            if encode:
                pipe.close()
            if process.wait(timeout=600):
                log.seek(max(0, log.tell() - 6000))
                raise NTFError('media_command_failed', '动画帧编码失败。' if encode else '底片解码失败，请整支重新渲染。',
                               {'stderr': log.read().decode(errors='replace')[-3000:]})
        except subprocess.TimeoutExpired as exc:
            raise NTFError('media_command_timeout', 'FFmpeg 处理动画帧超时，请检查底片和渲染参数。') from exc
        except BrokenPipeError as exc:
            raise NTFError('media_command_failed', 'FFmpeg 提前退出，请检查动画帧和编码参数。') from exc
        finally:
            # 异常时先终止进程，避免关闭写端时刷缓冲阻塞，或覆盖页面抛出的原始错误。
            if process.poll() is None:
                process.kill()
                process.wait()
            with suppress(OSError):
                pipe.close()


def _merge_spans(hits, step):
    """(type, text) → sample times; consecutive samples (gap ≤ 1.5 steps) become one span."""
    spans = []
    for (kind, text), samples in hits.items():
        current = None
        for t, box, marked in samples:
            if current and t - current['end_seconds'] <= step * 1.5 + 1e-9:
                current['end_seconds'] = t
                current['samples'] += 1
                continue
            current = {'type': kind, 'text': text, 'start_seconds': t, 'end_seconds': t, 'samples': 1, 'box': box}
            if marked:
                current['marked_path'] = marked
            spans.append(current)
    spans.sort(key=lambda item: (item['start_seconds'], item['type'], item['text']))
    return spans


def _read_exact(stream, size):
    chunks, remaining = [], size
    while remaining:
        chunk = stream.read(remaining)
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    return b''.join(chunks)


def _rgb(png, size):
    _pillow('--range')
    from PIL import Image
    import io
    with Image.open(io.BytesIO(png)) as image:
        frame = image.convert('RGB')
        if frame.size != size:
            frame = frame.resize(size, Image.LANCZOS)
        return frame.tobytes()


def _page(project, page):
    path = Path(page).expanduser()
    path = (path if path.is_absolute() else project.root / path).resolve()
    if not path.is_relative_to(project.root.resolve()):
        raise NTFError('web_page_invalid', '动画页面须放在项目目录内，与项目一起保存。')
    if path.is_dir():
        path = path / 'index.html'
    if not path.is_file() or path.suffix.lower() not in ('.html', '.htm'):
        raise NTFError('web_page_invalid', '找不到动画页面；传入项目内的 .html 文件或含 index.html 的目录。', {'page': str(path)})
    return path


def _fingerprint(page, settings, duration):
    folder = page.parent
    files = sorted(p for p in folder.rglob('*') if p.is_file() and not any(part.startswith('.') for part in p.relative_to(folder).parts))
    sources = [[p.relative_to(folder).as_posix(), file_digest(p)] for p in files]
    payload = {'page': page.name, 'sources': sources, 'settings': settings, 'duration': duration,
               'renderer': file_digest(Path(__file__))}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _settings(project, width, height, fps):
    from .compose import _settings as checked
    output = dict(project.document.get('output', {}))
    for key, value in (('width', width), ('height', height), ('fps', fps)):
        if value is not None:
            output[key] = value
    result = checked({'output': output})
    return {key: result[key] for key in ('width', 'height', 'fps', 'fps_expression')}


def playwright_entry():
    """安装检查和网页渲染使用同一入口。导入接口时不启动浏览器。"""
    try:
        from playwright.sync_api import sync_playwright
    except (ImportError, OSError):
        return None
    return sync_playwright


class _Session:
    """Local HTTP server over the project plus one headless browser page."""

    def __init__(self, project, page, settings, duration, dpr=1, text_check=False):
        sync_playwright = playwright_entry()
        if sync_playwright is None:
            if getattr(sys, 'frozen', False):
                raise NTFError('web_dependency_missing', '此独立程序不含 Playwright。请改用已安装 web 可选依赖的 '
                               'NoteToFilm CLI，可用 ntf install-info --require-web 检查所选入口。')
            raise NTFError('web_dependency_missing', '无法导入 Playwright。请用安装器加 --with-web，或在当前 Python '
                           '环境安装 web 可选依赖。使用本机 Chrome 或执行 python -m playwright install chromium。')
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), partial(PageHandler, directory=str(project.root)))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.errors = []
        self.playwright = sync_playwright().start()
        self.browser, tried = None, []
        for option in ({}, {'channel': 'chrome'}, {'channel': 'msedge'}):
            try:
                self.browser = self.playwright.chromium.launch(headless=True, args=BROWSER_ARGS, **option)
                self.engine = option.get('channel', 'chromium')
                break
            except Exception as exc:  # Playwright raises its own error types per channel
                tried.append(f"{option.get('channel', 'chromium')}: {str(exc).splitlines()[0][:160]}")
        if self.browser is None:
            self.close()
            raise NTFError('web_browser_missing', '没有可用的无头浏览器；安装 Chromium（python -m playwright install chromium）或 Google Chrome。',
                           {'tried': tried})
        self.size = {'width': settings['width'], 'height': settings['height']}
        self.fps = settings['fps']
        self.dpr = dpr
        self.init_script = TEXT_HOOK.read_text(encoding='utf-8') if text_check else None
        relative = page.relative_to(project.root.resolve()).as_posix()
        query = urlencode({'w': settings['width'], 'h': settings['height'], 'fps': settings['fps'],
                           'duration': duration if duration is not None else '', 'render': 1})
        self.url = f'http://127.0.0.1:{self.server.server_address[1]}/{quote(relative)}?{query}'

    def open(self):
        page = self.browser.new_page(viewport=self.size, device_scale_factor=self.dpr)
        if self.init_script:
            page.add_init_script(self.init_script)
        page.on('pageerror', lambda error: self.errors.append(f'pageerror: {error}'[:300]))
        page.on('console', lambda message: message.type == 'error' and not message.text.startswith('Failed to load resource')
                and self.errors.append(f'console: {message.text}'[:300]))
        page.on('response', lambda response: response.status >= 400 and not response.url.endswith('/favicon.ico')
                and self.errors.append(f'{response.status} {response.url}'[:300]))
        page.goto(self.url)
        try:
            page.wait_for_function(READY, timeout=120000)
            page.evaluate("() => document.fonts ? document.fonts.ready.then(() => true) : true")
        except Exception as exc:
            raise NTFError('web_page_not_ready', '页面没有提供 window.render(t)，或 window.READY 一直未变为 true。',
                           {'errors': self.errors[-6:], 'detail': str(exc).splitlines()[0][:200]}) from exc
        self.check()
        return page

    def check(self):
        if self.errors:
            raise NTFError('web_page_error', '页面运行出错或缺少资源；修正后重试。', {'errors': self.errors[-6:]})

    def evaluate(self, page, script, t, frame_time=None):
        """Run render(t, frame) in the page; a rejected promise (a missing clip frame, a script error) becomes a
        project error that names the time instead of a browser traceback."""
        try:
            result = page.evaluate(script, [t, self.frame_info(t if frame_time is None else frame_time)])
        except NTFError:
            raise
        except Exception as exc:
            raise NTFError('web_page_error', '页面画这一帧时出错（常见于片段帧或图片取不到、脚本报错）；修正后重试。',
                           {'time_seconds': t, 'detail': str(exc).splitlines()[0][:200], 'errors': self.errors[-6:]}) from None
        self.check()
        return result

    def frame(self, page, t, frame_time=None):
        self.evaluate(page, RENDER, t, frame_time)
        return page.screenshot(type='png', clip={'x': 0, 'y': 0, **self.size}, caret='hide')

    def frame_info(self, time):
        return {'time': time, 'fps': self.fps}

    def close(self):
        for action in (lambda: self.browser and self.browser.close(), lambda: self.playwright.stop(),
                       self.server.shutdown, self.server.server_close):
            try:
                action()
            except Exception:
                pass


def web_render(project, page, *, scene_id, duration=None, select=None, fps=None, width=None, height=None,
               preview_times=None, force=False, dpr=1, subframes=1, shutter=.5, grain=0, text_check=False,
               text_scan=None, time_range=None):
    scene_id = check_id(scene_id, 'scene ID')
    slot = check_id(select or f'web.{scene_id}', 'selection slot')
    page = _page(project, page)
    settings = _settings(project, width, height, fps)
    if duration is not None and (isinstance(duration, bool) or not math.isfinite(duration) or duration <= 0):
        raise NTFError('web_render_parameters', '--duration 须为正的秒数。')
    preview_times = list(preview_times or [])
    if any(not math.isfinite(t) or t < 0 for t in preview_times):
        raise NTFError('web_render_parameters', '--preview-time 须为非负秒数。')
    options = {'dpr': dpr, 'subframes': subframes, 'shutter': shutter, 'grain': grain}
    if (isinstance(dpr, bool) or not isinstance(dpr, (int, float)) or not 1 <= dpr <= 3
            or not isinstance(subframes, int) or not 1 <= subframes <= 8
            or not isinstance(shutter, (int, float)) or not 0 < shutter <= 1
            or not isinstance(grain, (int, float)) or not 0 <= grain <= 40):
        raise NTFError('web_render_parameters', '--dpr 取 1–3，--subframes 取 1–8，--shutter 取 (0, 1]，--grain 取 0–40。')
    if text_check and not preview_times:
        raise NTFError('web_render_parameters', '--text-check 与 --preview-time 一起使用，检查指定时刻的文字；整段检查用 --text-scan。')
    time_range = _parse_ranges(time_range)
    if text_scan is not None:
        if preview_times:
            raise NTFError('web_render_parameters', '--text-scan 自己按间隔取样，不和 --preview-time 一起用。')
        if isinstance(text_scan, bool) or not isinstance(text_scan, (int, float)) or not .04 <= text_scan <= 10:
            raise NTFError('web_render_parameters', '--text-scan 是取样间隔秒数，取 0.04–10，常用 0.25。')
    elif time_range and preview_times:
        raise NTFError('web_render_parameters', '--range 用于 --text-scan 或局部重渲，不和 --preview-time 一起用。')
    if time_range and text_scan is None and grain:
        raise NTFError('web_render_parameters', '局部重渲沿用整片渲染时的颗粒设置，不另加 --grain；要换颗粒时整支渲染。')
    if time_range and text_scan is None:
        _pillow('--range')
    if not preview_times and text_scan is None and not shutil.which('ffmpeg'):
        raise NTFError('media_tool_missing', '渲染动画视频需要 FFmpeg，请安装后重试。')
    band = subtitle_band({**project.document.get('output', {}), 'width': settings['width'], 'height': settings['height']},
                         settings['width'], settings['height']) if text_check or text_scan is not None else None
    session = _Session(project, page, settings, duration, dpr=dpr, text_check=text_check or text_scan is not None)
    job = project.root / 'work' / ('web_' + uuid.uuid4().hex[:12])
    try:
        view = session.open()
        if duration is None:
            duration = view.evaluate("() => Number(window.DUR)")
            if not isinstance(duration, (int, float)) or not math.isfinite(duration) or duration <= 0:
                raise NTFError('web_render_parameters', '页面未设置 window.DUR；用 --duration 指定秒数。')
        frames = math.ceil(duration * settings['fps'] - 1e-8)
        if frames < 1:
            raise NTFError('web_render_parameters', '动画时长太短，请增加时长后重试。')
        window = frames / settings['fps']
        base = {'scene_id': scene_id, 'page': page.relative_to(project.root.resolve()).as_posix(),
                'duration_seconds': window, 'frames': frames, 'selection_slot': slot, 'browser': session.engine,
                **{k: settings[k] for k in ('width', 'height', 'fps')}}
        if time_range and time_range[-1][0] >= window:
            raise NTFError('web_render_parameters', '--range 须落在动画时长之内。', {'duration_seconds': window})
        if text_scan is not None:
            return _text_scan(project, session, view, job, base, settings, window, text_scan, time_range, dpr, band)
        if time_range:
            return _patch(project, session, view, job, base, settings, window, time_range, slot, scene_id,
                          options, subframes, shutter, dpr)
        if preview_times:
            if any(t >= window for t in preview_times):
                raise NTFError('web_render_parameters', '--preview-time 须位于动画时长之内。', {'duration_seconds': window})
            job.mkdir(parents=True)
            stills, mismatched, text_report = [], [], []
            for t in preview_times:
                if text_check:
                    boxes = session.evaluate(view, RENDER_AND_COLLECT, t)
                    image = view.screenshot(type='png', clip={'x': 0, 'y': 0, **session.size}, caret='hide')
                else:
                    image = session.frame(view, t)
                target = job / f'preview_{t:.3f}s.png'
                target.write_bytes(image)
                stills.append({'time_seconds': t, 'path': target.relative_to(project.root).as_posix()})
                if text_check:
                    issues = analyze_text(boxes, settings['width'], settings['height'], subtitles=band)
                    entry = {'time_seconds': t, 'text_boxes': len(boxes), 'issues': issues}
                    if issues:
                        counts = {}
                        for issue in issues:
                            counts[issue['type']] = counts.get(issue['type'], 0) + 1
                        entry['counts'] = counts
                    if issues:
                        marked = _mark_issues(image, issues, dpr, job / f'text_{t:.3f}s.png')
                        if marked:
                            entry['marked_path'] = marked.relative_to(project.root).as_posix()
                    text_report.append(entry)
            fresh = session.open()  # same times in another order, after an unrelated time
            session.frame(fresh, (preview_times[0] + window * .61 + .17) % window)
            for t in reversed(preview_times):
                share = _difference(session.frame(fresh, t), (job / f'preview_{t:.3f}s.png').read_bytes())
                if share > .0005:
                    mismatched.append({'time_seconds': t, 'changed_pixel_share': round(share, 5)})
            fresh.close()
            result = {'status': 'previewed', **base, 'previews': stills, 'deterministic': not mismatched,
                      'nondeterministic': sorted(mismatched, key=lambda item: item['time_seconds'])}
            if text_check:
                result['text_check'] = text_report
                if band:
                    result['subtitle_band'] = band
            return result
        fingerprint = _fingerprint(page, {**settings, **options}, window)
        if not force:
            for asset in project.state['assets'].values():
                source = asset.get('source', {})
                if source.get('type') == 'web' and source.get('fingerprint') == fingerprint:
                    path = project.path(asset['path'])
                    if path.is_file() and file_digest(path) == asset['sha256']:
                        project.select(slot, [asset['id']])
                        return {'status': 'reused', **base, 'asset_id': asset['id'], 'path': asset['path']}
        job.mkdir(parents=True)
        partial_file = job / 'render.mp4'
        filters = []
        if dpr != 1:
            filters.append(f"scale={settings['width']}:{settings['height']}:flags=lanczos")
        if grain:
            filters.append(f'noise=alls={grain:g}:allf=t')
        encode = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
                  '-f', 'image2pipe', '-framerate', settings['fps_expression'], '-c:v', 'png', '-i', '-', '-an']
        if filters:
            encode += ['-vf', ','.join(filters)]
        encode += ['-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '16', '-preset', 'medium',
                   '-movflags', '+faststart', str(partial_file)]
        fps_value = settings['fps']
        with _media_pipe(encode, encode=True) as encoder:
            for index in range(frames):
                t = index / fps_value
                samples = [min(max(0.0, t + ((k + .5) / subframes - .5) * shutter / fps_value), window - 1e-6)
                           for k in range(subframes)] if subframes > 1 else [t]
                encoder.write(_average([session.frame(view, sample, t) for sample in samples]))
        _check_export(partial_file, settings, window)
        destination = project.root / 'assets/videos' / ('web_' + uuid.uuid4().hex[:16] + '.mp4')
        destination.parent.mkdir(parents=True, exist_ok=True)
        partial_file.replace(destination)
        asset = project.register_file(destination, 'video', {'type': 'web', 'scene_id': scene_id, 'page': base['page'],
                                                             'fingerprint': fingerprint, **({'grain': grain} if grain else {}),
                                                             **{key: options[key] for key in PATCH_SETTINGS}}, slot)
        atomic_json(job / 'render.json', {**base, 'asset_id': asset['id'], 'fingerprint': fingerprint})
        return {'status': 'rendered', **base, **options, 'asset_id': asset['id'], 'path': asset['path']}
    finally:
        session.close()


def _text_scan(project, session, view, job, base, settings, window, step, time_range, dpr, band=None):
    """Text check at a fixed interval over the film (or the given ranges); issues at consecutive samples merge into spans.
    A span seen at one sample is usually a camera move passing through; one held over several samples is on screen."""
    ranges = [(start, min(end, window)) for start, end in (time_range or [(0.0, window)])]
    times = []
    for start, end in ranges:
        t = start
        while t < end - 1e-9:
            times.append(round(t, 3))
            t += step
    job.mkdir(parents=True)
    hits, open_keys, marked_count = {}, set(), 0
    for t in times:
        boxes = session.evaluate(view, RENDER_AND_COLLECT, t)
        issues = analyze_text(boxes, settings['width'], settings['height'], subtitles=band)
        keys = set()
        fresh = []
        for issue in issues:
            text = ' / '.join(issue['text']) if isinstance(issue['text'], list) else issue['text']
            key = (issue['type'], text)
            if key in keys:
                continue
            keys.add(key)
            if key not in open_keys:
                fresh.append((key, issue))
            hits.setdefault(key, []).append([t, issue['box'], None])
        if fresh and marked_count < 60:
            image = view.screenshot(type='png', clip={'x': 0, 'y': 0, **session.size}, caret='hide')
            marked = _mark_issues(image, [issue for _, issue in fresh], dpr, job / f'text_{t:.3f}s.png')
            if marked:
                marked_count += 1
                for key, _ in fresh:
                    hits[key][-1][2] = marked.relative_to(project.root).as_posix()
        open_keys = keys
    spans = _merge_spans(hits, step)
    counts = {}
    for span in spans:
        counts[span['type']] = counts.get(span['type'], 0) + 1
    return {'status': 'text_scanned', **base, 'step_seconds': step, **_range_fields(ranges), 'samples': len(times),
            'spans': spans, 'counts': counts, **({'subtitle_band': band} if band else {})}


def _patch(project, session, view, job, base, settings, window, time_range, slot, scene_id, options, subframes, shutter, dpr):
    """Re-render only the frames inside the ranges and splice them into the video adopted at the slot.
    Frames outside the ranges are decoded from that video and encoded again with the new ones, once for all ranges,
    so several fixes in one call cost one re-encode; grain the base was rendered with is added to the new frames only,
    since the decoded ones already carry it."""
    state = project.state
    selected = state.get('selection', {}).get(slot)
    selected = selected[0] if isinstance(selected, list) and selected else selected
    asset = state['assets'].get(selected) if isinstance(selected, str) else None
    if not asset or asset.get('source', {}).get('type') != 'web' or asset.get('source', {}).get('page') != base['page']:
        raise NTFError('web_patch_base', '局部重渲要拼回同一页面已采用的整片；先整支渲染一次，或用 --select 指向它。',
                       {'selection_slot': slot})
    # 同画幅、帧率和时长的文件也可能被换过。按登记摘要核对实际参与拼接的底片。
    source = project.path(project.resolve({'asset_id': selected}, state)['path'])
    meta = probe(source)
    fps = settings['fps']
    if not _matches_video(meta, settings, window):
        raise NTFError('web_patch_base', '已采用的整片与本次画幅、帧率或时长不一致，请沿用原设置或整支重新渲染。',
                       {'base': {k: meta.get(k) for k in ('width', 'height', 'fps', 'duration_seconds')},
                        'expected_fps': fps, 'expected_duration': window})
    # Full renders made before these settings were recorded carry none; there is nothing to compare against.
    mismatched = {key: {'base': asset['source'][key], 'given': options[key]}
                  for key in PATCH_SETTINGS if key in asset['source'] and asset['source'][key] != options[key]}
    if mismatched:
        raise NTFError('web_patch_base', '局部重渲的 --dpr、--subframes、--shutter 须与那支整片相同，否则补上的这一段与其余画面不一致；按 details.settings 里的 base 重试，要换设置就整支重新渲染。',
                       {'selection_slot': slot, 'settings': mismatched})
    frames = base['frames']
    spans = _frame_spans(time_range, fps, frames)
    grain = asset['source'].get('grain', 0)
    enable = '+'.join(f'between(n,{first},{last - 1})' for first, last in spans)
    filters = ['-vf', f"noise=alls={grain:g}:allf=t:enable='{enable}'"] if grain and spans else []
    size = (settings['width'], settings['height'])
    frame_bytes = size[0] * size[1] * 3
    job.mkdir(parents=True)
    partial_file = job / 'render.mp4'
    decode = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-xerror', '-i', str(source),
              '-frames:v', str(frames), '-fps_mode', 'passthrough', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-']
    encode = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
              '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{size[0]}x{size[1]}',
              '-framerate', settings['fps_expression'], '-i', '-', '-an', *filters,
              '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '16', '-preset', 'medium',
              '-movflags', '+faststart', str(partial_file)]
    with _media_pipe(decode, encode=False) as decoder, _media_pipe(encode, encode=True) as encoder:
        for index in range(frames):
            old = _read_exact(decoder, frame_bytes)
            if len(old) != frame_bytes:
                raise NTFError('web_patch_base', '已采用的整片帧数不够，无法局部替换；整支重新渲染。', {'frame': index})
            if any(first <= index < last for first, last in spans):
                t = index / fps
                samples = [min(max(0.0, t + ((k + .5) / subframes - .5) * shutter / fps), window - 1e-6)
                           for k in range(subframes)] if subframes > 1 else [t]
                old = _rgb(_average([session.frame(view, sample, t) for sample in samples]), size)
            encoder.write(old)
    _check_export(partial_file, settings, window)
    # 解码和补帧可能耗时较长。发布前确认底片在此期间没有变动。
    project.resolve({'asset_id': selected}, state)
    destination = project.root / 'assets/videos' / ('web_' + uuid.uuid4().hex[:16] + '.mp4')
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial_file.replace(destination)
    registered = project.register_file(destination, 'video', {'type': 'web', 'scene_id': scene_id, 'page': base['page'],
                                                              'patch_of': asset['id'], **_range_fields(time_range),
                                                              **{key: options[key] for key in PATCH_SETTINGS},
                                                              **({'grain': grain} if grain else {})}, slot)
    atomic_json(job / 'render.json', {**base, 'asset_id': registered['id'], 'patch_of': asset['id'], **_range_fields(time_range)})
    return {'status': 'patched', **base, **options, **_range_fields(time_range),
            'frames_rendered': sum(last - first for first, last in spans),
            'base_asset_id': asset['id'], 'asset_id': registered['id'], 'path': registered['path']}
