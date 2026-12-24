"""Resumable execution of a finite local media plan."""

from __future__ import annotations

import copy
import math
import os
import time
import uuid
from contextlib import ExitStack
from pathlib import Path

from .errors import NTFError
from .io import atomic_json, digest, file_digest, now, process_alive, read_json
from .project import Project
from .workflow import action_request, refresh, require_current_settings, resumable_actions, resume_snapshot, stale_actions, status


def _attempt_path(project, attempt_id, name):
    return project.root / "work" / attempt_id / name


def _persist(project, action_id, attempt_id, **fields):
    with project.transaction() as state:
        attempt = state["attempts"][attempt_id]
        attempt.update(fields)
        attempt["updated_at"] = now()
        action = state["actions"][action_id]
        if action.get("current_attempt") == attempt_id:
            for key in ("status", "error", "outputs", "render"):
                if key in fields:
                    action[key] = fields[key]


def _claim(project, action, request, retry=False, force=False):
    fingerprint = digest(request)
    refusal = None
    with project.transaction() as state:
        record = state["actions"].setdefault(action["id"], {"status": "pending", "attempts": [], "outputs": []})
        current = state["attempts"].get(record.get("current_attempt"), {})
        if current.get("owner_pid") and process_alive(current["owner_pid"]):
            raise NTFError("action_busy", f"Another local process is handling {action['id']}.")
        same_input = current.get("fingerprint") == fingerprint
        pending_remote = (current.get("job") or current.get("response_path")) and current.get("status") not in ("failed", "complete")
        if pending_remote and not same_input and not (force or retry):
            raise NTFError("pending_old_input", "An earlier request is still pending with different inputs. Resume it or explicitly retry this action.")
        if not force and same_input and current:
            can_resume = current.get("job") and current.get("status") not in ("failed", "complete")
            can_fetch = current.get("response_path") and (record.get("status") == "missing_result" or current.get("status") == "waiting_download")
            if can_resume or can_fetch:
                current["owner_pid"] = os.getpid()
                record["status"] = "running"
                return copy.deepcopy(current), True
            if current.get("status") == "running":
                interrupted_status = "unknown" if action["kind"] in ("image", "video") else "interrupted"
                current["status"] = interrupted_status
                current["owner_pid"] = None
                record["status"] = interrupted_status
            if record.get("status") in ("failed", "unknown", "interrupted") and not retry:
                refusal = NTFError("retry_required", f"{action['id']} requires --retry to create a new attempt.")
        if record.get("status") == "complete" and not force:
            raise NTFError("already_complete", f"{action['id']} is already complete.")
        if refusal is None:
            attempt_id = "attempt_" + uuid.uuid4().hex[:16]
            attempt = {"id": attempt_id, "action_id": action["id"], "kind": action["kind"],
                       "status": "running", "fingerprint": fingerprint, "started_at": now(),
                       "owner_pid": os.getpid(), "outputs": []}
            if action["kind"] in ("image", "video"):
                attempt["submission_started"] = False
            atomic_json(_attempt_path(project, attempt_id, "request.json"), request)
            state["attempts"][attempt_id] = attempt
            record.update({"status": "running", "current_attempt": attempt_id, "error": None})
            record.setdefault("attempts", []).append(attempt_id)
    if refusal is not None:
        raise refusal
    return attempt, False


def _claim_resume(project, action):
    """在工程锁内重新核对轮询目标。此路径只领取已有尝试。"""
    aid = action["id"]
    with project.transaction() as state:
        record = state["actions"].get(aid, {})
        tid = record.get("current_attempt")
        attempt = state["attempts"].get(tid, {})
        if (not tid or tid != action.get("attempt", tid)
                or record.get("status") not in ("submitted", "waiting_download", "running")):
            raise NTFError("no_resumable_task", "当前尝试已变化，请用 ntf ready 核对可续取的动作。")
        if process_alive(attempt.get("owner_pid")):
            raise NTFError("action_busy", f"另一个本地进程正在处理 {aid}。")
        request, route = resume_snapshot(project.root, aid, tid, attempt)
        # 计划外或输入已变的任务只登记原结果，不覆盖新计划的采用位。
        original = {"id": aid, "kind": attempt["kind"]}
        planned = next((a for a in project.plan["actions"] if a["id"] == aid), None)
        if (planned and planned["kind"] == attempt["kind"] and aid not in stale_actions(project)
                and not record.get("blocked_reason") and record.get("current_fingerprint") == attempt["fingerprint"]
                and all(state["actions"][dep]["status"] == "complete" for dep in planned.get("needs", []))):
            original = planned
        attempt["owner_pid"] = os.getpid()
        record["status"] = "running"
        return original, copy.deepcopy(attempt), request, route


def _register_outputs(project, action, attempt, files, audio_info=None):
    output_ids, primary_ids = [], []
    for output in files:
        if output.get("kind") not in ("image", "video", "audio"):
            continue
        path = project.path(output["path"])
        relative = path.relative_to(project.root).as_posix()
        existing = next((a for a in project.state["assets"].values()
                         if a["path"] == relative and a.get("source", {}).get("attempt_id") == attempt["id"]), None)
        if existing:
            from .io import file_digest
            if path.is_file() and file_digest(path) == existing["sha256"]:
                output_ids.append(existing["id"])
                if output["kind"] == action["kind"]:
                    primary_ids.append(existing["id"])
                continue
        from .media import probe
        metadata = probe(path)
        if output.get("role"):
            metadata["role"] = output["role"]
        if audio_info and output["kind"] == "audio":
            for key in ("boundaries_path", "subtitles_path"):
                if audio_info.get(key):
                    metadata[key] = project.path(audio_info[key]).relative_to(project.root).as_posix()
            metadata["subtitle_status"] = audio_info.get("subtitle_status", "available" if audio_info.get("subtitles_path") else "unavailable")
        asset = project.register_file(path, output["kind"], {
            "type": "generation", "action_id": action["id"], "attempt_id": attempt["id"],
            "fingerprint": attempt["fingerprint"], "request_path": f"work/{attempt['id']}/request.json",
        }, metadata=metadata)
        output_ids.append(asset["id"])
        if output["kind"] == action["kind"]:
            primary_ids.append(asset["id"])
    if not primary_ids:
        raise NTFError("no_media", "The operation did not produce any actual image, video or audio file.")
    index = action.get("select_index")
    if index is not None and (not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(primary_ids)):
        raise NTFError("selection_index", "select_index is outside the returned primary candidate list.")
    with project.transaction() as state:
        record = state["actions"][action["id"]]
        state["attempts"][attempt["id"]].update({"status": "complete", "outputs": output_ids, "owner_pid": None, "finished_at": now()})
        if record.get("current_attempt") == attempt["id"]:
            record.update({"status": "complete", "outputs": output_ids, "fingerprint": attempt["fingerprint"], "error": None})
            slot = action.get("selection_slot")
            if slot and index is not None:
                state["selection"][slot] = primary_ids[index]
            elif slot and len(primary_ids) == 1:
                state["selection"][slot] = primary_ids[0]
            elif slot:
                state["selection"].pop(slot, None)
    return output_ids


def _prepare_manifest(project, manifest):
    if not isinstance(manifest, dict) or not isinstance(manifest.get("scenes"), list):
        raise NTFError("compose_invalid", "请在合成清单中提供 scenes 数组。")
    manifest = copy.deepcopy(manifest)
    for scene in manifest["scenes"]:
        if not isinstance(scene, dict):
            raise NTFError("compose_invalid", "scenes 中的每个镜头都需要是对象。")
        audio = scene.get("audio")
        if scene.get("subtitles") is False:
            continue
        if isinstance(audio, dict) and audio.get("subtitles_path") and not scene.get("subtitles_path"):
            scene["subtitles_path"] = audio["subtitles_path"]
    return manifest


def compose_project(project, manifest, render=True, attempt_id=None, stems=False, *, manifest_path=None,
                    reuse_from=None, keep_intermediates=False):
    from .compose import compose
    from .segments import Reuse, segment_index
    if keep_intermediates and not render:
        raise NTFError("compose_parameters", "预排不生成临时媒体，请去掉 --keep-intermediates。")
    if reuse_from is not None and not render:
        raise NTFError("compose_parameters", "预估复用请用 ntf diff PROJECT --from ID --manifest FILE。")
    reuse = Reuse(project, reuse_from) if reuse_from is not None else None
    rid = "r_" + uuid.uuid4().hex[:12]
    output_dir = project.path(f"renders/{rid}")
    resolved = project.resolve(manifest)
    resolved = _prepare_manifest(project, resolved)
    snapshot = {"project": project.document, "storyboard": project.storyboard,
                "selection": project.state["selection"], "manifest": resolved}
    if manifest_path is not None:
        source = Path(manifest_path).resolve()
        if source.is_relative_to(project.root):
            snapshot["manifest_path"] = source.relative_to(project.root).as_posix()
    output_dir.mkdir(parents=True)
    atomic_json(output_dir / "inputs.json", snapshot)
    track_files = []
    result = compose(project.root, resolved, output_dir, render=render, stems=stems, reuse=reuse,
                     track_files=track_files)
    normalized = {}
    for key, value in result.items():
        if key.endswith("_path") and value:
            normalized[key] = project.path(value).relative_to(project.root).as_posix()
        elif key == "stems":
            normalized[key] = [{**stem, "path": project.path(stem["path"]).relative_to(project.root).as_posix()}
                               for stem in value]
        else:
            normalized[key] = value
    normalized["id"] = rid
    normalized["created_at"] = now()
    if render and not normalized.get("video_path"):
        normalized["video_path"] = normalized.get("mp4_path")
    if render and (not normalized.get("video_path") or not project.path(normalized["video_path"]).is_file()):
        raise NTFError("render_missing", "Encoding finished without a complete video file.")
    timeline = read_json(output_dir / "timeline.json")
    files = [output_dir / "inputs.json", output_dir / "timeline.json"]
    files.extend(project.path(normalized[key]) for key in ("video_path", "subtitles_path", "native_subtitles_path")
                 if normalized.get(key))
    files.extend(project.path(stem["path"]) for stem in normalized.get("stems", []))
    normalized["artifact_sha256"] = {p.relative_to(project.root).as_posix(): file_digest(p) for p in files}
    subtitles = {project.path(s[key]) for s in timeline["scenes"]
                 for key in ("subtitles_path", "native_subtitles_path") if s.get(key)}
    normalized["subtitle_sha256"] = {p.relative_to(project.root).as_posix(): file_digest(p) for p in subtitles}
    undo = ExitStack()
    with project.transaction(on_failure=undo.close) as state:
        if render:
            normalized["segment_cache"] = segment_index(project, resolved, timeline, track_files, undo)
        state["renders"][rid] = normalized
    undo.pop_all()
    if render and not keep_intermediates:
        from .storage import finish_render
        normalized["cleanup"] = finish_render(output_dir, timeline, normalized)
    return normalized


def execute_action(project, action, config=None, retry=False, force=False, resume_only=False,
                   reuse_from=None, keep_intermediates=False):
    if resume_only:
        action, attempt, request, route = _claim_resume(project, action)
        resumed = True
    else:
        require_current_settings(project, [action["id"]])
        request = action_request(project, action)
        attempt, resumed = _claim(project, action, request, retry=retry, force=force)
    aid, tid = action["id"], attempt["id"]
    kind = action["kind"]
    output_directory = {"image": "images", "video": "videos", "audio": "audio"}.get(kind, "other")
    output_dir = project.root / "assets" / output_directory / tid
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        if kind == "audio":
            from .adapters.edge_tts import synthesize
            options = {key: request[key] for key in ("voice", "rate", "volume", "pitch", "speech_text") if request.get(key) is not None}
            info = synthesize(request.get("text", request.get("narration", "")), output_dir, **options)
            files = info.get("files", [])
            _register_outputs(project, action, attempt, files, audio_info=info)
        elif kind == "compose":
            result = compose_project(project, request.get("manifest", {}), attempt_id=tid, reuse_from=reuse_from,
                                     keep_intermediates=keep_intermediates)
            _persist(project, aid, tid, status="complete", render=result["id"], owner_pid=None, finished_at=now())
            with project.transaction() as state:
                if state["actions"][aid].get("current_attempt") == tid:
                    state["actions"][aid]["fingerprint"] = attempt["fingerprint"]
        elif kind in ("image", "video"):
            from .adapters import get_adapter
            from .capabilities import check_request
            from .config import load_config, resolve_route
            route_path = _attempt_path(project, tid, "route.json")
            if not resumed:
                route = resolve_route(config if config is not None else load_config(), request.get("route"), kind)
                atomic_json(route_path, route)
                check_request(route, request)
            elif not resume_only:
                route = read_json(route_path)
            adapter = get_adapter(route)
            response_path = _attempt_path(project, tid, "response.json")
            if resumed:
                if attempt.get("response_path"):
                    result = read_json(project.path(attempt["response_path"]))
                elif attempt.get("job"):
                    result = adapter.poll(attempt["job"])
                else:
                    raise NTFError("no_resumable_task", "请核对原任务 ID 和下载记录。")
            else:
                # Route mismatch is reported before submit; no automatic POST retries.
                adapter.before_submit = lambda: _persist(project, aid, tid, submission_started=True)
                result = adapter.submit(request, project.root)
            if not isinstance(result, dict) or result.get("status") not in ("submitted", "succeeded", "failed"):
                raise NTFError("adapter_result", "Adapter returned an invalid normalized result.")
            if result.get("job"):
                _persist(project, aid, tid, job=result["job"], route_path=route_path.relative_to(project.root).as_posix())
            if result["status"] == "submitted":
                if not result.get("job"):
                    raise NTFError("submission_unknown", "Company API accepted work but returned no resumable task information.")
                _persist(project, aid, tid, status="submitted", owner_pid=None)
            elif result["status"] == "failed":
                details = dict(result.get("error") or {})
                diagnostic = details.get("details", {}).get("diagnostic")
                if diagnostic:
                    details["diagnostic"] = diagnostic
                raise NTFError("generation_failed", diagnostic["summary"] if diagnostic else "The company generation task failed.", details)
            else:
                atomic_json(response_path, result)
                _persist(project, aid, tid, status="waiting_download", response_path=response_path.relative_to(project.root).as_posix())
                files = adapter.fetch(result, output_dir)
                outputs = _register_outputs(project, action, attempt, files)
        else:
            raise NTFError("manual_action", "This action needs the Agent to produce its input before continuing.")
    except Exception as exc:
        error = exc.as_dict() if isinstance(exc, NTFError) else {"code": "local_operation_failed", "message": "Operation failed locally.", "details": {"exception": type(exc).__name__}}
        current = project.state["attempts"][tid]
        if current.get("status") == "waiting_download":
            outcome = "waiting_download"
        elif error["code"] == "submission_unknown":
            outcome = "unknown"
        elif current.get("job") and error["code"] not in ("generation_failed",):
            outcome = "submitted"
        else:
            outcome = "failed"
        _persist(project, aid, tid, status=outcome, error=error, owner_pid=None)
        return {"action": aid, "attempt": tid, "status": outcome, "error": error}
    except KeyboardInterrupt:
        current = project.state["attempts"][tid]
        outcome = "submitted" if current.get("job") else ("unknown" if kind in ("image", "video") else "interrupted")
        _persist(project, aid, tid, status=outcome, owner_pid=None)
        raise
    outcome = {"action": aid, "attempt": tid, "status": project.state["attempts"][tid]["status"]}
    if resume_only and result["status"] == "succeeded":
        outcome["outputs"] = outputs
    if kind == "compose":
        for key in ("cleanup", "warnings"):
            if key in result:
                outcome[key] = result[key]
    return outcome


def validate_wait_seconds(wait_seconds):
    if not math.isfinite(wait_seconds) or wait_seconds < 0:
        raise NTFError("wait_seconds", "请用有限的非负秒数指定等待时间。")


def run(project, config=None, action_id=None, wait_seconds=0, retry=False, force=False, *,
        kind=None, scene_ids=None, poll_only=False, submit_only=False,
        max_new_actions=None, stop_on_error=False, reuse_from=None, keep_intermediates=False):
    validate_wait_seconds(wait_seconds)
    if force and not action_id:
        raise NTFError("force_scope", "Use --action with --force to identify the exact work to regenerate.")
    if poll_only and (submit_only or retry or force):
        raise NTFError("run_scope", "poll-only cannot be combined with submit-only, retry, or force.")
    if max_new_actions is not None and max_new_actions < 1:
        raise NTFError("run_scope", "max-new-actions must be positive.")
    plan = project.plan
    actions = {a["id"]: a for a in plan["actions"]}
    if poll_only:
        state = project.state
        pending = {a["id"]: a for a in resumable_actions(project.root, state, plan)}
        if action_id and action_id not in pending and (action_id in actions or action_id in state["actions"]):
            raise NTFError("no_resumable_task", "该动作没有待续取的当前任务，请用 ntf status 核对。")
        actions.update(pending)
    if not actions and not poll_only and project.storyboard.get("scenes"):
        # storyboard only saves the scenes; without a plan there is nothing to run, which would read as success
        raise NTFError("plan_missing", "分镜已保存，还没有生成计划；先运行 ntf plan PROJECT，再执行 run。")
    if action_id and action_id not in actions:
        raise NTFError("unknown_action", f"Unknown action: {action_id}")
    if reuse_from is not None:
        if (not action_id or actions[action_id]["kind"] != "compose" or poll_only
                or kind not in (None, "compose") or scene_ids):
            raise NTFError("run_scope", "--reuse-from 需要用 --action 指定一个合成动作，不能与轮询或镜头筛选合用。")
        from .segments import Reuse
        Reuse(project, reuse_from)  # 在领取动作前核对版本，避免登记无效尝试。
    requested_scenes = set(scene_ids or [])
    unknown_scenes = requested_scenes - {a.get("scene_id") for a in actions.values()}
    if unknown_scenes:
        raise NTFError("run_scope", "Scene IDs are not present in the current plan.", {"scene_ids": sorted(unknown_scenes)})
    def matches(aid):
        return ((not action_id or aid == action_id) and (not kind or actions[aid]["kind"] == kind)
                and (not requested_scenes or actions[aid].get("scene_id") in requested_scenes))
    if not poll_only:
        require_current_settings(project, [aid for aid in actions if matches(aid)])
    deadline = time.monotonic() + wait_seconds
    results, handled, new_actions, stopped = [], set(), 0, False
    blocked = set()
    while True:
        snapshot = refresh(project)
        candidates = []
        for row in snapshot["resumable" if poll_only else "actions"]:
            if row["id"] not in actions or row["id"] in blocked:
                continue
            if not matches(row["id"]):
                continue
            if poll_only:
                if row["id"] not in handled or time.monotonic() < deadline:
                    candidates.append(row["id"])
                continue
            if row["waiting_for"] or row.get("blocked_reason"):
                continue
            record = project.state["actions"][row["id"]]
            attempt = project.state["attempts"].get(record.get("current_attempt"), {})
            running_orphan = row["status"] == "running" and not process_alive(attempt.get("owner_pid"))
            recoverable = row["status"] in ("submitted", "waiting_download") or running_orphan
            deliberate_retry = retry and row["status"] in ("failed", "unknown", "interrupted")
            deliberate_force = force and row["id"] == action_id
            if submit_only and recoverable and not deliberate_force:
                continue
            if not recoverable and max_new_actions is not None and new_actions >= max_new_actions:
                continue
            if row["ready"] or recoverable or deliberate_retry or deliberate_force:
                if row["id"] not in handled or (recoverable and time.monotonic() < deadline):
                    candidates.append(row["id"])
        if not candidates:
            break
        for aid in candidates:
            current = project.state
            record = current["actions"][aid]
            attempt = current["attempts"].get(record.get("current_attempt"), {})
            resuming = bool(attempt.get("job") or attempt.get("response_path")) and record["status"] not in ("complete", "failed") and not force
            if not resuming and max_new_actions is not None and new_actions >= max_new_actions:
                continue
            count_before = len(current["attempts"])
            try:
                result = execute_action(project, actions[aid], config, retry=retry and aid not in handled,
                                        force=force and aid not in handled, resume_only=poll_only,
                                        reuse_from=reuse_from, keep_intermediates=keep_intermediates)
            except NTFError as exc:
                result = {"action": aid, "status": "blocked", "error": exc.as_dict()}
                blocked.add(aid)
            results.append(result)
            handled.add(aid)
            new_actions += max(0, len(project.state["attempts"]) - count_before)
            if stop_on_error and (result.get("error") or result.get("status") in ("failed", "unknown", "interrupted", "blocked")):
                stopped = True
                break
        if stopped:
            break
        # Recompute ready dependencies immediately; only wait when all runnable work is remote.
        refreshed = refresh(project)
        newly_ready = not poll_only and (max_new_actions is None or new_actions < max_new_actions) and any(r["ready"] and r["id"] not in handled and matches(r["id"]) for r in refreshed["actions"])
        if newly_ready:
            continue
        if time.monotonic() >= deadline:
            break
        if submit_only or not any(r["id"] in actions and r["id"] not in blocked and matches(r["id"])
                                  for r in refreshed["resumable"]):
            break
        time.sleep(min(2.0, max(0, deadline - time.monotonic())))
    return {"executed": results, "new_actions_started": new_actions, "stopped_on_error": stopped,
            **status(project)}
