"""用可控帧号和声音时段验证异常定位，正常剪点、静态页和片头片尾用作对照。"""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from notetofilm_cli.cli import main
from notetofilm_cli.errors import NTFError
from notetofilm_cli.inspection import inspect_media
from notetofilm_cli.review_media import export_media
from test_review_media import ffmpeg


class AnomalyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name).resolve()
        cls.movie = cls.root / 'markers.mkv'
        # 前两处是单帧，第三处是局部三帧回退，随后换到持续的亮背景。
        drawing = ("drawbox=c=white:t=fill:enable='eq(n,17)',"
                   "drawbox=c=black:t=fill:enable='eq(n,31)',"
                   "drawbox=x=208:y=80:w=24:h=24:c=red:t=fill:enable='between(n,51,53)',"
                   "drawbox=c=0xDDDDDD:t=fill:enable='gte(n,75)',"
                   "drawbox=x=80:y=50:w=32:h=32:c=blue:t=fill:enable='eq(n,97)',setpts=PTS+2/TB")
        # 第一轨持续有声，第二轨有前导静音、100 ms 断音和片尾静音。
        audio = r'aevalsrc=if(between(t\,0.65\,0.75)+gte(t\,1.55)\,0\,0.4*sin(2*PI*400*t)):s=48000:d=1.8'
        ffmpeg('-f', 'lavfi', '-i', 'color=0x404040:s=320x180:r=60:d=2',
               '-f', 'lavfi', '-i', 'sine=frequency=330:duration=2:sample_rate=48000',
               '-f', 'lavfi', '-i', audio, '-map', '0:v', '-map', '1:a', '-map', '2:a',
               '-vf', drawing, '-filter:a:0', 'asetpts=PTS+2/TB', '-filter:a:1', 'asetpts=PTS+2.2/TB',
               '-fps_mode', 'passthrough', '-c:v', 'libx264', '-crf', '0', '-c:a', 'pcm_s16le', cls.movie)
        cls.timeline = cls.root / 'timeline.json'
        cls.timeline.write_text(json.dumps({'duration_seconds': 2, 'scenes': [
            {'id': 'a', 'start_seconds': 0, 'end_seconds': .88},
            {'id': 'b', 'start_seconds': .82, 'end_seconds': 2}]}))

    def test_detects_flash_return_and_luma_change_at_native_rate(self):
        result = inspect_media(self.movie, anomalies=True, timeline=self.timeline)
        report = result['anomalies']
        self.assertEqual(report['analyzed_frames'], 120)
        self.assertEqual(report['audio_stream_indices'], [1])
        self.assertEqual([e['kind'] for e in report['items']],
                         ['white_flash', 'black_flash', 'brief_return', 'brightness_jump', 'single_frame'])
        self.assertEqual([e['first_frame'] for e in report['items']], [17, 31, 51, 75, 97])
        event = report['items'][2]
        self.assertEqual(event['frame_count'], 3)
        self.assertEqual(event['scene_ids'], ['a', 'b'])
        self.assertAlmostEqual(event['start_seconds'], .85, delta=.001)
        self.assertAlmostEqual(event['end_seconds'], .90, delta=.001)
        self.assertTrue(event['regions'])
        self.assertIsNone(result['verification']['passed'])
        self.assertNotIn('scan', result)

    def test_second_track_gap_uses_picture_time_without_edge_silence(self):
        report = inspect_media(self.movie, anomalies=True, all_streams=True,
                               start=.8, end=1.1, timeline=self.timeline)['anomalies']
        gap, = [item for item in report['items'] if item['kind'] == 'audio_gap']
        self.assertEqual(gap['stream_index'], 2)
        self.assertAlmostEqual(gap['start_seconds'], .85, delta=.002)
        self.assertAlmostEqual(gap['end_seconds'], .95, delta=.002)
        self.assertEqual(gap['scene_ids'], ['a', 'b'])
        full = inspect_media(self.movie, anomalies=True, all_streams=True)['anomalies']
        self.assertEqual(full['counts']['audio_gap'], 1)

    def test_suggested_clip_can_be_rechecked_on_the_source_clock(self):
        report = inspect_media(self.movie, anomalies=True, start=1.617, end=1.63)['anomalies']
        event, = report['items']
        self.assertEqual(event['first_frame'], 97)
        out = self.root / 'review.mp4'
        cut = export_media(self.movie, out, start=event['review_start_seconds'], end=event['review_end_seconds'])
        # Matroska 的时钟刻度是 1 ms，跨版本写出的末包可能相差一刻度。
        self.assertAlmostEqual(report['duration_seconds'], 2, delta=.001001)
        self.assertEqual(cut['source_end_seconds'], report['duration_seconds'])
        self.assertAlmostEqual(cut['source_start_seconds'] + cut['duration_seconds'],
                               report['duration_seconds'], places=6)
        local, = [e for e in inspect_media(out, anomalies=True)['anomalies']['items'] if e['kind'] == 'single_frame']
        self.assertAlmostEqual(cut['source_start_seconds'] + local['start_seconds'], event['start_seconds'], places=5)

    def test_cli_combines_sampled_changes_with_native_anomalies(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            status = main(['inspect', str(self.movie), '--changes', '--fps', '2', '--anomalies',
                           '--start', '0', '--end', '.65', '--output', str(self.root / 'inspection')])
        self.assertEqual(status, 0)
        report = json.loads(out.getvalue())
        self.assertEqual(report['changes']['detected_pairs'], 0)
        self.assertEqual(report['anomalies']['counts'], {'white_flash': 1, 'black_flash': 1})
        self.assertEqual(report['anomalies']['items'][0]['review_start_seconds'], 0)
        persisted = json.loads((self.root / 'inspection/inspection.json').read_text())
        self.assertTrue(all(Path(frame['path']).is_file() for frame in persisted['previews']))
        self.assertEqual(persisted['anomalies'], report['anomalies'])
        with self.assertRaises(NTFError):
            inspect_media(self.movie, anomalies=True, change_fps=6)

    def test_static_page_and_persistent_colour_cut_do_not_count_as_reversals(self):
        path = self.root / 'pages.mp4'
        ffmpeg('-f', 'lavfi', '-i', 'color=c=red:s=160x90:r=30:d=2',
               '-vf', "drawbox=c=0x006600:t=fill:enable='gte(n,19)'", '-c:v', 'libx264', '-crf', '0', path)
        report = inspect_media(path, anomalies=True)['anomalies']
        self.assertEqual(report['items'], [])
        self.assertEqual(report['audio_stream_indices'], [])
        self.assertEqual(report['detected'], 0)

    def test_short_repeated_frames_inside_motion(self):
        path = self.root / 'hold.mp4'
        ffmpeg('-f', 'lavfi', '-i', 'testsrc2=s=160x90:r=30:d=2', '-vf',
               "select='not(between(n,16,21))',fps=30", '-c:v', 'libx264', '-crf', '0', path)
        report = inspect_media(path, anomalies=True)['anomalies']
        hold, = [e for e in report['items'] if e['kind'] == 'repeated_frames']
        self.assertEqual((hold['first_frame'], hold['frame_count']), (15, 7))

    def test_local_flash_against_continuous_motion(self):
        for enabled in (False, True):
            path = self.root / f'motion-{enabled}.mp4'
            filters = "drawbox=x=390:y=180:w=116:h=78:c=white:t=fill:enable='eq(n,75)'" if enabled else 'null'
            ffmpeg('-f', 'lavfi', '-i', 'testsrc2=s=640x360:r=30:d=4',
                   '-vf', filters, '-c:v', 'libx264', '-crf', '20', path)
            events = inspect_media(path, anomalies=True)['anomalies']['items']
            self.assertEqual([e['first_frame'] for e in events if e['kind'] == 'single_frame'],
                             [75] if enabled else [])
            if enabled:
                flash = next(e for e in events if e['kind'] == 'single_frame')
                self.assertTrue(any(x < .7 < x+w and y < .6 < y+h for x, y, w, h in flash['regions']))

    def test_many_flashes_are_counted_even_if_omitted(self):
        path = self.root / 'busy.mp4'
        ffmpeg('-f', 'lavfi', '-i', 'color=gray:s=80x48:r=60:d=6',
               '-vf', "drawbox=c=white:t=fill:enable='eq(mod(n,3),1)'", '-c:v', 'libx264', '-crf', '0', path)
        report = inspect_media(path, anomalies=True)['anomalies']
        self.assertEqual(len(report['items']), 100)
        self.assertEqual(report['counts']['white_flash'], 120)
        self.assertEqual(report['detected'] - report['omitted'], 100)
