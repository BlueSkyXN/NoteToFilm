"""在 Playwright 的 Chromium 中实测骨架页，核对重渲区间内外的实际像素。"""
from pathlib import Path
import shutil
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
STARTER = ROOT / ".agents/skills/notetofilm-compose/assets/code-animation"
sys.path.insert(0, str(ROOT / "runtime"))
from notetofilm_cli.errors import NTFError
from notetofilm_cli.media import probe
from notetofilm_cli.project import init_project
from notetofilm_cli.review_frames import video_frames
from notetofilm_cli.web_render import web_render


class ChromiumRender(unittest.TestCase):
    def test_starter_preview_scan_and_patch(self):
        with tempfile.TemporaryDirectory(prefix="ntf-chromium-") as tmp:
            project = init_project(tmp)
            folder = project.root / "animation/s01"
            shutil.copytree(STARTER, folder)

            def render(**kwargs):
                return web_render(project, "animation/s01", scene_id="s01", **kwargs)

            preview = render(preview_times=[1, 3.5], text_check=True)
            self.assertEqual(preview["browser"], "chromium", "请用当前 Python 安装 Playwright 配套的 Chromium。")
            self.assertTrue(preview["deterministic"])
            self.assertEqual([item["issues"] for item in preview["text_check"]], [[], []])
            scan = render(text_scan=.25)
            self.assertEqual((scan["samples"], scan["spans"]), (28, []))
            base = render()
            reused = render()
            self.assertEqual((reused["status"], reused["asset_id"]), ("reused", base["asset_id"]))
            old = project.state
            with self.assertRaises(NTFError) as error:
                render(fps=24, time_range="2-3")
            self.assertEqual(error.exception.code, "web_patch_base")
            self.assertEqual(project.state, old)

            # 只在临时副本上增加整段可见的色块。区间外的帧必须来自原片。
            with (folder / "index.html").open("a", encoding="utf-8") as page:
                page.write('<div style="position:fixed;top:0;left:0;width:48px;height:48px;background:#f0f"></div>')
            patched = render(time_range=["5-6", "0.01-0.02", "5.5-6.5"])
            self.assertEqual((patched["status"], patched["frames_rendered"]), ("patched", 46))
            self.assertEqual(patched["base_asset_id"], base["asset_id"])
            self.assertEqual(project.state["selection"]["web.s01"], patched["asset_id"])
            path = project.path(patched["path"])
            info = probe(path)
            self.assertEqual((info["width"], info["height"], info["fps"], info["has_audio"]), (1280, 720, 30, False))
            self.assertAlmostEqual(info["duration_seconds"], 7, places=3)
            indices = [0, 1, 149, 150, 194, 195, 209]
            marked = []
            for index, image in video_frames(path, info, indices):
                r, g, b = image.getpixel((24, 24))
                if r > 200 and g < 60 and b > 200:
                    marked.append(index)
            self.assertEqual(marked, [0, 150, 194])


if __name__ == "__main__":
    unittest.main()
