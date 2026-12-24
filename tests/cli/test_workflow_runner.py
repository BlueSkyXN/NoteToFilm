from __future__ import annotations

import copy
import contextlib
import io
import json
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from notetofilm_cli.cli import add_request, main
from notetofilm_cli.errors import NTFError
from notetofilm_cli.io import atomic_json, digest
from notetofilm_cli.project import init_project
from notetofilm_cli.project_check import check_project
from notetofilm_cli.runner import _claim, execute_action, run
from notetofilm_cli.workflow import action_request, make_plan, save_plan, status, validate_plan


class FakeAdapter:
    def __init__(self, mode="sync", count=1):
        self.mode, self.count = mode, count
        self.posts = self.polls = self.downloads = 0
        self.download_failures = 0
        self.routes = []

    def submit(self, request, project_root):
        self.posts += 1
        if self.mode == "unknown":
            raise NTFError("submission_unknown", "Connection ended after the request may have been accepted.")
        if self.mode == "async":
            return {"status": "submitted", "job": {"task_id": "test-job", "model": "opaque-test-model"}}
        return {"status": "succeeded", "items": []}

    def poll(self, job):
        self.polls += 1
        return {"status": "succeeded", "job": job, "items": []}

    def fetch(self, result, output_dir):
        self.downloads += 1
        if self.download_failures:
            self.download_failures -= 1
            raise NTFError("download_failed", "Temporary fixture download failure.")
        result = []
        for i in range(self.count):
            path = Path(output_dir) / f"candidate-{i}.png"
            path.write_bytes(f"fixture-{i}".encode())
            result.append({"path": str(path), "kind": "image"})
        return result


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = init_project(Path(self.temp.name) / "film", "Local test")
        self.probe = patch("notetofilm_cli.media.probe", side_effect=lambda path: {
            "path": str(Path(path).resolve()),
            "kind": "audio" if str(path).endswith(".wav") else "video" if str(path).endswith(".mp4") else "image",
            "duration_seconds": 2.0, "width": 640, "height": 360,
        })
        self.probe.start()
        self.addCleanup(self.probe.stop)

    def asset(self, name):
        path = self.project.root / "assets" / name
        path.write_bytes(name.encode())
        return self.project.register_file(path)

    def plan(self, kind="image", slot="s01.image"):
        value = {"actions": [{"id": "generate", "kind": kind, "needs": [],
                              "selection_slot": slot, "request": {"mode": "text_to_image", "prompt": "A test image"}}]}
        save_plan(self.project, value)
        return self.project.plan["actions"][0]

    def adapter_context(self, adapter):
        from contextlib import ExitStack
        stack = ExitStack()
        stack.enter_context(patch("notetofilm_cli.config.resolve_route", side_effect=lambda config, route, kind: {
            "id": "configured-company", "model": "opaque-test-model", "adapter": "fixture",
            "connection": {"base_url": (config or {}).get("base", "https://first.invalid")},
        }))
        stack.enter_context(patch("notetofilm_cli.capabilities.check_request"))
        def selected(route):
            adapter.routes.append(copy.deepcopy(route))
            return adapter
        stack.enter_context(patch("notetofilm_cli.adapters.get_adapter", side_effect=selected))
        self.addCleanup(stack.close)
        return stack

    def test_cycles_and_missing_dependencies_are_rejected(self):
        for needs, code in ((["a"], "dependency_cycle"), (["missing"], "unknown_dependency")):
            with self.assertRaises(NTFError) as error:
                validate_plan({"actions": [{"id": "a", "kind": "image", "needs": needs}]})
            self.assertEqual(error.exception.code, code)

    def test_multireference_order_and_external_path_rejection(self):
        first, second = self.asset("first.png"), self.asset("second.png")
        self.project.select("cast", [second["id"], first["id"]])
        result = self.project.resolve({"references": [{"selection": "cast", "role": "character"}]})
        self.assertEqual([r["asset_id"] for r in result["references"]], [second["id"], first["id"]])
        self.assertEqual(result["references"][0]["role"], "character")
        with self.assertRaises(NTFError) as error:
            self.project.resolve({"path": "../outside.png"})
        self.assertEqual(error.exception.code, "outside_project")

    def test_registered_reference_stays_project_relative_and_cannot_override_identity(self):
        asset = self.asset("portable.png")
        resolved = self.project.resolve({"asset_id": asset["id"]})
        self.assertEqual(resolved["path"], "assets/portable.png")
        self.assertNotIn("path", asset["metadata"])
        with self.assertRaises(NTFError):
            self.project.resolve({"asset_id": asset["id"], "path": "../other.png"})

    def test_standalone_render_is_complete_without_a_generation_plan(self):
        path = self.project.root / "renders" / "sample.mp4"
        path.write_bytes(b"fixture")
        with self.project.transaction() as state:
            state["renders"]["sample"] = {"video_path": "renders/sample.mp4"}
        self.assertTrue(status(self.project)["complete"])

    def test_run_before_plan_names_the_missing_step(self):
        self.project.put_storyboard({"scenes": [{"id": "s01", "narration": "Saved but not planned",
                                                 "visual_prompt": "A test frame"}]})
        with self.assertRaises(NTFError) as error:
            run(self.project, kind="audio")
        self.assertEqual(error.exception.code, "plan_missing")
        self.assertIn("ntf plan", str(error.exception))
        save_plan(self.project, make_plan(self.project))
        self.assertEqual(run(self.project, kind="video")["executed"], [])   # planned: nothing of this kind to run

    def test_project_restored_without_empty_directories_can_import_and_edit(self):
        # Source archives do not retain empty assets/images or views directories.
        (self.project.root / "assets/images").rmdir()
        (self.project.root / "views").rmdir()
        external = Path(self.temp.name) / "source.png"
        external.write_bytes(b"fixture")
        imported = self.project.import_asset(external)
        self.assertTrue(self.project.path(imported["path"]).is_file())
        self.project.put_storyboard({"scenes": [{"id": "s1", "narration": "Restored project"}]})
        self.assertTrue((self.project.root / "views/storyboard.md").is_file())

    def test_reordered_storyboard_has_continuous_display_numbers_and_stable_ids(self):
        scenes = [{"id":"07","title":"First","narration":"One"},
                  {"id":"10","title":"Second","narration":"Two"}]
        self.project.put_storyboard({"scenes":scenes})
        view = (self.project.root/'views/storyboard.md').read_text(encoding='utf-8')
        self.assertIn('## 01 · First', view)
        self.assertIn('## 02 · Second', view)
        self.assertEqual([s['id'] for s in self.project.storyboard['scenes']], ['07','10'])

    def test_text_overlay_changes_only_invalidate_composition(self):
        scenes = [{"id":"s01","narration":"Test speech","visual_type":"video",
                   "video_mode":"text_to_video","visual_prompt":"Static fixture scene",
                   "text_overlays":[{"text":"Before","start_seconds":0,"end_seconds":1}]}]
        self.project.put_storyboard({"scenes":scenes})
        plan = make_plan(self.project)
        save_plan(self.project,plan)
        self.project.select('s01.audio', [self.asset('fixture-voice.wav')['id']])
        self.project.select('s01.video', [self.asset('fixture-picture.mp4')['id']])
        before = {a['id']:digest(action_request(self.project,a)) for a in plan['actions']}
        scenes[0]['text_overlays'][0]['text']='After'
        self.project.put_storyboard({"scenes":scenes})
        after = {a['id']:digest(action_request(self.project,a)) for a in plan['actions']}
        self.assertEqual(before['s01.audio'],after['s01.audio'])
        self.assertEqual(before['s01.video'],after['s01.video'])
        self.assertNotEqual(before['film.compose'],after['film.compose'])

    def test_editing_narration_invalidates_audio_and_compose_only(self):
        board = {"scenes": [{"id": "s01", "narration": "Original speech", "visual_type": "video",
                             "video_mode": "text_to_video", "video_prompt": "Slow camera move"}]}
        self.project.put_storyboard(board)
        save_plan(self.project, make_plan(self.project))
        for kind, suffix in (("audio", "wav"), ("video", "mp4")):
            asset = self.asset("existing." + suffix)
            self.project.select("s01." + kind, asset["id"])
        with self.project.transaction() as state:
            for action in self.project.plan["actions"]:
                state["actions"][action["id"]].update({"status": "complete", "fingerprint": digest(action_request(self.project, action, state))})
        self.assertTrue(status(self.project)["complete"])
        board["scenes"][0]["narration"] = "Changed speech"
        self.project.put_storyboard(board)
        current = {r["id"]: r for r in status(self.project)["actions"]}
        self.assertEqual(current["s01.video"]["status"], "complete")
        self.assertEqual(current["s01.audio"]["status"], "inputs_changed")
        self.assertEqual(current["film.compose"]["status"], "inputs_changed")
        video = next(a for a in self.project.plan["actions"] if a["id"] == "s01.video")
        self.assertNotIn("s01.audio", video["needs"])

    def test_sync_completion_is_not_regenerated_on_resume(self):
        self.plan()
        adapter = FakeAdapter()
        with self.adapter_context(adapter):
            self.assertTrue(run(self.project)["complete"])
            self.assertTrue(run(self.project)["complete"])
        self.assertEqual(adapter.posts, 1)
        self.assertEqual(adapter.downloads, 1)

    def test_async_resume_uses_persisted_route_and_never_posts_twice(self):
        self.plan()
        adapter = FakeAdapter("async")
        with self.adapter_context(adapter):
            initial = run(self.project, {"base": "https://first.invalid"})
            self.assertEqual(initial["actions"][0]["status"], "submitted")
            self.assertTrue(run(self.project, {"base": "https://changed.invalid"})["complete"])
        self.assertEqual(adapter.posts, 1)
        self.assertEqual(adapter.polls, 1)
        self.assertEqual(adapter.routes[-1]["connection"]["base_url"], "https://first.invalid")

    def test_failed_download_can_resume_without_regeneration(self):
        self.plan()
        adapter = FakeAdapter()
        adapter.download_failures = 1
        with self.adapter_context(adapter):
            result = run(self.project)
            self.assertEqual(result["actions"][0]["status"], "waiting_download")
            self.assertTrue(run(self.project)["complete"])
        self.assertEqual((adapter.posts, adapter.downloads), (1, 2))

    def test_poll_only_rejects_inconsistent_download_snapshots_without_posting(self):
        self.plan()
        adapter = FakeAdapter()
        adapter.download_failures = 1
        with self.adapter_context(adapter):
            tid = run(self.project)["executed"][0]["attempt"]
            folder = self.project.root / "work" / tid
            request, route = folder / "request.json", folder / "route.json"
            old_request, old_route = request.read_bytes(), route.read_bytes()
            state = self.project.state
            for change in ("prompt", "fingerprint", "route", "action", "response"):
                with self.subTest(change=change):
                    broken = copy.deepcopy(state)
                    attempt = broken["attempts"][tid]
                    if change == "prompt":
                        atomic_json(request, {**json.loads(old_request), "prompt": "changed"})
                    elif change == "fingerprint":
                        attempt.pop("fingerprint")
                    elif change == "route":
                        route.unlink()
                    elif change == "action":
                        attempt["action_id"] = "other"
                    else:
                        attempt["response_path"] = "work/other/response.json"
                    atomic_json(self.project.root / "state.json", broken)
                    issues = check_project(self.project.root)["issues"]
                    self.assertIn("resume_snapshot", {issue["code"] for issue in issues})
                    result = run(self.project, action_id="generate", poll_only=True)
                    self.assertEqual(result["executed"][0]["error"]["code"], "resume_snapshot")
                    self.assertEqual(result["new_actions_started"], 0)
                    self.assertEqual(self.project.state, broken)
                    self.assertEqual((adapter.posts, adapter.downloads), (1, 1))
                    request.write_bytes(old_request)
                    route.write_bytes(old_route)
            atomic_json(self.project.root / "state.json", state)
            result = run(self.project, poll_only=True)
            self.assertTrue(result["complete"])
            self.assertEqual((adapter.posts, adapter.downloads), (1, 2))

    def test_generate_after_replan_resumes_outside_plan_without_changing_selection(self):
        root = self.project.root
        self.project.put_storyboard({"scenes": [{"id": "intro", "audio_policy": "silent", "visual_prompt": "intro"}]})
        config, request = root / "cfg.json", root / "extra.json"
        atomic_json(config, {"routes": {}, "connections": {}})
        atomic_json(request, {"action_id": "extra", "kind": "image", "mode": "text_to_image",
                              "prompt": "extra", "scene_id": "old", "selection_slot": "intro.image"})

        def cli(command, *args):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(main([command, str(root), *map(str, args)]), 0)
            return json.loads(out.getvalue())

        adapter = FakeAdapter("async")
        with self.adapter_context(adapter):
            tid = cli("generate", "--request", request, "--config", config)["executed"][0]["attempt"]
            self.assertEqual(cli("impact", "--storyboard")["removed"], ["extra"])
            plan = cli("plan")
            self.assertEqual(plan["removed"], ["extra"])
            row, = plan["resumable"]
            self.assertEqual((row["id"], row["attempt"], row["in_plan"]), ("extra", tid, False))
            self.assertEqual(cli("ready")["resumable"], [row])
            self.assertNotIn("extra", {a["id"] for a in plan["actions"]})
            self.assertEqual(cli("run", "--kind", "video", "--poll-only")["executed"], [])
            self.assertRaisesRegex(NTFError, "Unknown action", run, self.project, action_id="extra")
            self.assertEqual(run(self.project, submit_only=True, kind="video")["executed"], [])
            saved = self.project.plan
            result = cli("run", "--poll-only", "--action", "extra", "--scene", "old")
            self.assertEqual(result["new_actions_started"], 0)
            self.assertEqual(result["executed"][0]["attempt"], tid)
            self.assertIn(result["executed"][0]["outputs"][0], self.project.state["assets"])
            self.assertNotIn("intro.image", result["selection"])
            self.assertEqual(self.project.plan, saved)
            self.assertEqual(cli("ready")["resumable"], [])
            self.assertEqual((adapter.posts, adapter.polls, adapter.downloads), (1, 1, 1))

    def test_batch_recovers_detached_download_with_empty_plan(self):
        self.plan()
        adapter = FakeAdapter()
        adapter.download_failures = 1
        with self.adapter_context(adapter):
            tid = run(self.project)["executed"][0]["attempt"]
            save_plan(self.project, {"actions": []})
            self.assertEqual(run(self.project)["executed"], [])
            result = run(self.project, kind="image", poll_only=True)
            self.assertEqual(result["executed"][0]["attempt"], tid)
            self.assertEqual(result["resumable"], [])
            self.assertEqual((adapter.posts, adapter.downloads), (1, 2))

    def test_missing_download_refetches_existing_response(self):
        self.plan()
        adapter = FakeAdapter()
        with self.adapter_context(adapter):
            run(self.project)
            asset = next(iter(self.project.state["assets"].values()))
            self.project.path(asset["path"]).unlink()
            self.assertTrue(run(self.project)["complete"])
        self.assertEqual((adapter.posts, adapter.downloads), (1, 2))

    def test_unknown_submission_needs_deliberate_retry(self):
        self.plan()
        adapter = FakeAdapter("unknown")
        with self.adapter_context(adapter):
            self.assertEqual(run(self.project)["actions"][0]["status"], "unknown")
            run(self.project)
            self.assertEqual(adapter.posts, 1)
            run(self.project, action_id="generate", retry=True)
        self.assertEqual(adapter.posts, 2)
        self.assertEqual(len(self.project.state["attempts"]), 2)

    def test_old_selection_is_cleared_when_regeneration_has_multiple_candidates(self):
        self.plan()
        adapter = FakeAdapter()
        with self.adapter_context(adapter):
            run(self.project)
            self.assertIn("s01.image", self.project.state["selection"])
            adapter.count = 2
            result = run(self.project, action_id="generate", force=True)
        self.assertNotIn("s01.image", self.project.state["selection"])
        self.assertEqual(result["actions"][0]["needs_selection"], "s01.image")
        self.assertEqual(len(result["actions"][0]["outputs"]), 2)

    def test_live_owner_is_not_claimed_even_in_same_process(self):
        action = self.plan()
        request = action_request(self.project, action)
        first, _ = _claim(self.project, action, request)
        with self.assertRaises(NTFError) as error:
            _claim(self.project, action, request)
        self.assertEqual(error.exception.code, "action_busy")
        self.assertEqual(len(self.project.state["attempts"]), 1)

    def test_orphan_running_submission_is_saved_as_unknown(self):
        action = self.plan()
        request = action_request(self.project, action)
        first, _ = _claim(self.project, action, request)
        with self.project.transaction() as state:
            state["attempts"][first["id"]]["owner_pid"] = None
        with self.assertRaises(NTFError):
            _claim(self.project, action, request)
        self.assertEqual(self.project.state["actions"]["generate"]["status"], "unknown")

    def test_concurrent_asset_registration_keeps_all_records(self):
        paths = []
        for i in range(12):
            path = self.project.root / "assets" / f"parallel-{i}.png"
            path.write_bytes(str(i).encode())
            paths.append(path)
        with ThreadPoolExecutor(max_workers=4) as pool:
            registered = list(pool.map(self.project.register_file, paths))
        self.assertEqual(len(self.project.state["assets"]), 12)
        self.assertEqual(len({r["id"] for r in registered}), 12)

    def test_standalone_request_appends_instead_of_replacing_plan(self):
        self.plan()
        aid = add_request(self.project, {"kind": "video", "mode": "text_to_video", "prompt": "A movement"})
        self.assertEqual(len(self.project.plan["actions"]), 2)
        self.assertNotEqual(aid, "generate")
        with self.assertRaises(NTFError):
            add_request(self.project, {"kind": "image", "action_id": "generate", "prompt": "duplicate"})

    def test_invalid_replacement_preserves_failed_request_and_retry_requirement(self):
        request = {"kind": "image", "action_id": "cover", "prompt": "old"}
        aid = add_request(self.project, request)
        with self.adapter_context(FakeAdapter()), patch("notetofilm_cli.capabilities.check_request",
                                                       side_effect=NTFError("unsupported_parameter", "size")):
            result = run(self.project, {}, action_id=aid)
        self.assertEqual(result["executed"][0]["status"], "failed")
        original = self.project.plan, self.project.state
        for change, code in [({"needs": ["missing"]}, "unknown_dependency"),
                             ({"needs": [aid]}, "dependency_cycle"),
                             ({"selection_slot": "bad slot"}, "invalid_id"),
                             ({"kind": "video"}, "action_exists")]:
            with self.subTest(change=change), self.assertRaises(NTFError) as error:
                add_request(self.project, {**request, "prompt": "new", **change})
            self.assertEqual(error.exception.code, code)
            self.assertEqual((self.project.plan, self.project.state), original)
        with patch("notetofilm_cli.runner.execute_action") as execute:
            self.assertEqual(run(self.project, {})["executed"], [])
            execute.assert_not_called()

        def fail_state(path, data):
            if path.name == "state.json":
                raise OSError("state write failed")
            atomic_json(path, data)

        with patch("notetofilm_cli.workflow.atomic_json", side_effect=fail_state), self.assertRaises(OSError):
            add_request(self.project, {**request, "prompt": "new"})
        self.assertEqual((self.project.plan, self.project.state), original)

    def test_unknown_submission_or_audio_cannot_be_replaced_as_an_image(self):
        for kind in ("audio", "image"):
            aid = add_request(self.project, {"kind": kind, "action_id": kind})
            with self.project.transaction() as state:
                state["attempts"][aid] = {"id": aid, "action_id": aid, "kind": kind, "status": "failed"}
                state["actions"][aid].update(status="failed", attempts=[aid])
            before = self.project.plan, self.project.state
            with self.assertRaises(NTFError) as error:
                add_request(self.project, {"kind": "image", "action_id": aid})
            self.assertEqual(error.exception.code, "action_exists")
            self.assertEqual((self.project.plan, self.project.state), before)

    def test_generate_checks_config_connections_and_wait_before_enqueuing(self):
        root = self.project.root
        request, valid, invalid = (root / name for name in ("request.json", "valid.json", "invalid.json"))
        atomic_json(valid, {"routes": {}, "connections": {}})
        atomic_json(invalid, {})
        original = {"kind": "image", "action_id": "cover", "prompt": "old"}
        add_request(self.project, original)
        with self.adapter_context(FakeAdapter()), patch("notetofilm_cli.capabilities.check_request",
                                                       side_effect=NTFError("unsupported_parameter", "size")):
            run(self.project, {}, action_id="cover")
        before = self.project.plan, self.project.state
        cases = [(["--config", str(invalid)], "config_invalid"),
                 (["--config", str(valid), "--connections-file", str(invalid)], "connections_format"),
                 *[(["--config", str(valid), "--wait-seconds", wait], "wait_seconds")
                   for wait in ("-1", "nan", "inf")]]
        with patch("notetofilm_cli.runner.execute_action", return_value={"status": "blocked"}) as execute:
            for aid in ("cover", "brand-new"):
                atomic_json(request, {**original, "action_id": aid, "prompt": "new"})
                for args, code in cases:
                    err = io.StringIO()
                    with self.subTest(aid=aid, args=args), contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                        self.assertEqual(main(["generate", str(root), "--request", str(request), *args]), 2)
                        self.assertEqual(json.loads(err.getvalue())["error"]["code"], code)
                        self.assertEqual((self.project.plan, self.project.state), before)
            self.assertEqual(run(self.project, {})["executed"], [])
            execute.assert_not_called()

    def test_save_plan_rolls_back_on_state_write_failure(self):
        workflow = self.project.root / "workflow.json"
        workflow.write_text(json.dumps(self.project.plan), encoding="utf-8")
        state = self.project.state

        def fail_state(path, data):
            if path.name == "state.json":
                raise OSError("state write failed")
            atomic_json(path, data)

        for present in (True, False):
            if not present:
                workflow.unlink()
            old = workflow.read_bytes() if present else None
            with patch("notetofilm_cli.workflow.atomic_json", side_effect=fail_state), self.assertRaises(OSError):
                save_plan(self.project, {"actions": [{"id": "cover", "kind": "image"}]})
            self.assertEqual(workflow.read_bytes() if workflow.exists() else None, old)
            self.assertEqual(self.project.state, state)

    def test_concurrent_request_additions_keep_both_actions(self):
        def add(aid):
            return add_request(self.project, {"kind": "image", "action_id": aid, "prompt": aid})
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = set(pool.map(add, [f"cover{i}" for i in range(8)]))
        self.assertEqual({a["id"] for a in self.project.plan["actions"]}, ids)
        self.assertEqual(set(self.project.state["actions"]), ids)

    def test_request_stopped_by_local_checks_can_be_sent_again_under_its_id(self):
        aid = add_request(self.project, {"kind": "image", "action_id": "g.cover", "prompt": "cover", "output": {"size": "1920x1080"}})
        with self.project.transaction() as state:
            state["attempts"]["attempt_local"] = {"id": "attempt_local", "action_id": aid, "status": "failed",
                                                   "submission_started": False, "outputs": []}
            state["actions"][aid].update({"status": "failed", "attempts": ["attempt_local"],
                                          "error": {"code": "unsupported_parameter", "message": "size"}})
        add_request(self.project, {"kind": "image", "action_id": aid, "prompt": "cover", "output": {"size": "2048x1152"}})
        action = next(a for a in self.project.plan["actions"] if a["id"] == aid)
        self.assertEqual(action["request"]["output"]["size"], "2048x1152")
        record = self.project.state["actions"][aid]
        self.assertEqual((record["status"], "error" in record, record["attempts"]), ("pending", False, ["attempt_local"]))
        with self.project.transaction() as state:
            state["attempts"]["attempt_local"]["submission_started"] = True
            state["actions"][aid]["status"] = "failed"
        with self.assertRaises(NTFError) as error:
            add_request(self.project, {"kind": "image", "action_id": aid, "prompt": "again"})
        self.assertEqual(error.exception.code, "action_exists")


if __name__ == "__main__":
    unittest.main()
