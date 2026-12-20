"""按内容和设计时刻审片。用可定位、可消失的色块核对源帧与放大图。"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from PIL import Image, ImageDraw

from notetofilm_cli.changes import difference, ranked_changes, scan_changes
from notetofilm_cli.errors import NTFError
from notetofilm_cli.inspection import inspect_media
from notetofilm_cli.media import probe
from notetofilm_cli.review_frames import video_frames
from notetofilm_cli.sheet import contact_sheet

ROOT = Path(__file__).resolve().parents[2]


def movie(path, source, *args):
    subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-f', 'lavfi', '-i', source, *args,
                    '-c:v', 'libx264', '-crf', '0', '-pix_fmt', 'yuv420p', str(path)],
                   capture_output=True, check=True, timeout=30)
    return path


def frames(report):
    return [f for sheet in report['sheets'] for f in sheet['frames']]


def contains(box, x, y):
    left, top, width, height = box
    return 0 <= left <= x <= left + width <= 1.000001 and 0 <= top <= y <= top + height <= 1.000001


class BlockChanges(unittest.TestCase):
    def test_subthreshold_steps_accumulate_against_an_earlier_frame(self):
        window = mock.Mock(source='fixture', info={}, start=0, end=1)
        window.samples.return_value = list(range(5))
        window.seconds.side_effect = lambda i: i / 5
        images = []
        for i in range(5):
            frame = Image.new('RGB', (160, 96), (128, 128, 128))
            ImageDraw.Draw(frame).rectangle((32, 32, 47, 47), fill=(128 + i*4,) * 3)
            images.append((i, frame))
        with mock.patch('notetofilm_cli.changes.video_frames', return_value=images):
            summary, pairs = scan_changes(window, 5, {})
        self.assertEqual(summary['detected_pairs'], 1)
        self.assertEqual((pairs[0]['before_frame'], pairs[0]['after_frame']), (0, 3))

    def test_weak_line_and_color_change_with_equal_luma(self):
        gray = Image.new('RGB', (160, 96), (128, 128, 128))
        line = gray.copy()
        ImageDraw.Draw(line).line((32, 32, 47, 32), fill=(144, 144, 144))
        found = difference(gray, line)
        self.assertEqual(found['strong_pixel_share'], 0)
        self.assertTrue(contains(found['regions'][0], 40/160, 32/96))
        red = Image.new('RGB', gray.size, 'red')
        green = red.copy()
        ImageDraw.Draw(green).rectangle((79, 20, 83, 24), fill=(0, 130, 0))
        self.assertEqual(red.convert('L').getpixel((80, 20)), green.convert('L').getpixel((80, 20)))
        self.assertGreater(difference(red, green)['strong_pixel_share'], 0)

    def test_stripes_grid_crossing_and_partial_tiles(self):
        a = Image.new('RGB', (177, 101), 'white')
        for y in range(0, a.height, 16):
            ImageDraw.Draw(a).rectangle((0, y, 176, y + 7), fill='black')
        b = a.copy()
        for xy in [(30, 30, 33, 33), (173, 97, 176, 100)]:
            ImageDraw.Draw(b).rectangle(xy, fill='red')
        result = difference(a, b)
        self.assertEqual(len(result['regions']), 2)
        for point in [(32/177, 32/101), (176/177, 100/101)]:
            self.assertTrue(any(contains(box, *point) for box in result['regions']))
        self.assertIsNone(difference(a, a))
        self.assertEqual(difference(a, Image.new('RGB', a.size, 'blue'))['regions'], [])

    def test_ranking_distributes_across_time_and_preserves_small_changes(self):
        large = dict(before_seconds=0, after_seconds=.2, changed_tile_share=.7, strong_pixel_share=.6, regions=[])
        small = dict(before_seconds=.2, after_seconds=.3, changed_tile_share=.01, strong_pixel_share=.004,
                     regions=[[.1, .3, .12, .2]])
        late = {**small, 'before_seconds': 4, 'after_seconds': 4.1}
        self.assertEqual(ranked_changes([large, small, late], 2, local=True)[:2], [small, late])
        self.assertEqual(ranked_changes([large, small, late], 1)[0], large)


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg required')
class ReviewChanges(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='ntf-review-changes-')
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.clip = movie(self.root / 'flash.mp4', 'color=c=black:s=320x180:r=10:d=2',
                          '-vf', "drawbox=x=80:y=48:w=16:h=16:c=white:t=fill:enable='between(n,5,9)'")
        self.timeline = self.json('timeline', {'duration_seconds': 2, 'scenes': [
            {'id': 'a', 'start_seconds': 0, 'end_seconds': .5},
            {'id': 'b', 'start_seconds': .5, 'end_seconds': 2}],
            'subtitles': [{'start_seconds': .5, 'end_seconds': 1, 'text': '标记出现'}]})

    def json(self, name, data):
        path = self.root / (name + '.json')
        path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        return path

    def cli(self, *args, error=None):
        proc = subprocess.run([sys.executable, str(ROOT / 'scripts/ntf.py'), *map(str, args)],
                              capture_output=True, text=True, timeout=60)
        if error:
            self.assertEqual(proc.returncode, 2, proc.stderr)
            self.assertEqual(json.loads(proc.stderr)['error']['code'], error)
        else:
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return json.loads(proc.stdout)

    def test_changes_time_window_appearance_disappearance_and_scan_are_independent(self):
        raw = self.cli('inspect', self.clip, '--changes', '--scan', '--timeline', self.timeline, '--fps', 10)
        self.assertIn('low_motion', raw['scan'])
        self.assertIsNone(raw['verification']['passed'])
        scan = raw['changes']
        self.assertEqual((scan['sampled_frames'], scan['detected_pairs'], scan['omitted_pairs']), (20, 2, 0))
        self.assertEqual([(i['before_seconds'], i['after_seconds']) for i in scan['items']], [(.4, .5), (.9, 1)])
        self.assertEqual(scan['items'][0]['scene_ids'], ['a', 'b'])
        self.assertTrue(contains(scan['items'][0]['regions'][0], 88/320, 56/180))
        with_output = inspect_media(self.clip, changes=True, change_fps=10, start=.5, end=1,
                                    output=self.root / 'inspect')
        self.assertEqual(with_output['changes']['items'], [])
        saved = json.loads((self.root / 'inspect/inspection.json').read_text())
        self.assertEqual(saved['changes'], with_output['changes'])
        self.assertNotIn('changes', inspect_media(self.clip))

    def test_detail_position_and_color_match_the_exact_same_crop(self):
        dest = self.root / 'details'
        report = self.cli('sheet', self.clip, '--output', dest, '--changes', '--timeline', self.timeline,
                          '--fps', 10, '--budget', 6, '--cell-width', 320)
        views = frames(report)
        self.assertEqual([f['time_seconds'] for f in views], [0, .4, .5, .9, 1., 1.9])
        self.assertEqual(views[2]['subtitle'], '标记出现')
        self.assertEqual(views[2]['scene_ids'], ['b'])
        self.assertIn('C1', views[2]['reasons'])
        self.assertEqual(report['selected_frames'], 6)
        self.assertEqual(len(report['detail_sheets']), 1)
        detail = report['detail_sheets'][0]
        self.assertEqual([r['frame_times'] for r in detail['rows']], [[.4, .5], [.9, 1.]])
        with Image.open(detail['path']) as image:
            # 两行的同一裁区由黑变白再变黑。
            for row in range(2):
                y = 6 + 26 + 96 + row * (192 + 26 + 6)
                values = [image.getpixel((6 + col * 326 + 160, y))[0] for col in (1, 2)]
                self.assertEqual([v > 200 for v in values], [bool(row), not row])
        saved = json.loads((dest / 'sheet.json').read_text())
        self.assertEqual(saved['detail_sheets'], report['detail_sheets'])
        self.assertFalse(any(p.is_dir() for p in dest.iterdir()))
        self.cli('sheet', self.clip, '--changes', '--output', dest, error='output_exists')

    def test_one_frame_flash_shares_a_row_without_losing_the_middle_state(self):
        video = movie(self.root / 'blink.mp4', 'color=black:s=320x180:r=10:d=2',
                      '-vf', "drawbox=x=80:y=48:w=16:h=16:c=white:t=fill:enable='eq(n,5)'")
        report = contact_sheet(video, changes=True, fps=10, output=self.root / 'blink')
        self.assertEqual(report['changes']['omitted_regions'], 0)
        page, = report['detail_sheets']
        row, = page['rows']
        self.assertEqual(row['ids'], ['C1', 'C2'])
        self.assertEqual(row['frame_times'], [.4, .5, .6])
        with Image.open(page['path']) as image:
            self.assertEqual([image.getpixel((6 + col * 326 + 160, 128))[0] > 200 for col in (1, 2, 3)],
                             [False, True, False])
            self.assertGreater(image.getpixel((6 + 88, 32 + 6 + 56))[0], 200)

    def test_event_overview_shows_the_target_frame_not_the_later_state(self):
        events = self.json('blink-event', {'events': [
            {'time': {'scene': 'b', 'offset': .4}, 'crop': [.175, .1333, .2, .3556]}]})
        result = contact_sheet(self.clip, output=self.root / 'states', timeline=self.timeline, events=events)
        page, = result['detail_sheets']
        self.assertEqual(page['rows'][0]['frame_times'], [.6, .9, 1.1])
        with Image.open(page['path']) as image:
            # 目标在 0.9 秒仍可见，后一帧已消失。黄框内的全景和 At 一致。
            self.assertGreater(image.getpixel((6 + 88, 32 + 6 + 56))[0], 200)
            self.assertGreater(image.getpixel((6 + 2 * 326 + 160, 128))[0], 200)
            self.assertLess(image.getpixel((6 + 3 * 326 + 160, 128))[0], 20)

    def test_same_frame_budget_covers_four_brief_events_between_whole_seconds(self):
        intervals = [(35, 41), (110, 116), (167, 172), (228, 234)]
        filters = [f"drawbox=x={70 + i*135}:y={80 + 95*(i%2)}:w=32:h=32:color=0xe95325:t=fill:"
                   f"enable='between(n,{a},{b})'" for i, (a, b) in enumerate(intervals)]
        video = movie(self.root / 'short-actions.mp4', 'color=c=0x273450:s=640x360:d=12:r=30',
                      '-vf', ','.join(filters))
        fixed = contact_sheet(video, output=self.root / 'fixed', fps=1)
        adaptive = contact_sheet(video, output=self.root / 'adaptive', adaptive=True, budget=12)
        self.assertEqual(len(frames(fixed)), 12)
        self.assertLessEqual(len(frames(adaptive)), 12)
        for i, (start, end) in enumerate(intervals):
            self.assertFalse(any(start <= f['time_seconds'] * 30 <= end for f in frames(fixed)))
            cell = next(n for n, f in enumerate(frames(adaptive)) if start <= f['frame_index'] <= end)
            with Image.open(adaptive['sheets'][0]['path']) as sheet:
                x = 4 + cell % 4 * 324 + (86 + i*135)//2
                y = 26 + cell // 4 * 206 + (96 + 95*(i%2))//2
                self.assertGreater(sheet.getpixel((x, y))[0], 155)

    def test_many_candidates_and_sparse_source_frames_decode_in_order(self):
        # 线性拼接超百个 eq 的 select 表达式在部分 FFmpeg 版本上会超出解析深度。
        clip = movie(self.root / 'longer.mp4', 'color=black:s=96x54:r=30:d=36',
                     '-vf', "drawbox=x=8:y=8:w=16:h=16:c=white:t=fill:enable='gte(n,540)'")
        result = inspect_media(clip, changes=True)
        self.assertEqual(result['changes']['sampled_frames'], 217)
        self.assertEqual([p['after_seconds'] for p in result['changes']['items']], [18.0])
        for ids in (list(range(0, 900, 2)) + list(range(903, 1053)),
                    list(range(2, 712, 1)) + [995, 1027]):
            decoded = [(i, frame.getpixel((16, 16))[0] > 200) for i, frame in video_frames(clip, probe(clip), ids)]
            self.assertEqual(decoded, [(i, i >= 540) for i in ids])

    def test_even_if_nothing_happens_events_keep_exact_frames_and_locations(self):
        events = self.json('events', {'events': [
            {'time': .01, 'subject': '不在窗口内'},
            {'time': 1.55, 'subject': '应当有字', 'type': 'appear', 'expected': '出现标记', 'crop': [.1, .1, .2, .3]},
            {'time': 1.55, 'subject': '同一时点核对另一项'}]})
        report = self.cli('sheet', self.clip, '--output', self.root / 'result', '--events', events,
                          '--start', 1.2, '--end', 1.8)
        self.assertEqual(report['mode'], 'events')
        self.assertIsNone(report['fps'])
        self.assertNotIn('changes', report)
        self.assertEqual([f['time_seconds'] for f in frames(report)], [1.3, 1.5, 1.7])
        self.assertEqual(frames(report)[1]['reasons'], ['E2', 'E3'])
        self.assertEqual(report['events'][0]['subject'], '应当有字')
        self.assertEqual(report['events'][0]['frame_times'], [1.3, 1.5, 1.7])
        self.assertEqual(report['events'][0]['time'], 1.55)
        self.assertEqual(report['detail_sheets'][0]['rows'][0]['frame_times'], [1.3, 1.5, 1.7])
        self.assertTrue(Path(report['detail_sheets'][0]['path']).is_file())
        self.assertEqual(report['events'][0]['id'], 'E2')
        self.assertNotIn('passed', report['events'][0])
        auto = contact_sheet(self.clip, output=self.root / 'both', events=events, adaptive=True, budget=7)
        self.assertLessEqual(auto['selected_frames'], 7)
        for event in auto['events']:
            self.assertTrue(set(event['frame_indices']).issubset({f['frame_index'] for f in frames(auto)}))
        dest = self.root / 'insufficient'
        self.cli('sheet', self.clip, '--events', events, '--budget', '2', '--output', dest, error='sheet_budget')
        self.assertFalse(dest.exists())

    def test_same_event_follows_a_scene_across_edits(self):
        anchor = {'scene': 'b', 'offset': .1}
        events = self.json('events', {'events': [
            {'time': .6}, {'time': anchor, 'expected': '白块可见', 'crop': [.2, .2, .2, .2]}]})
        before = self.cli('sheet', self.clip, '--timeline', self.timeline, '--events', events,
                          '--output', self.root / 'before')
        self.assertEqual([e['time'] for e in before['events']], [.6, .6])
        self.assertNotIn('anchor', before['events'][0])
        self.assertEqual(frames(before)[1]['reasons'], ['E1', 'E2'])
        # 前镜加长，后镜从转场开始计时，0.7 + 0.1 应落在第 8 帧。
        edited = self.json('edited', {'duration_seconds': 2, 'scenes': [
            {'id': 'a', 'start_seconds': 0, 'end_seconds': .9},
            {'id': 'b', 'start_seconds': .7, 'end_seconds': 2,
             'transition': {'type': 'fade', 'duration_seconds': .2}}]})
        after = self.cli('sheet', self.clip, '--timeline', edited, '--events', events, '--start', '.8',
                         '--adaptive', '--output', self.root / 'after')
        event, = after['events']
        self.assertEqual((event['id'], event['anchor'], event['time']), ('E2', anchor, .8))
        self.assertEqual(event['frame_indices'], [8, 8, 10])
        self.assertEqual(event['expected'], '白块可见')
        self.assertEqual(frames(after)[0]['scene_ids'], ['a', 'b'])
        self.assertEqual(after['detail_sheets'][0]['rows'][0]['frame_times'], event['frame_times'])
        saved = json.loads(Path(after['sheet_json']).read_text())
        self.assertEqual(saved['events'], after['events'])

    def test_scene_event_rejects_stale_or_ambiguous_times_before_writing(self):
        dest = self.root / 'not-written'
        for point in [{'scene': 'missing', 'offset': 0}, {'scene': 'a', 'offset': .5},
                      {'scene': 'a', 'offset': -.1}, {'scene': 'a'}, {'scene': [], 'offset': 0},
                      {'scene': 'b', 'offset': True}, {'scene': 'a', 'offset': float('inf')},
                      {'scene': 'b', 'offset': 0, 'time': 1}]:
            with self.subTest(point=point), self.assertRaises(NTFError) as exc:
                contact_sheet(self.clip, timeline=self.timeline, output=dest,
                              events=self.json('bad', {'events': [{'time': point}]}))
            self.assertEqual(exc.exception.code, 'sheet_events')
        events = self.json('events', {'events': [{'time': {'scene': 'b', 'offset': 0}}]})
        with self.assertRaisesRegex(NTFError, '--timeline'):
            contact_sheet(self.clip, output=dest, events=events)
        self.assertFalse(dest.exists())

    def test_scene_time_respects_window_bounds_between_display_frames(self):
        timeline = self.json('point-timeline', {'duration_seconds': 2, 'scenes': [
            {'id': 'a', 'start_seconds': .7, 'end_seconds': 2}]})
        events = self.json('inside', {'events': [
            {'time': {'scene': 'a', 'offset': .11}}, {'time': {'scene': 'a', 'offset': .18}}]})
        result = contact_sheet(self.clip, output=self.root / 'inside', timeline=timeline, events=events,
                               start=.81, end=.88)
        self.assertEqual([(e['id'], e['time']) for e in result['events']], [('E1', .81)])
        self.assertEqual(result['events'][0]['frame_times'], [.8, .8, .8])

    def test_scene_and_absolute_events_share_the_same_cut_window(self):
        # 按镜累加比直接换算帧号略晚或略早，剪点首帧都只属于后一个窗口。
        for first, second in [(2, 14), (1, 16)]:
            index = first + second
            cut = first / 24 + second / 24
            clip = movie(self.root / f'cut-{index}.mp4', 'color=black:s=160x90:r=24:d=1',
                         '-vf', f"drawbox=c=white:t=fill:enable='gte(n,{index})'")
            timeline = self.json('cuts', {'duration_seconds': 1, 'scenes': [
                {'id': 'a', 'start_seconds': 0, 'end_seconds': cut},
                {'id': 'b', 'start_seconds': cut, 'end_seconds': 1}]})
            events = self.json('points', {'events': [
                {'time': cut - .000001}, {'time': cut}, {'time': index / 24},
                {'time': {'scene': 'b', 'offset': 0}}]})
            with self.subTest(index=index, window='full'):
                full = contact_sheet(clip, output=self.root / f'full-{index}', timeline=timeline,
                                     events=events, changes=True, fps=24)
                for event in full['events'][1:]:
                    self.assertEqual(event['frame_indices'], [index - 6, index, index + 6])
                change, = full['changes']['items']
                self.assertEqual(change['scene_ids'], ['a', 'b'])
            with self.subTest(index=index, window='before'):
                before = contact_sheet(clip, output=self.root / f'before-{index}', timeline=timeline,
                                       events=events, changes=True, fps=24, end=cut)
                self.assertEqual([e['id'] for e in before['events']], ['E1'])
                self.assertEqual(frames(before)[-1]['frame_index'], index - 1)
                self.assertEqual(before['changes']['items'], [])
            with self.subTest(index=index, window='after'):
                after = contact_sheet(clip, output=self.root / f'after-{index}', timeline=timeline,
                                      events=events, start=cut)
                self.assertEqual([e['id'] for e in after['events']], ['E2', 'E3', 'E4'])
                self.assertEqual(frames(after)[0]['frame_index'], index)
                for event in after['events']:
                    self.assertEqual(event['frame_indices'][:2], [index, index])

    def test_first_frame_after_a_cut_has_only_the_new_scene_and_caption(self):
        split = .1 + .2
        rows = [{'id': 'old', 'start_seconds': 0, 'end_seconds': split},
                {'id': 'new', 'start_seconds': split, 'end_seconds': 2}]
        timeline = self.json('cut', {'duration_seconds': 2, 'scenes': rows,
                                     'subtitles': [{**s, 'text': s['id']} for s in rows]})
        events = self.json('first-frame', {'events': [{'time': {'scene': 'new', 'offset': 0}}]})
        result = contact_sheet(self.clip, output=self.root / 'cut', timeline=timeline, events=events)
        before, at, _ = frames(result)
        self.assertEqual((before['scene_ids'], before['subtitle']), (['old'], 'old'))
        self.assertEqual((at['time_seconds'], at['scene_ids'], at['subtitle']), (.3, ['new'], 'new'))

    def test_vfr_nonzero_pts_and_single_display_frame(self):
        clip = movie(self.root / 'vfr.mkv', 'testsrc2=s=160x90:r=10:d=1',
                     '-vf', r'setpts=PTS+2/TB+if(gte(N\,5)\,0.7/TB\,0)', '-fps_mode', 'vfr')
        events = self.json('events', {'events': [{'time': .8}, {'time': 1.2}]})
        result = contact_sheet(clip, output=self.root / 'vfr', events=events, changes=True,
                               start=.6, end=1.3, fps=10)
        self.assertEqual([f['time_seconds'] for f in frames(result)], [.4, 1.2])
        self.assertEqual(result['changes']['sampled_frames'], 2)
        self.assertEqual(result['events'][0]['frame_times'], [.4, .4, .4])
        self.assertEqual(result['events'][1]['frame_times'], [.4, 1.2, 1.2])
        alone = contact_sheet(clip, output=self.root / 'alone', adaptive=True, start=.61, end=1.17)
        self.assertEqual(alone['selected_frames'], 1)
        self.assertEqual(alone['changes']['items'], [])

        # 固定取样从窗口内第一个新显示帧开始，不能把终点顺延到停帧结束之后。
        fixed = contact_sheet(clip, output=self.root / 'fixed', start=.5, end=1.5, fps=10)
        self.assertEqual([f['time_seconds'] for f in frames(fixed)], [1.2, 1.3, 1.4])

        timeline = self.json('vfr-timeline', {'duration_seconds': 1.7, 'scenes': [
            {'id': 'slow', 'start_seconds': .4, 'end_seconds': 1.7}]})
        points = self.json('points', {'events': [
            {'time': {'scene': 'slow', 'offset': 0}},
            {'time': {'scene': 'slow', 'offset': .4}},
            {'time': {'scene': 'slow', 'offset': .8}}]})
        review = contact_sheet(clip, output=self.root / 'by-scene', timeline=timeline, events=points)
        self.assertEqual(review['media']['duration_seconds'], 1.7)
        self.assertEqual([e['time'] for e in review['events']], [.4, .8, 1.2])
        self.assertEqual([e['frame_times'][1] for e in review['events']], [.4, .4, 1.2])
        partial = contact_sheet(clip, output=self.root / 'partial', timeline=timeline, events=points, end=1)
        self.assertEqual([e['time'] for e in partial['events']], [.4, .8])
        changes = inspect_media(clip, changes=True, timeline=timeline, start=.4, end=1.3, change_fps=10)
        self.assertEqual(changes['changes']['sampled_frames'], 2)

    def test_reported_fractional_seconds_round_trip_to_the_same_frame(self):
        clip = movie(self.root / 'one.mp4', 'color=black:s=320x180:r=30:d=0.4',
                     '-vf', "drawbox=x=80:y=48:w=16:h=16:c=white:t=fill:enable='eq(n,1)'")
        flash, gone = self.cli('inspect', clip, '--changes', '--fps', 30)['changes']['items']
        t = flash['after_seconds']
        self.assertEqual(t, 1 / 30)
        crop = ','.join(map(str, flash['regions'][0]))
        board = self.cli('compare', clip, '--at', t, '--crop', crop, '--output', self.root / 'roundtrip')
        self.assertEqual(board['inputs'][0]['frame_times'], [t])
        events = self.json('roundtrip', {'events': [{'time': t}]})
        review = self.cli('sheet', clip, '--events', events, '--start', t, '--end', gone['after_seconds'],
                          '--output', self.root / 'one-event')
        self.assertEqual([f['frame_index'] for f in frames(review)], [1])

    def test_automatic_checks_retain_coverage_with_a_bounded_output(self):
        quiet = movie(self.root / 'still.mp4', 'color=blue:s=96x54:r=30:d=21')
        tl = self.json('long', {'duration_seconds': 21, 'scenes': [
            {'id': 'first', 'start_seconds': 0, 'end_seconds': 7}, {'id': 'next', 'start_seconds': 7, 'end_seconds': 21}]})
        result = contact_sheet(quiet, output=self.root / 'long', fps=30, changes=True, budget=10, timeline=tl)
        views = frames(result)
        self.assertEqual(result['changes']['sampled_frames'], 630)
        self.assertLessEqual(result['selected_frames'], 10)
        self.assertTrue(any('coverage' in f['reasons'] for f in views))
        self.assertTrue(any('scene' in f['reasons'] and f['time_seconds'] == 7 for f in views))
        self.assertEqual([views[0]['frame_index'], views[-1]['frame_index']], [0, 629])
        self.assertFalse(result['detail_sheets'])
        self.assertEqual(result['changes']['omitted_pairs'], 0)
        with mock.patch('notetofilm_cli.changes.MAX_SAMPLES', 20):
            with self.assertRaises(NTFError) as exc:
                contact_sheet(quiet, output=self.root / 'limit', adaptive=True)
            self.assertEqual(exc.exception.code, 'review_too_many_samples')
        self.assertFalse((self.root / 'limit').exists())

    def test_invalid_events_and_conflicting_options(self):
        dest = self.root / 'not-written'
        for event in [None, True, {}, {'time': 2}, {'time': -1}, {'time': False}, {'time': float('nan')},
                      {'time': .1, 'subject': {}}, {'time': 0, 'crop': [.1, .2, .3, True]},
                      {'time': .1, 'crop': [.5, .6, .6, .2]}, {'time': .1, 'crop': [1, 2]}]:
            with self.subTest(event=event), self.assertRaises(NTFError) as exc:
                contact_sheet(self.clip, output=dest, events=self.json('bad', {'events': [event]}))
            self.assertEqual(exc.exception.code, 'sheet_events')
        for options in ({'budget': 2}, {'changes': True, 'budget': 601}, {'adaptive': True, 'fps': 0},
                        {'events': 'some.json', 'fps': 4}, {'changes': True, 'cuts': True}):
            with self.subTest(options=options), self.assertRaises(NTFError) as exc:
                contact_sheet(self.clip, output=dest, **options)
            self.assertEqual(exc.exception.code, 'sheet_parameters')
        self.assertFalse(dest.exists())
        self.cli('inspect', self.clip, '--fps', 2, error='inspect_parameters')
        self.cli('inspect', self.clip, '--changes', '--fps', 'nan', error='review_parameters')
        self.cli('inspect', self.clip, '--changes', '--start', 1, '--end', 0, error='review_parameters')

    def test_missing_renderer_and_impossible_crop_report_actionable_errors(self):
        result = subprocess.run([sys.executable, '-B', '-S', str(ROOT / 'scripts/ntf.py'), 'inspect',
                                 str(self.clip), '--changes'], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stderr)['error']['code'], 'render_dependency_missing')
        tiny = self.json('tiny', {'events': [{'time': .6, 'crop': [0, 0, .0001, .2]}]})
        self.cli('sheet', self.clip, '--events', tiny, '--output', self.root / 'tiny', error='sheet_events')
        self.assertEqual(list((self.root / 'tiny').iterdir()), [])


if __name__ == '__main__':
    unittest.main()
