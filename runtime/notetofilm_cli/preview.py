"""Export only review media and a standalone HTML page, without project secrets."""
from __future__ import annotations
import html
import json
import math
import re
from pathlib import Path
import shutil
import sys
import uuid

from .errors import NTFError
from .inspection import inspect_media
from .io import atomic_json, file_digest, read_json
from .media import probe


def _timeline(value, duration=None, fps=30):
    if not isinstance(value, dict) or not isinstance(value.get('scenes'), list):
        raise NTFError('preview_timeline_invalid', '时间表须包含 scenes 数组。')
    windows = {}
    last_start = -1
    tolerance = max(.1, 1.1 / fps)
    for scene in value['scenes']:
        if not isinstance(scene, dict) or not isinstance(scene.get('id'), str) or not scene['id'] or scene['id'] in windows:
            raise NTFError('preview_timeline_invalid', '时间表中的镜头 ID 必须唯一且非空。')
        start, end = scene.get('start_seconds'), scene.get('end_seconds')
        if any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) for x in (start, end)):
            raise NTFError('preview_timeline_invalid', '镜头窗口须使用有限的秒数。')
        if not 0 <= start < end or start < last_start or (duration is not None and end > duration + tolerance):
            raise NTFError('preview_timeline_mismatch', '时间表的镜头顺序或窗口与最终视频不符。')
        windows[scene['id']] = (start, end)
        last_start = start
    total = value.get('duration_seconds')
    if duration is not None and (isinstance(total, bool) or not isinstance(total, (int, float)) or
                                 not math.isfinite(total) or abs(total - duration) > tolerance):
        raise NTFError('preview_timeline_mismatch', '时间表总时长与最终视频不符，请选择对应版本。')
    return windows


def _verified_input(project, name, expected):
    """只使用登记了摘要的项目内原文件，不跟随改指其他位置的路径。"""
    if not expected or not name or Path(name).is_absolute():
        return None
    try:
        path = project.path(name)
        if path == project.root / name and path.is_file() and file_digest(path) == expected:
            return path
    except (NTFError, OSError, ValueError, RuntimeError):
        return None
    return None


def _render_cards(project, record, windows):
    """按选定版的镜头窗口排卡片，只从该版可核对的快照补充内容。"""
    if record.get('scenes') and list(_timeline(record).items()) != list(windows.items()):
        raise NTFError('preview_timeline_mismatch', '镜头顺序或时间与合成登记不符，请恢复该版时间表。')
    hashes = record.get('artifact_sha256') or {}
    if not isinstance(hashes, dict):
        raise NTFError('preview_timeline_mismatch', '交付摘要格式不正确，请核对该版合成记录。')
    timeline = record.get('timeline_path')
    for name in (timeline, record.get('video_path')):
        if name and name in hashes and file_digest(project.path(name)) != hashes[name]:
            raise NTFError('preview_timeline_mismatch', '时间表或成片与合成登记不符，请核对该版文件。')

    # 旧工程可能只留下时间表。没有登记快照摘要时，仍可按镜号审片。
    cards = [{'id': sid} for sid in windows]
    fallback = cards, '视频项目'
    if not timeline:
        return fallback
    inputs = Path(timeline).with_name('inputs.json')
    path = _verified_input(project, inputs, hashes.get(inputs.as_posix()))
    if path is None:
        return fallback
    try:
        snapshot = read_json(path)
        scenes = snapshot['manifest']['scenes']
        if [s['id'] for s in scenes] != list(windows):
            return fallback
        board = {}
        for saved in snapshot.get('storyboard', {}).get('scenes', []):
            sid = saved['id']
            # 重复镜号保留空记录，第三次出现时也不能重新采用文案或裁切。
            board[sid] = saved if sid not in board else {}
        title = snapshot.get('project', {}).get('title')
    except (NTFError, KeyError, TypeError, AttributeError):
        return fallback

    for card, scene in zip(cards, scenes):
        saved = board.get(card['id'], {})
        card['visuals'] = scene.get('visuals')
        for key in ('title', 'narration'):
            if isinstance(saved.get(key), str) and saved[key].strip():
                card[key] = saved[key]
        if isinstance(saved.get('review'), dict) and isinstance(saved['review'].get('crop'), str):
            card['review'] = saved['review']
    return cards, title if isinstance(title, str) and title.strip() else '视频项目'


def export_preview(project, *, output=None, video=None, render_id=None, timeline_file=None, max_width=960, jpeg_quality=80):
    explicit_render = render_id is not None
    if explicit_render and (not isinstance(render_id, str) or not render_id.strip()):
        raise NTFError('preview_parameters', '--render 需要非空的合成 ID，请用 ntf trace PROJECT 查找。')
    if video is not None and explicit_render:
        raise NTFError('preview_parameters', 'Select either --video or --render, not both.')
    if timeline_file and not video:
        raise NTFError('preview_parameters', '--timeline 必须与明确的 --video 一起使用。')
    state=project.state
    renders=state.get('renders',{})
    record={}
    if explicit_render:
        if render_id not in renders:
            raise NTFError('preview_render_missing', 'The requested render ID is not in this project.')
        record=renders[render_id]
    elif not video:
        completed=[r for r in renders.values() if r.get('video_path') and project.path(r['video_path']).is_file()]
        if completed:record=max(completed,key=lambda r:r.get('created_at',''))
    movie=Path(video).expanduser().resolve() if video else (project.path(record['video_path']) if record.get('video_path') else None)
    info=probe(movie) if movie else None
    if movie and info['kind']!='video':
        raise NTFError('preview_parameters', '--video must be an actual video file.')
    timeline={}
    if timeline_file:
        timeline=json.loads(Path(timeline_file).expanduser().resolve().read_text(encoding='utf-8'))
    elif record.get('timeline_path'):
        timeline=json.loads(project.path(record['timeline_path']).read_text(encoding='utf-8'))
    elif explicit_render and record.get('scenes'):
        timeline=record
    windows=_timeline(timeline, info['duration_seconds'] if info else None, info.get('fps',30) if info else 30) if timeline else {}
    if explicit_render:
        storyboard, project_title = _render_cards(project, record, windows)
    else:
        storyboard = project.storyboard.get('scenes',[])
        project_title = project.document.get('title','视频项目')
    if timeline_file and storyboard and set(windows) != {scene['id'] for scene in storyboard}:
        raise NTFError('preview_timeline_mismatch', '时间表与正式分镜的镜头 ID 不一致，请同步分镜或选择对应时间表。')
    if timeline_file:
        by_id={scene['id']:scene for scene in storyboard}
        storyboard=[by_id.get(scene['id'], {'id':scene['id']}) for scene in timeline['scenes']]
    directory=Path(output).expanduser().resolve() if output else project.root/'views'/('preview_'+uuid.uuid4().hex[:10])
    if directory.exists() and (not directory.is_dir() or any(directory.iterdir())):
        raise NTFError('output_exists', 'Choose an empty preview directory; existing pages are preserved.')
    directory.mkdir(parents=True,exist_ok=True)
    if movie:
        shutil.copyfile(movie,directory/'movie.mp4')
        inspect_media(movie,output=directory/'poster',frames=1,max_width=max_width,jpeg_quality=jpeg_quality,write_report=False)
    rows=[];identities={}
    for number,scene in enumerate(storyboard,1):
        sid=scene['id'];source=None;identity=None
        refs=scene.get('visuals')
        if not refs and not explicit_render:
            slots=[f'{sid}.video',f'{sid}.image']+[a['selection_slot'] for a in project.plan['actions'] if a.get('scene_id')==sid and a.get('selection_slot') and a['kind'] in ('image','video')]
            slot=next((k for k in slots if k in state['selection']),None)
            if slot:refs=[{'selection':slot}]
            elif scene.get('review',{}).get('reference_asset_id'):refs=[{'asset_id':scene['review']['reference_asset_id']}]
        if explicit_render:
            # 有成片时只从该版视频取帧。预排只有在素材摘要相符时才使用原文件。
            ref = refs[0] if isinstance(refs, list) and refs and isinstance(refs[0], dict) else {}
            sha = ref.get('sha256')
            if isinstance(sha, str) and sha:
                identity = (sha, scene.get('review', {}).get('crop', 'center'))
                if not movie and isinstance(ref.get('path'), str):
                    source = _verified_input(project, ref['path'], sha)
        elif refs:
            try:
                resolved=project.resolve(refs)[0]
                source=project.path(resolved['path']);identity=(resolved.get('sha256'),scene.get('review',{}).get('crop','center'))
            except NTFError:
                source=None
        window=windows.get(sid)
        if window is None and scene.get('planned_window'):
            window=(scene['planned_window']['start'],scene['planned_window']['end'])
        at=None
        if movie and window and 0<=window[0]<window[1]<=info['duration_seconds']+.1:
            source=movie;at=[min(info['duration_seconds']-.01,(window[0]+window[1])/2)]
        thumb=None
        if source:
            folder=directory/f'scene_{number:02d}'
            inspected=inspect_media(source,output=folder,frames=1,max_width=max_width,jpeg_quality=jpeg_quality,at_seconds=at,write_report=False)
            if inspected['previews']:thumb=Path(inspected['previews'][0]['path']).relative_to(directory).as_posix()
        row={'number':number,'scene_id':sid,'title':scene.get('title',sid),'narration':scene.get('narration',''),
             'start_seconds':window[0] if window else None,'end_seconds':window[1] if window else None,'thumbnail':thumb}
        rows.append(row)
        if identity and identity[0]:identities.setdefault(identity,[]).append(sid)
    reused=[ids for ids in identities.values() if len(ids)>1]
    cards=[]
    for r in rows:
        thumb=f'<img src="{r["thumbnail"]}" alt="分镜预览">' if r['thumbnail'] else '<div class="missing">素材待选</div>'
        start=f' data-start="{r["start_seconds"]}"' if movie and r['start_seconds'] is not None else ''
        cards.append(f'<button{start}>{thumb}<b>{r["number"]:02d} · {html.escape(r["title"])}</b><p>{html.escape(r["narration"])}</p></button>')
    player='<video id="film" controls playsinline preload="metadata" poster="poster/frame_01.jpg" src="movie.mp4"></video><p><a href="movie.mp4" download>下载MP4</a></p>' if movie else ''
    title=html.escape(project_title)
    page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>__TITLE__</title><style>body{max-width:1180px;margin:30px auto;padding:0 22px;background:#131b22;color:#e5ecec;font:15px/1.65 sans-serif}h1{font-size:28px}video{display:block;width:100%;background:#000}.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:24px 0}button{padding:0;background:#1d2a33;border:1px solid #41505c;color:#e4e9e8;text-align:left;cursor:pointer}img,.missing{display:block;width:100%;aspect-ratio:16/9;object-fit:cover}.missing{display:grid;place-items:center;color:#a7b7be}button b,button p{display:block;margin:10px 12px}button p{font-size:12px;color:#afbec6}a{color:#cdb482}.meta{color:#afbec6}@media(max-width:780px){.grid{grid-template-columns:repeat(2,1fr)}}</style><h1>__TITLE__</h1><p class="meta">__META__</p>__PLAYER__<div class="grid">__CARDS__</div><script>let v=document.getElementById('film');document.querySelectorAll('[data-start]').forEach(b=>b.onclick=()=>{v.currentTime=Number(b.dataset.start);v.play()});</script></html>'''
    meta=f'{len(rows)} 幕'+(f' · {info["duration_seconds"]:.2f} 秒 · {info["width"]}×{info["height"]}' if info else ' · 分镜预览')
    # 只匹配原模板，保留项目名和分镜文字中与占位符同名的字样。
    fields = {'__TITLE__': title, '__META__': meta, '__PLAYER__': player, '__CARDS__': ''.join(cards)}
    page = re.sub('|'.join(map(re.escape, fields)), lambda match: fields[match.group()], page)
    (directory/'review.html').write_text(page, encoding='utf-8')
    bundle={'scene_count':len(rows),'movie':'movie.mp4' if movie else None,'scenes':rows,'reused_source_groups':reused}
    atomic_json(directory/'review-data.json',bundle)
    source_cli=Path(__file__).resolve().parents[2]/'scripts/ntf.py'
    if getattr(sys,'frozen',False):
        command=[sys.executable]
    else:
        command=[sys.executable,str(source_cli)] if source_cli.is_file() else [sys.executable,'-m','notetofilm_cli']
    return {'page':str(directory/'review.html'),'directory':str(directory),**bundle,
            'serve_argv':command+['serve','--port','0','--directory',str(directory)]}
