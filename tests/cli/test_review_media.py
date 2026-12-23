"""用有非零起点、变帧率和多音轨的短片验证审片文件与原片时间的对应关系。"""
import base64
import contextlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import wave

from notetofilm_cli.cli import main
from notetofilm_cli.errors import NTFError
from notetofilm_cli.media import probe
from notetofilm_cli.review_frames import video_clock, video_times
from notetofilm_cli.review_media import export_media


def ffmpeg(*args):
    subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', *map(str, args)], check=True, timeout=30)


class ReviewMediaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name).resolve()
        cls.video = cls.root / 'delayed sound.mkv'
        ffmpeg('-f', 'lavfi', '-i', 'color=navy:s=160x90:r=20:d=2',
               '-f', 'lavfi', '-i', 'sine=frequency=600:sample_rate=48000:duration=1.4',
               '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=mono:d=2',
               '-map', '0:v', '-map', '1:a', '-map', '2:a',
               '-vf', "drawbox=color=white:t=fill:enable='eq(n,4)',setpts=PTS+3/TB",
               '-filter:a:0', 'asetpts=PTS+3.3/TB', '-filter:a:1', 'asetpts=PTS+3/TB',
               '-metadata', 'title=original title', '-c:v', 'libx264', '-crf', '0',
               '-fps_mode', 'passthrough', '-c:a', 'pcm_s16le', cls.video)
        cls.vfr = cls.root / 'vfr.mp4'
        ffmpeg('-f', 'lavfi', '-i', 'testsrc2=s=160x90:r=30:d=2',
               '-vf', "select='not(between(n,6,9)+eq(n,15))'", '-fps_mode', 'vfr', '-c:v', 'libx264', cls.vfr)

    def call(self, *args, success=True):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main(list(map(str, args)))
        self.assertEqual(status, 0 if success else 2, err.getvalue() or out.getvalue())
        return json.loads(out.getvalue()) if success else json.loads(err.getvalue())['error']

    def test_non_keyframe_partial_start_and_time_mapping(self):
        target = self.root / 'new directory' / 'cut.mp4'
        report = self.call('clip', self.video, '--start', .217, '--end', .643, '--output', target)
        self.assertEqual(report, json.loads(Path(str(target) + '.json').read_text()))
        self.assertEqual(report['source_start_seconds'], .217)
        self.assertEqual(report['frames']['first_frame'], 4)
        self.assertEqual(report['frames']['first_frame_seconds'], .2)
        self.assertAlmostEqual(report['duration_seconds'], .426, places=5)
        self.assertEqual(report['audio_stream_index'], 1)
        info = probe(target)
        times, _ = video_times(target, info)
        self.assertAlmostEqual(times[1], .033, places=5)
        raw = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', target, '-vf', 'scale=1:1,format=gray',
                                       '-fps_mode', 'passthrough', '-f', 'rawvideo', '-'])
        self.assertGreater(raw[0], 235)
        self.assertLess(max(raw[1:]), 80)
        self.assertNotIn(b'original title', target.read_bytes())
        pcm = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', target, '-vn', '-ar', '48000',
                                       '-ac', '1', '-f', 's16le', '-'])
        self.assertAlmostEqual(self.onset(pcm), .083, delta=.003)

    @staticmethod
    def onset(samples):
        data = memoryview(samples).cast('h')
        return next(i for i, value in enumerate(data) if abs(value) > 800) / 48000

    def test_audio_only_preserves_delay_and_silent_tail(self):
        for name, start, end in [('delay', .115, .73), ('tail', 1.5, 1.9), ('early', 0, .1)]:
            target = self.root / (name + '.wav')
            self.call('clip', self.video, '--audio-only', '--start', start, '--end', end, '--output', target)
            with wave.open(str(target)) as audio:
                self.assertAlmostEqual(audio.getnframes() / audio.getframerate(), end - start, places=4)
                pcm = audio.readframes(audio.getnframes())
                if name == 'delay':
                    self.assertAlmostEqual(self.onset(pcm), .185, delta=.001)
                elif name == 'early':
                    self.assertFalse(any(pcm))
                else:
                    self.assertTrue(any(pcm[:4800]))
                    self.assertFalse(any(pcm[-4800:]))
        followup = self.root / 'from-sound.m4a'
        self.call('clip', self.root / 'delay.wav', '--start', .12, '--end', .4, '--audio-only', '--output', followup)
        self.assertAlmostEqual(probe(followup)['duration_seconds'], .28, delta=.002)

    def test_selected_audio_and_muted_video(self):
        path = self.root / 'selected.wav'
        report = self.call('clip', self.video, '--audio-stream', 2, '--audio-only',
                           '--start', .6, '--end', 1.3, '--output', path)
        self.assertEqual(report['audio_stream_index'], 2)
        with wave.open(str(path)) as audio:
            self.assertFalse(any(audio.readframes(audio.getnframes())))
        muted = self.root / 'mute.mp4'
        self.call('clip', self.video, '--start', .3, '--end', .8, '--no-audio', '--output', muted)
        self.assertFalse(probe(muted)['has_audio'])

    def test_proxy_preserves_vfr_and_never_upscales(self):
        for path, width in ((self.vfr, 320), (self.video, 96)):
            target = self.root / f'proxy-{width}.mp4'
            report = self.call('proxy', path, '--width', width, '--output', target)
            self.assertEqual(report['width'], min(width, 160))
            self.assertEqual(report['height'], min(width, 160) * 9 // 16)
            self.assertEqual(probe(target)['has_audio'], path == self.video)
            src, _ = video_times(path, probe(path))
            out, _ = video_times(target, probe(target))
            self.assertEqual(len(src), len(out))
            self.assertLess(max(abs(a-b) for a, b in zip(src, out)), .000002)

    def test_one_partial_frame_inside_vfr_hold(self):
        target = self.root / 'one.mp4'
        data = self.call('clip', self.vfr, '--start', .21, '--end', .215, '--output', target)
        self.assertEqual(data['frames']['first_frame'], 5)
        self.assertEqual(data['frames']['frame_count'], 1)
        self.assertAlmostEqual(data['duration_seconds'], .005, places=5)

    def test_compare_uses_both_clocks_and_holds_the_slower_picture(self):
        from PIL import Image

        # 左侧在 0.2 秒变白一帧，右侧在 5/30 至 10/30 秒之间保持第 5 帧。
        target = self.root / 'pair'
        label = '画面 </script><script>坏标签</script>'
        result = self.call('compare', f'{self.video}@0.2', f'{self.vfr}@0.24', '--window', .05, .1,
                           '--crop', '0.25,0,0.5,1', '--label', label, '--label', '乙', '--output', target)
        report = json.loads(Path(result['compare_json']).read_text())
        self.assertEqual(report['steps'][report['anchor_step']], {'offset_seconds': 0, 'frames': [4, 5]})
        self.assertEqual([s['frames'] for s in report['steps']], [[3, 5], [4, 5], [5, 5], [5, 6]])
        self.assertEqual(report['inputs'][0]['frame_times'], [.15, .2, .25])
        self.assertEqual(report['inputs'][1]['frame_times'], [5/30, 10/30])
        page = Path(result['page']).read_text()
        self.assertNotIn(str(self.root), page)
        self.assertNotIn(label, page)
        data = json.JSONDecoder().raw_decode(page.split('const data = ', 1)[1])[0]
        self.assertEqual(data['inputs'][0]['label'], label)
        self.assertTrue(all(not m['audio'] for m in data['media']))
        colors = []
        for encoded in data['media'][0]['images']:
            with Image.open(io.BytesIO(base64.b64decode(encoded))) as frame:
                self.assertEqual(frame.size, (80, 90))
                colors.append(frame.getpixel((40, 45))[0])
        self.assertLess(max(colors[::2]), 20)
        self.assertGreater(colors[1], 235)

    def test_compare_clips_to_the_overlap_and_keeps_a_midframe_anchor(self):
        result = self.call('compare', f'{self.video}@0.025', f'{self.video}@1.925',
                           '--window', 1, 1, '--output', self.root / 'edges')
        self.assertEqual((result['start_offset_seconds'], result['end_offset_seconds']), (-.025, .075))
        steps = json.loads(Path(result['compare_json']).read_text())['steps']
        self.assertEqual([s['offset_seconds'] for s in steps], [-.025, 0, .025])
        self.assertEqual([s['frames'] for s in steps], [[0, 38], [0, 38], [1, 39]])

    def test_compare_rounding_near_zero_and_an_exclusive_frame_boundary(self):
        result = self.call('compare', f'{self.vfr}@{2/30}', f'{self.vfr}@{4/30}',
                           '--window', 2, 2/30, '--output', self.root / 'thirds')
        steps = json.loads(Path(result['compare_json']).read_text())['steps']
        self.assertEqual([s['frames'] for s in steps], [[0, 2], [1, 3], [2, 4], [3, 5]])

    def test_compare_clip_microsecond_rounding_does_not_split_one_change_in_two(self):
        cut = self.root / 'short.mp4'
        self.call('clip', self.vfr, '--start', .1, '--end', 1.2, '--output', cut)
        result = self.call('compare', f'{self.vfr}@0.7', f'{cut}@0.6',
                           '--window', .1, .1, '--output', self.root / 'shorter')
        steps = json.loads(Path(result['compare_json']).read_text())['steps']
        self.assertEqual(len(steps), 6)
        self.assertEqual(steps[result['anchor_step']]['offset_seconds'], 0)
        self.assertTrue(all(a - b == 3 for a, b in (s['frames'] for s in steps)))

    def test_compare_optional_sound_keeps_original_delay(self):
        result = self.call('compare', f'{self.vfr}@0.8', f'{self.video}@0.2', '--window', .1, .3,
                           '--with-audio', '--output', self.root / 'sound')
        self.assertEqual([track['audio_stream_index'] for track in result['inputs']], [None, 1])
        page = Path(result['page']).read_text()
        tracks = json.JSONDecoder().raw_decode(page.split('const data = ', 1)[1])[0]['media']
        self.assertIsNone(tracks[0]['audio'])
        with wave.open(io.BytesIO(base64.b64decode(tracks[1]['audio']))) as sound:
            self.assertEqual((sound.getnchannels(), sound.getframerate()), (2, 48000))
            self.assertEqual(sound.getnframes(), 19200)
            pcm = sound.readframes(sound.getnframes())
            self.assertAlmostEqual(self.onset(pcm) / 2, .2, delta=.002)

    def test_compare_rejects_incompatible_options_and_preserves_output(self):
        out = self.root / 'invalid'
        a, b = f'{self.video}@.2', f'{self.vfr}@.3'
        for args in [(a, b, '--with-audio'), (a, '--window', 0, 1), (a, self.vfr, '--window', 0, 1),
                     (a, b, '--window', -1, 1), (a, b, '--window', 0, 'nan'), (a, b, '--window', 1, 0),
                     (a, b, '--window', 1, 1, '--overlay'), (a, b, '--window', 1, 1, '--at', 1),
                     (a, b, '--window', 2, 11), (a, b, '--window', .2, .2, '--label', 'a'),
                     (a, f'{self.video}@2', '--window', .1, .1)]:
            with self.subTest(args=args):
                error = self.call('compare', *args, '--output', out, success=False)
                self.assertEqual(error['code'], 'compare_parameters')
        self.assertFalse(out.exists())
        out.mkdir()
        (out / 'index.html').write_text('prior')
        error = self.call('compare', a, b, '--window', 0, 1, '--output', out, success=False)
        self.assertEqual(error['code'], 'output_exists')
        self.assertEqual((out / 'index.html').read_text(), 'prior')

    def test_review_context_rounding_does_not_duplicate_the_first_frame(self):
        target = self.root / 'boundary.mp4'
        # 比 1/30 小几个浮点末位。时间映射仍从第 1 帧开始。
        report = export_media(self.vfr, target, start=16/30 - .5, end=16/30 + .5)
        self.assertEqual(report['frames']['first_frame'], 1)
        self.assertAlmostEqual(report['duration_seconds'], 1, places=5)
        self.assertLess(report['frames']['max_drift_seconds'], .000003)

    def test_millisecond_clock_checks_track_end_against_last_packet(self):
        data = {'streams': [{'time_base': '1/1000', 'start_pts': 2000}],
                'frames': [{'best_effort_timestamp': 2000}, {'best_effort_timestamp': 3983, 'pkt_duration': 16}]}
        info = {'video_stream_index': 0, 'duration_seconds': 4}
        with patch('notetofilm_cli.review_frames.run_media_command') as run:
            run.return_value.stderr = ''
            for end, expected in [('00:00:04.000000000', 2), ('00:00:04.300000000', 1.999), ('', 1.999)]:
                data['streams'][0]['tags'] = {'DURATION': end}
                run.return_value.stdout = json.dumps(data)
                times, duration, origin = video_clock(self.video, info, strict=True)
                self.assertEqual((times[-1], float(duration), origin), (1.983, expected, 2))

    def test_invalid_arguments_and_collisions_preserve_files(self):
        target = self.root / 'unused.mp4'
        for opt in (['--start', -1, '--end', 1], ['--start', 0, '--end', 'nan'],
                    ['--start', .3, '--end', .3], ['--start', 0, '--end', 4],
                    ['--start', 0, '--end', 1, '--width', 99],
                    ['--start', 0, '--end', 1, '--audio-stream', 0]):
            self.call('clip', self.video, *opt, '--output', target, success=False)
        self.assertFalse(target.exists())
        before = self.vfr.read_bytes()
        err = self.call('proxy', self.vfr, '--output', self.vfr, success=False)
        self.assertEqual(err['code'], 'output_input_collision')
        self.assertEqual(self.vfr.read_bytes(), before)
        err = self.call('clip', self.vfr, '--start', .2, '--end', .6, '--audio-only',
                        '--output', self.root / 'no-sound.m4a', success=False)
        self.assertEqual(err['code'], 'review_audio_stream')
        report = Path(str(target) + '.json')
        report.write_text('prior report')
        err = self.call('proxy', self.video, '--output', target, success=False)
        self.assertEqual(err['code'], 'output_exists')
        self.assertEqual(report.read_text(), 'prior report')
        self.assertFalse(target.exists())

    def test_failed_timing_check_publishes_nothing(self):
        target = self.root / 'failed.mp4'
        with patch('notetofilm_cli.review_media.video_clock', return_value=([0.0], 2, 0)):
            with self.assertRaises(NTFError) as problem:
                export_media(self.vfr, target, proxy=True)
        self.assertEqual(problem.exception.code, 'review_timing')
        self.assertFalse(target.exists())
        self.assertFalse(Path(str(target) + '.json').exists())
