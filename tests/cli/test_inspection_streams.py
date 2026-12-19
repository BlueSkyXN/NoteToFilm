"""用真实截断的 H.264 和双音轨素材核对解码、选轨和静音检测。"""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from notetofilm_cli.cli import main


class InspectionStreamTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def inspect(self, path, *options):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["inspect", str(path), *options])
        return code, json.loads(out.getvalue())

    def test_truncated_faststart_does_not_pass_decode(self):
        video = self.root / "clip.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=30:d=3",
                        "-c:v", "libx264", "-movflags", "+faststart", str(video)], check=True)
        self.assertEqual(self.inspect(video, "--decode", "--all-streams")[0], 0)
        original = video.read_bytes()
        video.write_bytes(original[:len(original) * 4 // 5])
        code, result = self.inspect(video, "--decode")
        self.assertEqual(code, 2)
        self.assertEqual(result["full_decode"], "failed")
        self.assertFalse(result["verification"]["passed"])
        self.assertEqual(result["decode_error"]["code"], "media_decode_failed")

    def test_default_stream_is_not_the_first_stream(self):
        video = self.root / "two.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=160x90:r=10:d=2",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                        "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=2",
                        "-map", "0:v", "-map", "1:a", "-map", "2:a",
                        "-disposition:a:0", "0", "-disposition:a:1", "default",
                        "-c:v", "libx264", "-c:a", "aac", str(video)], check=True)
        code, first = self.inspect(video, "--audio-check")
        self.assertEqual(code, 0)
        self.assertGreater(first["audio_levels_dbfs"]["mean_volume"], -40)
        code, report = self.inspect(video, "--decode", "--scan", "--all-streams")
        self.assertEqual(code, 0)  # 无电平要求时，静音只提供线索。
        self.assertEqual(report["decode_stream_indices"], [0, 1, 2])
        a, b = report["audio_streams"]
        self.assertFalse(a["default"])
        self.assertTrue(b["default"])
        self.assertEqual((b["index"], b["sample_rate"], b["channels"]), (2, 48000, 2))
        self.assertEqual(a["silence"], [])
        self.assertAlmostEqual(b["silence"][0]["end_seconds"], 2, places=2)
        code, report = self.inspect(video, "--audio-check", "--all-streams")
        self.assertEqual(code, 2)
        a, b = report["audio_streams"]
        self.assertEqual(a["audio_levels_dbfs"], first["audio_levels_dbfs"])
        self.assertLess(b["audio_levels_dbfs"]["mean_volume"], -80)
        failed = [c for c in report["verification"]["checks"] if not c["passed"]]
        self.assertEqual([(c["name"], c["stream_index"]) for c in failed], [("mean_volume_dbfs", 2)])
