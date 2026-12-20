"""真实浏览器检查镜头范例。和 check_canvas_text.py 一样单独运行。"""

from io import BytesIO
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
