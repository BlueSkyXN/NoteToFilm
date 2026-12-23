"""视频片段加代码动画的成片工具：抽帧、逐词时间表、骨架模块。"""
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from notetofilm_cli.errors import NTFError
from notetofilm_cli.frames import extract_frames
from notetofilm_cli.io import atomic_json
from notetofilm_cli.project import init_project
from notetofilm_cli.project_check import check_project
from notetofilm_cli.runner import compose_project
from notetofilm_cli.timing import export_timing_js

ROOT = Path(__file__).resolve().parents[2]
STARTER = ROOT / '.agents/skills/notetofilm-compose/assets/code-animation'


def ffmpeg(*args):
    subprocess.run(['ffmpeg', '-v', 'error', '-y', *args], check=True, capture_output=True)


class HybridKitTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='ntf-hybrid-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = init_project(self.root / 'project')

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg required')
    def test_frames_are_numbered_from_zero_at_the_requested_rate(self):
        clip = self.root / 'clip.mp4'
        ffmpeg('-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=30:d=2', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(clip))
        self.project.import_asset(clip, 'video', 's01.video')
        result = extract_frames(self.project, select='s01.video', output='animation/film/media/s01', fps=12,
                                width=160, height=90)
        folder = self.project.root / 'animation/film/media/s01'
        self.assertEqual(result['frames'], 24)
        self.assertTrue((folder / '000.jpg').is_file())
        self.assertTrue((folder / '023.jpg').is_file())
        from PIL import Image
        with Image.open(folder / '000.jpg') as first:
            self.assertEqual(first.size, (160, 90))
        with self.assertRaises(NTFError) as error:   # 已有帧的目录不悄悄覆盖
            extract_frames(self.project, select='s01.video', output='animation/film/media/s01')
        self.assertEqual(error.exception.code, 'output_exists')
        again = extract_frames(self.project, select='s01.video', output='animation/film/media/s01', fps=6,
                               width=160, height=90, force=True)
        self.assertEqual(again['frames'], 12)
        self.assertEqual(len(list(folder.glob('*.jpg'))), 12)
        # 在 Finder 里打开过目录仍可重抽，用户放进来的文件仍会拦下。
        (folder / '.DS_Store').write_bytes(b'finder')
        again = extract_frames(self.project, select='s01.video', output='animation/film/media/s01', fps=4,
                               width=160, height=90, force=True)
        self.assertEqual((again['frames'], again['cleanup']['issues']), (8, []))
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ['.ntf-frames.json', *(f'{i:03d}.jpg' for i in range(8))])
        (folder / 'notes.txt').write_bytes(b'mine')
        with self.assertRaises(NTFError) as error:
            extract_frames(self.project, select='s01.video', output='animation/film/media/s01', force=True)
        self.assertEqual(error.exception.code, 'output_exists')
        self.assertEqual((folder / 'notes.txt').read_bytes(), b'mine')

    def test_force_never_removes_sources_or_unowned_directories(self):
        root = self.project.root
        folder = root / 'animation/film'
        folder.mkdir(parents=True)
        (folder / 'index.html').write_bytes(b'page')
        (root / 'photos').mkdir()
        (root / 'photos/000.jpg').write_bytes(b'photo')
        src = root / 'assets/videos/source.mp4'
        src.write_bytes(b'video')
        self.project.register_file(src, selection_slot='clip', metadata={'kind': 'video'})
        paths = ['.', 'assets', 'assets/videos', 'assets/images', 'sources', 'renders/r_123', 'work/a',
                 'cache/segments', 'views', 'project.json', 'photos', 'animation/film', 'animation/film/..']
        with patch('notetofilm_cli.frames.run_media_command') as command:
            for output in paths:
                with self.subTest(output=output), self.assertRaises(NTFError) as error:
                    extract_frames(self.project, select='clip', output=output, force=True)
                self.assertIn(error.exception.code, ('output_exists', 'output_input_collision'))
            with self.assertRaises(NTFError) as error:
                extract_frames(self.project, select='clip', output='new', width=0)
            self.assertEqual(error.exception.code, 'frames_parameters')
            command.assert_not_called()
        self.assertEqual((folder / 'index.html').read_bytes(), b'page')
        self.assertEqual((root / 'photos/000.jpg').read_bytes(), b'photo')
        self.assertEqual(src.read_bytes(), b'video')

    def test_force_keeps_old_frames_on_failure_or_concurrent_edits(self):
        src = self.project.root / 'assets/videos/source.mp4'
        src.write_bytes(b'video')
        self.project.register_file(src, selection_slot='clip', metadata={'kind': 'video'})
        folder = self.project.root / 'animation/media/clip'
        folder.mkdir(parents=True)
        frame = folder / '000.jpg'

        def render(args, **kwargs):
            (Path(args[-1]).parent / '000.jpg').write_bytes(b'frame')

        def replace():
            extract_frames(self.project, select='clip', output='animation/media/clip', force=True)

        with patch('notetofilm_cli.frames.probe', return_value={}), \
                patch('notetofilm_cli.frames.run_media_command', side_effect=render) as command:
            replace()
            original = {f.name: f.read_bytes() for f in folder.iterdir()}
            for failure in (NTFError('media_command_failed', 'failed'), None):
                command.side_effect = failure
                with self.assertRaises(NTFError):
                    replace()
                self.assertEqual({f.name: f.read_bytes() for f in folder.iterdir()}, original)

            rename = Path.rename

            def fail_move(path, target):
                if path.name == 'frames' and target == folder:
                    raise OSError('publish failed')
                return rename(path, target)

            command.side_effect = render
            with patch.object(Path, 'rename', fail_move), self.assertRaises(OSError):
                replace()
            self.assertEqual({f.name: f.read_bytes() for f in folder.iterdir()}, original)
            self.assertEqual(list(folder.parent.iterdir()), [folder])

            def edit_during_render(args, **kwargs):
                render(args)
                (folder / 'notes.txt').write_bytes(b'keep')

            command.side_effect = edit_during_render
            with self.assertRaises(NTFError):
                replace()
            self.assertEqual((folder / 'notes.txt').read_bytes(), b'keep')
            (folder / 'notes.txt').unlink()
            frame.write_bytes(b'manual edit')
            with self.assertRaises(NTFError):
                replace()
            self.assertEqual(frame.read_bytes(), b'manual edit')

    def frame_folder(self):
        clip = self.root / 'clip.mp4'
        ffmpeg('-f', 'lavfi', '-i', 'testsrc2=s=96x64:r=10:d=1', '-c:v', 'libx264', str(clip))
        self.project.import_asset(clip, selection_slot='clip')
        options = dict(select='clip', output='animation/film/media/s01', width=96, height=64)
        extract_frames(self.project, fps=10, **options)
        return self.project.path(options['output']), options

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg required')
    def test_force_rechecks_actual_backup_before_removing_anything(self):
        folder, options = self.frame_folder()
        original = (folder / '009.jpg').read_bytes()
        rename = Path.rename

        def late_change(path, target):
            if path == folder:
                (folder / 'notes.txt').write_bytes(b'keep')
            return rename(path, target)

        with patch.object(Path, 'rename', late_change), self.assertRaises(NTFError):
            extract_frames(self.project, fps=5, force=True, **options)
        self.assertEqual((folder / 'notes.txt').read_bytes(), b'keep')
        self.assertEqual((folder / '009.jpg').read_bytes(), original)
        self.assertEqual(list(folder.parent.iterdir()), [folder])

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg required')
    def test_force_protects_explicit_and_historical_frame_inputs(self):
        folder, options = self.frame_folder()
        scene = {'id': 'intro', 'audio_policy': 'silent', 'duration_seconds': .6,
                 'visuals': [{'path': options['output'] + '/009.jpg'}]}
        manifest = {'output': {'width': 96, 'height': 64, 'fps': 10}, 'scenes': [scene]}
        edit = self.project.root / 'edit/main.json'
        atomic_json(edit, manifest)
        with self.assertRaises(NTFError) as error:
            extract_frames(self.project, fps=5, force=True, **options)
        self.assertEqual(error.exception.code, 'output_input_collision')
        edit.unlink()
        compose_project(self.project, manifest)
        self.assertTrue(check_project(self.project.root, portable=True)['verification']['passed'])
        with self.assertRaises(NTFError) as error:
            extract_frames(self.project, fps=5, force=True, **options)
        self.assertEqual(error.exception.code, 'output_input_collision')
        self.assertTrue((folder / '009.jpg').exists())
        self.assertTrue(check_project(self.project.root, portable=True)['verification']['passed'])

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg required')
    def test_force_cleanup_failure_reports_retained_files_after_success(self):
        folder, options = self.frame_folder()
        unlink = Path.unlink

        def cleanup_error(path, *args, **kwargs):
            if path.parent.name == 'contents' and path.name == '000.jpg':
                (path.parent / 'late.txt').write_bytes(b'keep')
                raise PermissionError('busy')
            return unlink(path, *args, **kwargs)

        with patch.object(Path, 'unlink', cleanup_error):
            result = extract_frames(self.project, fps=5, force=True, **options)
        self.assertEqual(result['frames'], 5)
        self.assertEqual(len(list(folder.glob('*.jpg'))), 5)
        cleanup = result['cleanup']
        self.assertTrue(cleanup['issues'])
        backup = self.project.path(cleanup['backup'])
        self.assertTrue((backup / '000.jpg').is_file())
        self.assertEqual((backup / 'late.txt').read_bytes(), b'keep')

    def test_frames_need_exactly_one_source(self):
        with self.assertRaises(NTFError) as error:
            extract_frames(self.project, output='animation/film/media/x')
        self.assertEqual(error.exception.code, 'frames_parameters')

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg required')
    def test_timing_js_places_words_on_the_film_clock(self):
        audio = self.root / 'a.wav'
        ffmpeg('-f', 'lavfi', '-i', 'sine=frequency=300:duration=1.5', str(audio))
        asset = self.project.import_asset(audio, 'audio', 'b.audio')
        boundaries = self.project.root / 'assets/audio/b-boundaries.json'
        boundaries.write_text(json.dumps([{'type': 'WordBoundary', 'offset': 2_000_000, 'duration': 3_000_000, 'text': '这个'},
                                          {'type': 'WordBoundary', 'offset': 6_000_000, 'duration': 3_000_000, 'text': '问题'}],
                                         ensure_ascii=False), encoding='utf-8')
        state = json.loads((self.project.root / 'state.json').read_text())
        state['assets'][asset['id']]['metadata']['boundaries_path'] = 'assets/audio/b-boundaries.json'
        (self.project.root / 'state.json').write_text(json.dumps(state, ensure_ascii=False))
        self.project.put_storyboard({'schema_version': 1, 'planned_total_seconds': 6, 'scenes': [
            {'id': 'a', 'narration': '', 'planned_window': {'start': 0, 'end': 3}},
            {'id': 'b', 'narration': '这个问题', 'narration_start_seconds': .5, 'planned_window': {'start': 3, 'end': 6}}]})
        from notetofilm_cli.project import Project
        result = export_timing_js(Project(self.project.root), 'animation/film/timing.js')
        self.assertEqual((result['scenes'], result['words'], result['scenes_without_words']), (2, 2, []))
        text = (self.project.root / 'animation/film/timing.js').read_text(encoding='utf-8')
        timeline = json.loads(re.search(r'export const TL = (\{.*\});', text).group(1))
        b = timeline['scenes'][1]
        self.assertEqual((b['start'], b['voice']), (3.0, 3.5))
        self.assertEqual(b['words'], [['这个', 3.7], ['问题', 4.1]])
        self.assertIsNone(timeline['scenes'][0]['voice'])
        self.assertIn('export function W(id, word, n = 1)', text)
        self.assertIn('export function P(id, phrase, n = 1)', text)
        with self.assertRaises(NTFError):
            export_timing_js(Project(self.project.root), 'animation/film/timing.txt')

    def test_timing_js_needs_applied_windows(self):
        self.project.put_storyboard({'schema_version': 1, 'scenes': [{'id': 'a', 'narration': ''}]})
        with self.assertRaises(NTFError) as error:
            export_timing_js(self.project, 'animation/film/timing.js')
        self.assertEqual(error.exception.code, 'timing_windows_missing')

    def test_starter_ships_clip_and_transition_modules(self):
        clips = (STARTER / 'clips.js').read_text(encoding='utf-8')
        for name in ('export function clipLibrary', 'export function view', 'export function drawFrame',
                     'export function overlay', 'export function shotAt'):
            self.assertIn(name, clips)
        self.assertIn('frame.time', clips)
        transitions = (STARTER / 'transitions.js').read_text(encoding='utf-8')
        for name in ('export const across', 'export async function whipPan', 'export async function pushThrough',
                     'export async function wipeBy'):
            self.assertIn(name, transitions)
        page = (STARTER / 'hybrid.html').read_text(encoding='utf-8')
        self.assertIn("import { start } from './hybrid.js'", page)
        self.assertIn('window.render = ', (STARTER / 'hybrid.js').read_text(encoding='utf-8'))
        sample = (STARTER / 'film-timing.js').read_text(encoding='utf-8')
        self.assertIn('export function W(', sample)
        from notetofilm_cli.timing import _TIMING_JS_HELPERS
        self.assertTrue(sample.endswith(_TIMING_JS_HELPERS), '骨架里的时间表示例要和 timing --js 导出的函数一致')

    def test_phrase_times_start_at_a_word(self):
        from notetofilm_cli.timing import _TIMING_JS_HELPERS
        module = ('export const TL = {"dur": 4, "scenes": [{"id": "a", "start": 0, "dur": 4, "voice": 0, "words": '
                  '[["功能", 0.2], ["齐全", 0.6], ["能", 1.0], ["用", 1.2], ["取件", 2.0], ["码", 2.4], ["120 个", 3.0]]}]};\n'
                  + _TIMING_JS_HELPERS)
        self.assertIn('joined.startsWith(want)', module)
        node = shutil.which('node')
        if not node:   # 没有 Node 时只核对导出的函数；装了 Node 的环境（含 CI）实际运行
            return
        script = self.root / 'timing.mjs'
        script.write_text(module + "\nconst r = [P('a', '能'), P('a', '取件码'), P('a', '120'), P('a', '能用')];\n"
                          "let missing = ''; try { P('a', '选表'); } catch (e) { missing = 'thrown'; }\n"
                          "console.log(JSON.stringify([...r, missing]));\n", encoding='utf-8')
        out = subprocess.run([node, str(script)], capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(out), [1.0, 2.0, 3.0, 1.0, 'thrown'])


if __name__ == '__main__':
    unittest.main()
