"""真实浏览器检查镜头范例。和 check_canvas_text.py 一样单独运行。"""

from io import BytesIO
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[2]
STARTER = ROOT / '.agents/skills/notetofilm-compose/assets/code-animation'
sys.path.insert(0, str(ROOT / 'runtime'))
from notetofilm_cli.web_render import _Session, RENDER_AND_COLLECT, analyze_text


class ShotExamples(unittest.TestCase):
    def assert_same_picture(self, a, b):
        # 不同绘制批次在圆弧边缘有少量通道取整差异。仍逐像素检查，不能漏掉小灯或笔画的变化。
        for _, maximum in ImageChops.difference(a, b).getextrema():
            self.assertLessEqual(maximum, 2)

    def page(self, name='index.html', width=1280, height=720):
        session = _Session(SimpleNamespace(root=STARTER), STARTER / name,
                           dict(width=width, height=height, fps=30), None, text_check=True)
        self.addCleanup(session.close)
        return session, session.open()

    def test_label_follows_pixels_while_each_bar_grows(self):
        session, page = self.page()
        for start, y, color in [(42, 310, (17, 62, 61)), (78, 480, (196, 68, 37))]:
            for f in range(start + 1, start + 25):
                with self.subTest(frame=f):
                    boxes = session.evaluate(page, RENDER_AND_COLLECT, f / 30)
                    values = [box['text'] for box in boxes if box['text'].endswith('%')]
                    image = Image.open(BytesIO(page.screenshot())).convert('RGB')
                    pixels = sum(image.getpixel((x, y)) == color for x in range(image.width))
                    # 两柱共用 83% 画宽的量程。考虑边缘抗锯齿与读数四舍五入。
                    self.assertAlmostEqual(float(values[-1][:-1]), pixels / (image.width * .83) * 100, delta=.7)

    def test_replacing_data_changes_both_values_and_comparison(self):
        session, page = self.page(width=720, height=1280)
        for a, b, unit, digits, result in [
            (95, 82, '%', 0, '相差 13 个百分点'), (82, 95, '%', 0, '相差 13 个百分点'),
            (0, 0, '%', 0, '两者相同'), (-2.4, 1.3, '℃', 1, '相差 3.7℃'),
            (90, None, '%', 0, '未测'), (90, '  ', '%', 0, '未测'),
        ]:
            with self.subTest(a=a, b=b):
                page.evaluate("""async ([a, b, unit, decimals]) => {
                    const { comparison } = await import('./comparison.js');
                    const { BEATS } = await import('./timing.js');
                    window.render = comparison({
                      title:'两次抽样记录在相同条件下的读数对照', source:'示意', unit, decimals,
                      a:{label:'上次',value:a}, b:{label:'本次',value:b,missing:'未测'}
                    }, BEATS);
                }""", [a, b, unit, digits])
                for t in (5, 3.2, 5):
                    boxes = session.evaluate(page, RENDER_AND_COLLECT, t)
                    self.assertFalse(analyze_text(boxes, 720, 1280))
                    labels = [box['text'] for box in boxes]
                    if t == 5:
                        self.assertIn(result, labels)
                    if t < 4 or result == '未测':
                        self.assertFalse(any(s.startswith('相差') or s == '两者相同' for s in labels))
                    if result == '未测':
                        self.assertNotIn('0%', labels)
                if a == 0 or result == '未测':
                    image = Image.open(BytesIO(page.screenshot())).convert('RGB')
                    # 零值有空量程。缺测留白，避免把缺测的数量读成零。
                    self.assertEqual(image.getpixel((200, 840)), (226, 229, 218) if a == 0 else (247, 244, 235))

    def test_locator_waits_for_feedback_and_can_seek_back(self):
        session, page = self.page('locator.html')

        def frame(t, nominal=None):
            return Image.open(BytesIO(session.frame(page, t, nominal))).convert('RGB')

        before = frame(3.36)
        lit = frame(3.4)
        self.assertEqual(before.getpixel((915, 360)), (82, 101, 120))
        self.assertEqual(lit.getpixel((915, 360)), (221, 255, 255))
        self.assert_same_picture(lit, frame(3.395, 3.4))
        for region in [(640, 0, 1280, 290), (640, 430, 1280, 720)]:
            self.assert_same_picture(before.crop(region), lit.crop(region))
        frame(6.3)
        self.assert_same_picture(before, frame(3.36))

    def test_locator_guide_waits_for_light_and_keeps_the_number_in_place(self):
        session, page = self.page('locator-guide.html')

        def frame(t):
            return Image.open(BytesIO(session.frame(page, t))).convert('RGB')

        def check_fades(light, focus, line_y):
            # 读引导线中段和未选中 K15 铭牌空白处的红通道，避开文字和灯光。
            def levels(t):
                image = frame(t)
                return image.getpixel((350, line_y))[0], image.getpixel((780, 116))[0]

            line, bright = levels(light)
            _, dark = levels(light + .2)
            clear = levels(focus)
            with self.subTest(light=light):
                self.assertLess(dark, bright / 2)
                self.assertAlmostEqual(levels(light + .1)[1], (bright + dark) / 2, delta=2)
            with self.subTest(focus=focus):
                self.assertGreater(clear[0] - line, 100)
                self.assertEqual(clear[1], bright)
                # 推近前 0.38 秒一起淡出。检查中点和推近前最后一帧，避免突然消失。
                middle, last = levels(focus - .19), levels(focus - 1 / 30)
                for start, mid, end, restored in zip((line, dark), middle, last, clear):
                    self.assertAlmostEqual(mid, (start + restored) / 2, delta=2)
                    self.assertAlmostEqual(end, restored, delta=2)

        before = frame(3.36)
        # 灯和引导线要等到模拟反馈。只比这两处，避开机柜螺丝的抗锯齿边缘。
        click = frame(2.8)
        for region in [(640, 384, 872, 393), (904, 349, 926, 371)]:
            self.assert_same_picture(before.crop(region), click.crop(region))
        self.assertEqual(frame(3.4).getpixel((915, 360)), (221, 255, 255))
        self.assertEqual(frame(3.75).getpixel((845, 390)), (121, 239, 255))
        check_fades(3.4, 4.6, 390)
        question, answer = frame(5.6), frame(6.3)
        self.assert_same_picture(question.crop((118, 100, 355, 180)), answer.crop((118, 100, 355, 180)))
        self.assertIsNotNone(ImageChops.difference(question, answer).crop((64, 100, 116, 180)).getbbox())
        self.assert_same_picture(before, frame(3.36))

        # 只替换示例数据。两路仍要指向同一行，引导线和灯跟着新的点击时间走。
        cues = json.loads((STARTER / 'locator.json').read_text())
        page.route('**/locator.json', lambda route: route.fulfill(json=dict(cues, target='K16', click=3.2)))
        page.reload()
        page.wait_for_function('window.READY === true')
        self.assertEqual(frame(113 / 30).getpixel((915, 238)), (82, 101, 120))
        self.assertEqual(frame(114 / 30).getpixel((915, 238)), (221, 255, 255))
        changed = frame(4.2)
        self.assertEqual(changed.getpixel((915, 238)), (221, 255, 255))
        self.assertEqual(changed.getpixel((845, 268)), (121, 239, 255))
        self.assertNotEqual(changed.getpixel((845, 390)), (121, 239, 255))
        check_fades(3.8, 5.0, 268)

    def test_latch_only_signals_after_the_pin_seats(self):
        session, page = self.page('latch.html')

        def frame(index):
            return Image.open(BytesIO(session.frame(page, index / 30))).convert('RGB')

        # 3.4 秒槽口对齐，3.6 秒锁舌触底。看槽底和灯芯，不能只核对文案。
        aligned = frame(102)
        self.assertLess(aligned.getpixel((727, 416))[0], 50)
        before = frame(107)
        self.assertLess(before.getpixel((727, 416))[0], 50)
        self.assertLess(before.getpixel((1050, 390))[1], 150)
        for index in (108, 109):
            locked = frame(index)
            self.assertGreater(locked.getpixel((727, 416))[0], 220)
            self.assertGreater(locked.getpixel((1050, 390))[1], 170)
        self.assert_same_picture(aligned, frame(102))

        cue = json.loads((STARTER / 'latch.json').read_text())
        page.route('**/latch.json', lambda route: route.fulfill(json=dict(cue, depth=120)), times=1)
        page.reload()
        page.wait_for_function('window.READY === true')
        short = frame(108)
        self.assertLess(short.getpixel((659, 393))[0], 50)  # 槽口停在锁舌左边
        self.assertGreater(short.getpixel((727, 401))[2], 190)  # 锁舌下仍是模块表面
        self.assertEqual(short.getpixel((1050, 390)), before.getpixel((1050, 390)))

        page.route('**/latch.json', lambda route: route.fulfill(json=dict(cue, sectionOnly=True)))
        page.reload()
        page.wait_for_function('window.READY === true')
        self.assertLess(frame(107).getpixel((996, 383))[1], 150)
        self.assertGreater(frame(108).getpixel((996, 383))[1], 170)

    def test_letter_holds_across_both_cuts(self):
        session, page = self.page('letter.html')
        for t, x, y in ((2.6, 320, 346), (5.9, 940, 340)):
            with self.subTest(cut=t):
                frames = [Image.open(BytesIO(session.frame(page, tm))).convert('RGB')
                          for tm in (t - 1 / 30, t)]
                # 两景的背景不同，信封正面的邮戳与邮票应完全相同。
                self.assertNotEqual(frames[0].getpixel((40, 40)), frames[1].getpixel((40, 40)))
                region = (x - 95, y - 72, x + 140, y + 65)
                self.assert_same_picture(*[im.crop(region) for im in frames])


if __name__ == '__main__':
    unittest.main()
