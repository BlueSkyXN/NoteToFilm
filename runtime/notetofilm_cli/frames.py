"""Turn an adopted video clip into the numbered frame sequence a code-animation page reads (media/<name>/000.jpg …)."""
from __future__ import annotations
import math
import stat
import tempfile
from contextlib import suppress
from pathlib import Path

from .errors import NTFError
from .io import atomic_json, digest, file_digest, project_lock, read_json
from .media import probe, run_media_command
from .storage import _identity, _remove, require_unused_frame_directory

_MARKER = '.ntf-frames.json'
# 在 Finder 里看过帧目录就会留下 .DS_Store，它不是帧，也不是用户的原件。
_IGNORED = {_MARKER, '.DS_Store'}
_RESERVED = {'assets', 'renders', 'work', 'cache', 'sources', 'views'}


def _entries(folder):
    return {item.name: item.lstat() for item in folder.iterdir()}


def _same_entries(before, after):
    return before.keys() == after.keys() and all(_identity(info) == _identity(after[name])
                                                  for name, info in before.items())


def _sequence(folder, files):
    """文件名相同的照片也可能是原件。只替换由本命令生成、内容仍完整的帧序列。"""
    hashes = []
    for index in range(len(files.keys() - _IGNORED)):
        frame = folder / f'{index:03d}.jpg'
        info = files.get(frame.name)
        if not info or not stat.S_ISREG(info.st_mode) or not info.st_size or info.st_nlink != 1:
            raise NTFError('output_exists', '帧目录中有其他文件或序列不完整，请换一个空目录。')
        hashes.append(file_digest(frame))
    if not hashes and _MARKER not in files:
        raise NTFError('media_command_failed', '没有抽出任何帧，请检查视频和抽帧帧率。')
    return {'frames': len(hashes), 'sha256': digest(hashes)}


def _destination(project, output, source, force):
    target = project.path(output)
    parts = target.relative_to(project.root).parts
    if (not parts or parts[0].casefold() in _RESERVED or source.is_relative_to(target)
            or (project.root / output).is_symlink()):
        raise NTFError('output_input_collision', '请使用独立的帧目录，例如 animation/film/media/s01。')
    if not target.exists():
        return target, None, {}
    if not target.is_dir():
        raise NTFError('output_exists', '输出位置已有文件，请换一个空目录。')
    info = target.stat()
    files = _entries(target)
    if files:
        marker = target / _MARKER
        details = {'output': str(output)}
        if not force:
            raise NTFError('output_exists', '输出目录已有内容，请换空目录。替换本命令生成的帧可加 --force。', details)
        try:
            recorded = read_json(marker) if not marker.is_symlink() and marker.is_file() else None
        except NTFError:
            recorded = None
        if not recorded or recorded != _sequence(target, files):
            raise NTFError('output_exists', '缺少有效抽帧记录或已有帧被修改，请保留原件并换一个空目录。', details)
        if any(project.path(asset['path']).is_relative_to(target) for asset in project.state['assets'].values()):
            raise NTFError('output_input_collision', '目录中的帧已登记为工程素材，请换一个空目录。', details)
    return target, (info.st_dev, info.st_ino, info.st_mtime_ns), files


def _cleanup_backup(project, previous, files):
    # 新帧已经就位。只移除逐项核验过的旧帧，目录中后来写入的文件留给用户。
    result = _remove(previous, files)
    retained = previous
    if not result['issues']:
        try:
            previous.rmdir()
            retained = previous.parent
            previous.parent.rmdir()
        except OSError as exc:
            result['issues'].append({'path': '.', 'reason': type(exc).__name__})
    if result['issues']:
        result['backup'] = retained.relative_to(project.root).as_posix()
    return result


def _publish(project, output, source, force, original, staged):
    # FFmpeg 在锁外运行。移交前再核对目标，避免覆盖抽帧期间写入的文件。
    with project_lock(project.root):
        target, identity, files = _destination(project, output, source, force)
        if (target, identity) != original[:2] or not _same_entries(original[2], files):
            raise NTFError('output_exists', '抽帧期间输出目录发生变化，请核对原件后重试。')
        if identity is None:
            staged.rename(target)
            return
        if files:
            require_unused_frame_directory(project, target)
        backup = Path(tempfile.mkdtemp(prefix='.ntf-previous-', dir=target.parent))
        previous = backup / 'contents'
        try:
            target.rename(previous)
            try:
                # 外部编辑器不持有工程锁。移走后核对实际目录，捕获枚举或计算摘要期间的改动。
                moved = previous.lstat()
                if (not stat.S_ISDIR(moved.st_mode) or (moved.st_dev, moved.st_ino) != identity[:2]
                        or not _same_entries(files, _entries(previous))):
                    raise NTFError('output_exists', '原目录在替换前发生变化，请保留原件并换一个空目录。')
                staged.rename(target)
            except BaseException:
                try:
                    previous.rename(target)
                except OSError as exc:
                    raise NTFError('frames_restore_failed', '帧目录恢复失败，请从 backup 取回原帧。',
                                   {'backup': str(previous), 'output': str(target)}) from exc
                raise
        except BaseException:
            # 恢复失败时留住备份，不能随临时的新帧一起清掉。
            with suppress(OSError):
                backup.rmdir()
            raise
    return _cleanup_backup(project, previous, files)


def extract_frames(project, *, select=None, asset_id=None, output, fps=24.0, width=None, height=None,
                   jpeg_quality=3, force=False):
    """Frames are named from 000.jpg at a fixed rate; the page maps clip seconds to floor(seconds * fps)."""
    if bool(select) == bool(asset_id):
        raise NTFError('frames_parameters', '用 --select 采用位或 --asset 素材 ID 二选一指定片段。')
    if (isinstance(fps, bool) or not math.isfinite(fps) or not 1 <= fps <= 60
            or type(jpeg_quality) is not int or not 2 <= jpeg_quality <= 31):
        raise NTFError('frames_parameters', '抽帧帧率用 1–60，JPEG 质量用 2–31（越小越好）。')
    ref = project.resolve({'selection': select} if select else {'asset_id': asset_id})
    if isinstance(ref, list):
        raise NTFError('frames_parameters', '这个采用位对应多个素材；用 --asset 指定其中一个。', {'select': select})
    if ref.get('kind') != 'video':
        raise NTFError('frames_parameters', '只能从视频素材抽帧。', {'asset_id': ref.get('asset_id')})
    if width is None or height is None:
        from .compose import _settings
        settings = _settings({'output': project.document.get('output', {})})
        width = settings['width'] if width is None else width
        height = settings['height'] if height is None else height
    if any(isinstance(v, bool) or not isinstance(v, int) or v < 16 or v > 8192 for v in (width, height)):
        raise NTFError('frames_parameters', '帧的宽高用 16–8192 的整数。')
    source = project.path(ref['path'])
    original = _destination(project, output, source, force)
    target = original[0]
    info = probe(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.ntf-frames-', dir=target.parent) as tmp:
        staged = Path(tmp) / 'frames'
        staged.mkdir()
        run_media_command(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-xerror', '-i', str(source),
                           '-map', '0:v:0', '-vf', f'fps={fps:g},scale={width}:{height}:flags=lanczos',
                           '-q:v', str(jpeg_quality), '-start_number', '0', str(staged / '%03d.jpg')], timeout=900)
        sequence = _sequence(staged, _entries(staged))
        atomic_json(staged / _MARKER, sequence)
        cleanup = _publish(project, output, source, force, original, staged)
    return {'output': target.relative_to(project.root).as_posix(), 'asset_id': ref.get('asset_id'), 'frames': sequence['frames'],
            'fps': fps, 'width': width, 'height': height, 'source_duration_seconds': info.get('duration_seconds'),
            **({'cleanup': cleanup} if cleanup is not None else {}),
            'naming': '000.jpg 起，第 i 帧对应素材 i / fps 秒'}
