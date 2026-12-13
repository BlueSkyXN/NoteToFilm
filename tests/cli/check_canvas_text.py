"""用真实浏览器复查 Canvas 自身复制和裁切。单独运行，离线回归不启动浏览器。"""

from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'runtime'))
from notetofilm_local.project import init_project
from notetofilm_local.web_render import web_render


PAGE = """<!doctype html><style>body { margin: 0 }</style>
<canvas width="640" height="360"></canvas>
<script>
const canvas = document.querySelector('canvas'), ctx = canvas.getContext('2d');
window.DUR = 3;
window.render = t => {
  ctx.clearRect(0, 0, 640, 360);
  ctx.font = '24px sans-serif';
  ctx.fillText('Left', 20, 40);
  ctx.fillText('Right', 220, 40);
  if (t < 1) {
    // 扫描线只搬动左侧文字。原位重绘不应反复增加文字框。
    ctx.drawImage(canvas, 0, 0, 120, 60, 0, 100, 120, 60);
    for (let i = 0; i < 12; i++) ctx.drawImage(canvas, 0, 0);
  } else if (t < 2) {
    // 只缩小右侧文字，缩小后的副本应报 TINY。
    ctx.drawImage(canvas, 320, 60, -120, -60, 40, 120, 30, 15);
  } else {
    const buffer = document.createElement('canvas');
    buffer.getContext('2d').drawImage(canvas, 0, 0);
    ctx.drawImage(buffer, 0, 0, 120, 60, 10, 110, 120, 60);
  }
};
</script>"""


class CanvasTextTests(unittest.TestCase):
    def test_copy_tracks_only_text_inside_source_rectangle(self):
        with tempfile.TemporaryDirectory(prefix='ntf-canvas-') as temp:
            project = init_project(temp)
            (project.root / 'index.html').write_text(PAGE, encoding='utf-8')
            options = dict(scene_id='copy', width=640, height=360)
            preview = web_render(project, 'index.html', preview_times=[0, 1, 2], text_check=True, **options)
            self.assertTrue(preview['deterministic'])
            report = preview['text_check']
            self.assertEqual([r['text_boxes'] for r in report], [3, 3, 3])
            self.assertEqual([(i['type'], i['text']) for r in report for i in r['issues']], [('TINY', 'Right')])
            scan = web_render(project, 'index.html', text_scan=1, **options)
            self.assertEqual([(s['type'], s['text']) for s in scan['spans']], [('TINY', 'Right')])


if __name__ == '__main__':
    unittest.main()
