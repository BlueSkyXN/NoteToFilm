"""Real codec integration tests using explicitly synthetic, offline fixtures."""

import copy
import hashlib
import importlib.util
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PLUGIN / "runtime"))
from notetofilm_cli.compose import compose
from notetofilm_cli.errors import NTFError
from notetofilm_cli.media import probe, read_subtitles

spec = importlib.util.spec_from_file_location("media_fixture_recipe", PLUGIN / "examples/create_media_fixture.py")
recipe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recipe)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg and ffprobe required")
class MediaComposeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="ntf-media-tests-")
        cls.root = Path(cls.temp.name)
        recipe.create_fixture(cls.root, render=False)
        cls.manifest = json.loads((cls.root / "compose.json").read_text())
        from notetofilm_cli.text_overlay import render_support
        if not render_support()['ffmpeg_subtitles']:
            # The mixed-media tests exercise sound/timing and sidecar cues;
            # test_text_overlay verifies real Pillow burn pixels independently.
            cls.manifest['output']['subtitles_mode'] = 'sidecar'

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_probe_real_image_audio_and_video(self):
        self.assertEqual(probe(self.root / "assets/fixture-image.png")["kind"], "image")
        audio = probe(self.root / "assets/fixture-tone-a.wav")
        self.assertAlmostEqual(audio["duration_seconds"], 1.2, places=3)
        video = probe(self.root / "assets/fixture-video.mp4")
        self.assertTrue(video["has_audio"])
        self.assertEqual((video["width"], video["height"]), (640, 360))

    def test_actual_mixed_render_policies_subtitles_and_source_preservation(self):
        sources = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in (self.root / "assets").iterdir()}
        result = compose(self.root, self.manifest, self.root / "render-test")
        info = probe(result["video_path"])
        self.assertEqual(info["video_codec"], "h264")
        self.assertEqual(info["audio_codec"], "aac")
        self.assertAlmostEqual(info["duration_seconds"], 4.6, delta=0.05)
        subtitles = read_subtitles(result["subtitles_path"])
        self.assertAlmostEqual(subtitles[0]["start_seconds"], 0.2, places=3)
        self.assertAlmostEqual(subtitles[0]["end_seconds"], 1.4, places=3)
        timeline = json.loads(Path(result["timeline_path"]).read_text())
        self.assertEqual(timeline["status"], "rendered")
        self.assertAlmostEqual(timeline["scenes"][1]["visuals"][0]["hold_seconds"], 0.3, places=3)
        def rms(start, duration):
            data = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(start), "-i", result["video_path"],
                                   "-t", str(duration), "-vn", "-ac", "1", "-ar", "48000", "-f", "s16le", "-"],
                                  check=True, capture_output=True).stdout
            samples = struct.unpack("<" + "h" * (len(data) // 2), data)
            return (sum(s * s for s in samples) / len(samples)) ** 0.5
        self.assertGreater(rms(0.4, 0.3), 500)  # independent fixture narration
        self.assertGreater(rms(1.5, 0.3), 200)  # native video sound
        self.assertGreater(rms(2.8, 0.3), 500)  # mixed sound
        self.assertLess(rms(4.0, 0.3), 5)       # native sound explicitly muted
        for path, digest in sources.items():
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)

    def test_missing_explicit_hold_and_narration_truncation_rejected(self):
        manifest = copy.deepcopy(self.manifest)
        manifest["scenes"][1]["visuals"][0].pop("hold")
        with self.assertRaises(NTFError) as failure:
            compose(self.root, manifest, self.root / "no-hold", render=False)
        self.assertEqual(failure.exception.code, "visual_too_short")
        manifest = copy.deepcopy(self.manifest)
        manifest["scenes"][0]["duration_seconds"] = 0.5
        with self.assertRaises(NTFError) as failure:
            compose(self.root, manifest, self.root / "truncated", render=False)
        self.assertEqual(failure.exception.code, "narration_would_be_truncated")

    def test_short_silence_before_narration_native_and_mix_preserves_every_sample(self):
        manifest = copy.deepcopy(self.manifest)
        manifest["output"].update(fps=60, width=160, height=90)
        manifest["scenes"].insert(0, {"id": "short", "audio_policy": "silent", "duration_seconds": .05,
                                      "visuals": [{"path": "assets/fixture-image.png"}]})
        tracks = []
        result = compose(self.root, manifest, self.root / "cut-audio", stems=True, track_files=tracks)

        def pcm(path):
            return subprocess.check_output(["ffmpeg", "-v", "error", "-xerror", "-i", str(path), "-f", "s16le", "-"])

        self.assertEqual([p["audio"].suffix for p in tracks], [".flac"] * 5)
        parts = [pcm(p["audio"]) for p in tracks]
        self.assertEqual(parts[0], bytes(2400 * 4))  # 50 毫秒，比一个完整的 FLAC 块短。
        self.assertEqual(pcm(result["stems"][0]["path"]), b"".join(parts))

    def assert_video_clock(self, path, frames, rate):
        report = json.loads(subprocess.check_output([
            "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
            "packet=pts,dts:stream=time_base,start_time,duration,nb_frames", "-of", "json", str(path)]))
        stream, = report["streams"]
        tick = float(Fraction(stream["time_base"]))
        self.assertEqual(int(stream["nb_frames"]), frames)
        self.assertAlmostEqual(float(stream["start_time"]), 0, delta=tick)
        self.assertAlmostEqual(float(stream["duration"]), frames / rate, delta=2 * tick + 1e-6)
        packets = report["packets"]
        self.assertEqual(len(packets), frames)
        for i, pts in enumerate(sorted(p["pts"] for p in packets)):
            self.assertAlmostEqual(pts * tick, i / rate, delta=tick + 1e-7)
        for a, b in zip(packets, packets[1:]):
            self.assertAlmostEqual((b["dts"] - a["dts"]) * tick, 1 / rate, delta=tick + 1e-7)

    def test_single_frame_intro_preserves_picture_audio_and_embedded_subtitles(self):
        manifest = copy.deepcopy(self.manifest)
        manifest["output"].update(width=160, height=90, fps=15, audio_tracks="dual", subtitles_mode="embed")
        manifest["scenes"].insert(0, {"id": "intro", "duration_seconds": .05, "audio_policy": "silent",
                                      "visuals": [{"path": "assets/fixture-video.mp4"}]})
        dest = self.root / "short-intro"
        result = compose(self.root, manifest, dest, stems=True)
        self.assert_video_clock(result["video_path"], 70, 15)
        self.assertAlmostEqual(result["media"]["audio_duration_seconds"], 70 / 15, delta=.001)
        pcm = subprocess.check_output(["ffmpeg", "-v", "error", "-i", result["stems"][0]["path"],
                                       "-f", "s16le", "-"])
        self.assertEqual(len(pcm), 224000 * 4)
        self.assertEqual(pcm[:3200 * 4], bytes(3200 * 4))
        subtitle = subprocess.check_output(["ffmpeg", "-v", "error", "-i", result["video_path"],
                                            "-map", "0:s:0", "-f", "srt", "-"], text=True)
        self.assertIn("00:00:00,267 --> 00:00:01,467", subtitle)

    def test_short_cuts_preserve_decoded_frame_order_within_and_between_scenes(self):
        def pixels(path):
            return subprocess.check_output(["ffmpeg", "-v", "error", "-xerror", "-i", str(path),
                                            "-map", "0:v", "-fps_mode", "passthrough", "-threads", "1",
                                            "-f", "rawvideo", "-"])

        groups = [[2], [1, 8, 2, 6], [1], [9], [2]]
        for fps in ("30", "24000/1001"):
            rate = float(Fraction(fps))
            scenes = [{"id": f"s{i}", "audio_policy": "silent",
                       "visuals": [{"path": "assets/fixture-video.mp4" if n > 2 else "assets/fixture-image.png",
                                    "duration_seconds": n / rate} for n in group]}
                      for i, group in enumerate(groups)]
            manifest = {"output": {"width": 160, "height": 90, "fps": fps}, "scenes": scenes}
            dest = self.root / ("short-cuts-" + fps.replace("/", "-"))
            result = compose(self.root, manifest, dest)
            expected = bytearray()
            for i, group in enumerate(groups):
                folder = dest / f"segments/scene_{i:04d}"
                self.assert_video_clock(folder / "video.mov", sum(group), rate)
                for path in sorted(folder.glob("visual_*.mov")):
                    expected.extend(pixels(path))
            total = sum(map(sum, groups))
            self.assert_video_clock(result["video_path"], total, rate)
            self.assertEqual(len(expected), total * 160 * 90 * 3 // 2)
            self.assertEqual(hashlib.sha256(pixels(result["video_path"])).digest(), hashlib.sha256(expected).digest())

    def test_plan_only_real_timing_and_no_fake_subtitles(self):
        manifest = {"output": {"width": 160, "height": 90, "fps": 10}, "scenes": [{
            "id": "still", "visuals": [{"path": "assets/fixture-image.png"}], "audio_policy": "edge_tts",
            "audio": {"path": "assets/fixture-tone-a.wav"}}]}
        result = compose(self.root, manifest, self.root / "plan-test", render=False)
        self.assertIsNone(result["video_path"])
        self.assertIsNone(result["subtitles_path"])
        self.assertAlmostEqual(result["duration_seconds"], 1.2, places=3)

    def test_scene_can_turn_off_its_subtitles(self):
        manifest = copy.deepcopy(self.manifest)
        with_cues = [s for s in manifest["scenes"] if s.get("subtitles_path")]
        self.assertTrue(with_cues)
        baseline = compose(self.root, manifest, self.root / "subs-on", render=False)
        self.assertTrue(baseline["subtitles_path"])
        for scene in with_cues:
            scene["subtitles"] = False
        result = compose(self.root, manifest, self.root / "subs-off", render=False)
        self.assertIsNone(result["subtitles_path"])
        with_cues[0]["subtitles"] = "no"
        with self.assertRaises(NTFError) as failure:
            compose(self.root, manifest, self.root / "subs-bad", render=False)
        self.assertEqual(failure.exception.code, "compose_invalid")
        # Selected narration subtitles are not attached to a scene that turned them off.
        from notetofilm_cli.runner import _prepare_manifest
        prepared = _prepare_manifest(None, {"scenes": [
            {"id": "a", "audio": {"subtitles_path": "x.srt"}, "subtitles": False},
            {"id": "b", "audio": {"subtitles_path": "y.srt"}}]})
        self.assertNotIn("subtitles_path", prepared["scenes"][0])
        self.assertEqual(prepared["scenes"][1]["subtitles_path"], "y.srt")

    def test_project_escape_and_subtitle_overflow_rejected(self):
        manifest = copy.deepcopy(self.manifest)
        manifest["scenes"][0]["visuals"][0]["path"] = "/etc/passwd"
        with self.assertRaises(NTFError) as failure:
            compose(self.root, manifest, self.root / "outside", render=False)
        self.assertEqual(failure.exception.code, "path_outside_project")
        manifest = copy.deepcopy(self.manifest)
        manifest["scenes"][0]["subtitles_offset_seconds"] = 4
        with self.assertRaises(NTFError) as failure:
            compose(self.root, manifest, self.root / "bad-subtitle", render=False)
        self.assertEqual(failure.exception.code, "subtitle_out_of_range")


if __name__ == "__main__":
    unittest.main()
