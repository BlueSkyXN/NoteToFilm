"""Concrete dependency plans; creative decisions remain in the Skills."""

from __future__ import annotations

import copy
import shutil
import uuid
from contextlib import suppress

from .errors import NTFError
from .io import atomic_json, digest, file_digest, inside, now, process_alive, project_lock, read_json
from .project import Project, check_id
from .usage import _submission, usage

KINDS = {"image", "video", "audio", "compose", "manual"}


def validate_plan(plan):
    if not isinstance(plan, dict) or plan.get("schema_version", 1) != 1 or not isinstance(plan.get("actions"), list):
        raise NTFError("plan_format", "Plan needs schema_version 1 and an actions array.")
    actions = {}
    for action in plan["actions"]:
        if not isinstance(action, dict):
            raise NTFError("plan_format", "Each action must be an object.")
        aid = check_id(action.get("id"), "action ID")
        if aid in actions:
            raise NTFError("duplicate_action", f"Duplicate action: {aid}")
        if not isinstance(action.get("kind"), str) or action["kind"] not in KINDS:
            raise NTFError("action_kind", f"Unsupported action kind for {aid}.")
        if not isinstance(action.get("request", {}), dict):
            raise NTFError("plan_format", f"{aid}.request must be an object.")
        if not isinstance(action.get("needs", []), list) or any(not isinstance(n, str) for n in action.get("needs", [])):
            raise NTFError("plan_format", f"{aid}.needs must be an array of action IDs.")
        if action.get("selection_slot"):
            check_id(action["selection_slot"], "selection slot")
        actions[aid] = action
    visiting, done = set(), set()

    def visit(aid):
        if aid in visiting:
            raise NTFError("dependency_cycle", f"Dependency cycle includes {aid}.")
        if aid in done:
            return
        if aid not in actions:
            raise NTFError("unknown_dependency", f"Dependency is not an action in this plan: {aid}")
        visiting.add(aid)
        for parent in actions[aid].get("needs", []):
            visit(parent)
        visiting.remove(aid)
        done.add(aid)

    for aid in actions:
        visit(aid)
    return actions


def _store_plan(project, plan, state):
    """调用方持有工程锁。先完成校验与状态推演，再写入计划和状态。"""
    validate_plan(plan)
    plan["schema_version"] = 1
    plan.setdefault("goal", "compose")
    _evaluate_actions(project, plan, state)
    path = project.root / "workflow.json"
    # 先在同一文件系统保留原件。状态写入时即使磁盘已满，回退也只需重命名。
    backup = path.with_name(f".workflow-{uuid.uuid4().hex}.bak")
    existed = path.exists() or path.is_symlink()
    try:
        if existed:
            shutil.copy2(path, backup, follow_symlinks=False)
        atomic_json(path, plan)
    except BaseException:
        backup.unlink(missing_ok=True)
        raise
    try:
        atomic_json(project.root / "state.json", state)
    except BaseException:
        try:
            if existed:
                backup.replace(path)
            else:
                path.unlink(missing_ok=True)
        except OSError as exc:
            raise NTFError("plan_restore_failed", "恢复计划失败，请先核对工作流与动作状态，再继续执行。",
                           {"backup": backup.name if existed else None}) from exc
        raise
    with suppress(OSError):
        backup.unlink(missing_ok=True)


def save_plan(project: Project, plan):
    with project_lock(project.root):
        # 缺失或损坏的计划仍可从分镜或显式文件重建。
        previous = []
        with suppress(NTFError):
            previous = list(validate_plan(project.plan))
        _store_plan(project, copy.deepcopy(plan), project.state)
    current = {action["id"] for action in plan["actions"]}
    return {**status(project, refresh_first=False),
            "removed": [aid for aid in previous if aid not in current]}


def resume_snapshot(root, aid, tid, attempt):
    """恢复只认原尝试的请求、通道和下载记录，不能改用当前配置补齐。"""
    details = {"action_id": aid, "attempt": tid}
    try:
        check_id(tid, "attempt ID")
        if (not isinstance(attempt, dict) or attempt.get("id") != tid or attempt.get("action_id") != aid
                or attempt.get("kind") not in ("image", "video")
                or attempt.get("status") not in ("submitted", "waiting_download", "running")):
            raise ValueError
        folder = inside(root, f"work/{tid}")
        request = read_json(inside(folder, "request.json"))
        if (not isinstance(request, dict) or request.get("action_id") != aid
                or request.get("kind") != attempt["kind"] or digest(request) != attempt.get("fingerprint")):
            raise ValueError
        route = read_json(inside(folder, "route.json"))
        if not isinstance(route, dict) or not route.get("adapter"):
            raise ValueError
        if attempt.get("response_path"):
            path = inside(root, attempt["response_path"])
            if path != folder / "response.json" or not path.is_file():
                raise ValueError
        elif not isinstance(attempt.get("job"), dict) or not attempt["job"]:
            raise ValueError
    except (NTFError, ValueError, TypeError, OSError, RuntimeError) as exc:
        raise NTFError("resume_snapshot", "请从同一版工程恢复原尝试的 state.json 记录和 work 目录，再用 --poll-only 续取。",
                       details) from exc
    return request, route


def resumable_actions(root, state, plan):
    """仅列每个动作的当前尝试。重新规划可以移除动作，也可以改变同一 ID 的输入。"""
    active = {a["id"]: a for a in plan["actions"]}
    rows = []
    for aid, record in state["actions"].items():
        tid = record.get("current_attempt")
        attempt = state["attempts"].get(tid, {})
        pending = record.get("status") in ("submitted", "waiting_download")
        if not pending and not (record.get("status") == "running" and not process_alive(attempt.get("owner_pid"))
                                and (attempt.get("job") or attempt.get("response_path"))):
            continue
        row = {"id": aid, "kind": attempt.get("kind", active.get(aid, {}).get("kind")),
               "status": record["status"], "attempt": tid, "in_plan": aid in active,
               "ready": False, "waiting_for": [], "outputs": record.get("outputs", [])}
        try:
            request, _ = resume_snapshot(root, aid, tid, attempt)
            if request.get("scene_id"):
                row["scene_id"] = request["scene_id"]
        except NTFError as exc:
            row["blocked_reason"] = exc.as_dict()
        rows.append(row)
    return rows


def _local_failure(action, record, attempts):
    """历史尝试缺少传输标记时，沿用用量统计对本地错误的判定。"""
    if not record or record.get("status") != "failed" or record.get("outputs") or not record.get("attempts"):
        return False
    for tid in record["attempts"]:
        attempt = attempts.get(tid)
        if (not attempt or attempt.get("action_id") != action["id"] or attempt.get("status") != "failed"
                or attempt.get("kind", action["kind"]) != action["kind"] or attempt.get("submission_started")
                or _submission(attempt, attempt.get("outputs")) != "not_sent"):
            return False
    return True


def add_request_action(project, action):
    aid = check_id(action["id"], "action ID")
    with project_lock(project.root):
        plan, state = project.plan, project.state
        index = next((i for i, item in enumerate(plan["actions"]) if item["id"] == aid), None)
        record = state["actions"].get(aid)
        if index is not None or record is not None:
            if (index is None or plan["actions"][index]["kind"] != action["kind"]
                    or not _local_failure(action, record, state["attempts"])):
                raise NTFError("action_exists", "动作 ID 已占用。请核对原动作的提交状态，新增动作请换一个 ID。")
            plan["actions"][index] = action
            record["status"] = "pending"
            record.pop("error", None)
        else:
            plan["actions"].append(action)
        _store_plan(project, plan, state)
    return aid


def field(scene_id, name, default=None):
    return {"storyboard_ref": {"scene_id": scene_id, "field": name, "default": default}}


def settings_fingerprint(document, paths):
    values = {}
    for path in paths:
        value = document
        for name in path.split('.'):
            value = value.get(name) if isinstance(value, dict) else None
        values[path] = value
    return digest(values)


def stale_actions(project):
    document = project.document
    return [a['id'] for a in project.plan['actions'] if a.get('settings_paths') and
            a.get('settings_fingerprint') != settings_fingerprint(document, a['settings_paths'])]


def require_current_settings(project, action_ids):
    stale = sorted(set(action_ids) & set(stale_actions(project)))
    if stale:
        raise NTFError('stale_plan', 'Project settings changed. Run ntf plan PROJECT before starting affected work; use poll-only to recover existing remote tasks.', {'action_ids': stale})


def make_plan(project: Project):
    scenes = project.storyboard.get("scenes", [])
    if not scenes:
        raise NTFError("missing_storyboard", "Import a storyboard or provide an explicit plan for a single-media task.")
    actions, compose_scenes, all_dependencies = [], [], []
    defaults = project.document.get("defaults", {})
    for scene in scenes:
        sid = scene["id"]
        audio_policy = scene.get("audio_policy", "edge_tts")
        compose_scene = {"id": sid, "audio_policy": audio_policy}
        for key in ("duration_seconds", "native_volume", "narration_volume", "subtitles_offset_seconds", "transition", "subtitles"):
            if key in scene:
                compose_scene[key] = field(sid, key)
        if "tail_seconds" in scene:
            compose_scene["tail_seconds"] = field(sid, "tail_seconds", 0)
        if scene.get("audio"):
            compose_scene["audio"] = field(sid, "audio")
        elif audio_policy in ("edge_tts", "mix"):
            if not scene.get("narration", "").strip():
                raise NTFError("missing_narration", f"{sid} needs narration, an existing audio input, or a silent/native sound policy.")
            audio_id = f"{sid}.audio"
            request = {"text": field(sid, "narration", ""),
                       "voice": field(sid, "voice", defaults.get("voice", "zh-CN-XiaoxiaoNeural")),
                       "rate": field(sid, "rate", defaults.get("rate", "+0%")),
                       "volume": field(sid, "volume", defaults.get("volume", "+0%")),
                       "pitch": field(sid, "pitch", defaults.get("pitch", "+0Hz"))}
            if "speech_text" in scene:
                request["speech_text"] = field(sid, "speech_text")
            actions.append({"id": audio_id, "scene_id": sid, "kind": "audio", "needs": [],
                            "request": request, "selection_slot": audio_id})
            compose_scene["audio"] = {"selection": audio_id}
            if "narration_start_seconds" in scene:
                compose_scene["audio"]["start_seconds"] = field(sid, "narration_start_seconds", 0)
            all_dependencies.append(audio_id)
        for key in ("subtitles_path", "native_subtitles_path"):
            if scene.get(key):
                compose_scene[key] = field(sid, key)
        if scene.get("text_overlays"):
            compose_scene["text_overlays"] = field(sid, "text_overlays")
        if scene.get("visuals"):
            compose_scene["visuals"] = field(sid, "visuals")
            compose_scenes.append(compose_scene)
            continue

        visual_type = scene.get("visual_type", "still")
        if visual_type not in ("still", "video"):
            raise NTFError("visual_type", f"{sid}.visual_type must be still or video.")
        video_mode = scene.get("video_mode", "image_to_video")
        needs_image = visual_type == "still" or (video_mode == "image_to_video" and not scene.get("start_frame"))
        image_id = f"{sid}.image"
        if needs_image:
            if not scene.get("visual_prompt", "").strip():
                raise NTFError("missing_visual_prompt", f"{sid} needs a visual_prompt or existing visuals/start_frame.")
            refs = scene.get("references", [])
            image_request = {"mode": "reference_to_image" if refs else "text_to_image",
                             "prompt": field(sid, "visual_prompt", ""), "references": field(sid, "references", []),
                             "output": field(sid, "image_output", {"count": 1})}
            if scene.get("image_route") or defaults.get("image_route"):
                image_request["route"] = field(sid, "image_route", defaults.get("image_route"))
            actions.append({"id": image_id, "kind": "image", "scene_id": sid, "needs": [],
                            "request": image_request, "selection_slot": image_id})
        if visual_type == "still":
            compose_scene["visuals"] = [{"selection": image_id}]
            all_dependencies.append(image_id)
        else:
            if video_mode not in ("text_to_video", "image_to_video", "reference_to_video", "first_last_to_video"):
                raise NTFError("video_mode", f"Unknown video mode for {sid}.")
            video_id = f"{sid}.video"
            prompt_field = "video_prompt" if scene.get("video_prompt") else "visual_prompt"
            if not scene.get(prompt_field, "").strip():
                raise NTFError("missing_video_prompt", f"{sid} needs an action/camera prompt.")
            request = {"mode": video_mode, "prompt": field(sid, prompt_field, ""),
                       "parameters": field(sid, "video_parameters", {})}
            if scene.get("route") or defaults.get("video_route"):
                request["route"] = field(sid, "route", defaults.get("video_route"))
            if video_mode in ("image_to_video", "first_last_to_video"):
                if needs_image:
                    request["start_frame"] = {"selection": image_id}
                elif scene.get("start_frame"):
                    request["start_frame"] = field(sid, "start_frame")
                else:
                    raise NTFError("missing_frame", f"{sid} requires start_frame.")
            if video_mode == "first_last_to_video":
                if not scene.get("end_frame"):
                    raise NTFError("missing_frame", f"{sid} requires end_frame.")
                request["end_frame"] = field(sid, "end_frame")
            if video_mode == "reference_to_video":
                request["references"] = field(sid, "video_references", scene.get("references", []))
            actions.append({"id": video_id, "kind": "video", "scene_id": sid,
                            "needs": [image_id] if needs_image else [], "request": request, "selection_slot": video_id})
            visual = {"selection": video_id}
            if "hold" in scene:
                visual["hold"] = field(sid, "hold", False)
            compose_scene["visuals"] = [visual]
            all_dependencies.append(video_id)
        compose_scenes.append(compose_scene)
    manifest = {"output": project.document.get("output", {}), "scenes": compose_scenes}
    if project.document.get('background_audio'):
        manifest['background_audio'] = project.document['background_audio']
    actions.append({"id": "film.compose", "kind": "compose", "needs": list(dict.fromkeys(all_dependencies)),
                    "request": {"manifest": manifest}})
    by_scene = {scene['id']: scene for scene in scenes}
    for action in actions:
        scene = by_scene.get(action.get('scene_id'), {})
        paths = []
        if action['kind'] == 'audio':
            paths = ['defaults.' + name for name in ('voice', 'rate', 'volume', 'pitch') if name not in scene]
        elif action['kind'] == 'image' and 'image_route' not in scene:
            paths = ['defaults.image_route']
        elif action['kind'] == 'video' and 'route' not in scene:
            paths = ['defaults.video_route']
        elif action['kind'] == 'compose':
            paths = ['output', 'background_audio']
        if paths:
            action['settings_paths'] = paths
            action['settings_fingerprint'] = settings_fingerprint(project.document, paths)
    return {"schema_version": 1, "goal": "compose", "actions": actions}


def action_request(project, action, state=None):
    request = project.resolve(action.get("request", {}), state)
    if action["kind"] in ("image", "video", "audio"):
        request["kind"] = action["kind"]
    request["action_id"] = action["id"]
    if action.get("scene_id"):
        request["scene_id"] = action["scene_id"]
    return request


def refresh(project: Project):
    plan = project.plan
    validate_plan(plan)
    with project.transaction() as state:
        _evaluate_actions(project, plan, state)
    return status(project, refresh_first=False)


def _evaluate_actions(project, plan, state):
    """更新传入的状态副本，由调用方决定是否写回。"""
    for action in plan["actions"]:
        record = state["actions"].setdefault(action["id"], {"status": "pending", "attempts": [], "outputs": []})
        record.pop("blocked_reason", None)
        try:
            request = action_request(project, action, state)
            current = digest(request)
            record["current_fingerprint"] = current
            if record.get("status") == "complete" and record.get("fingerprint") != current:
                record["status"] = "inputs_changed"
            if record.get("status") == "inputs_changed" and record.get("fingerprint") == current:
                record["status"] = "complete"
            if record.get("status") == "complete":
                for aid in record.get("outputs", []):
                    asset = state["assets"].get(aid)
                    if asset is None or not project.path(asset["path"]).is_file():
                        record["status"] = "missing_result"
                        break
                    if file_digest(project.path(asset["path"])) != asset["sha256"]:
                        record["status"] = "missing_result"
                        break
                if action["kind"] == "compose" and record.get("render"):
                    render = state["renders"].get(record["render"], {})
                    path = render.get("video_path")
                    if not path or not project.path(path).is_file():
                        record["status"] = "missing_result"
                    else:
                        for name, expected in render.get("subtitle_sha256", {}).items():
                            subtitle = project.path(name)
                            if not subtitle.is_file():
                                raise NTFError("missing_input", "请恢复该版引用的字幕，或更新合成清单。", {"path": name})
                            if file_digest(subtitle) != expected:
                                record["status"] = "inputs_changed"
        except NTFError as exc:
            record["blocked_reason"] = exc.as_dict()
            if record.get("status") == "complete":
                record["status"] = "inputs_changed"
    # A previously completed dependent cannot count as current while an input producer is stale.
    changed = True
    while changed:
        changed = False
        for action in plan["actions"]:
            record = state["actions"][action["id"]]
            if record.get("status") == "complete" and any(state["actions"].get(n, {}).get("status") != "complete" for n in action.get("needs", [])):
                record["status"] = "inputs_changed"
                changed = True


def impact_project(project, *, storyboard=False):
    saved = project.plan
    plan = make_plan(project) if storyboard else saved
    actions = validate_plan(plan)
    state = project.state
    _evaluate_actions(project, plan, state)
    stale = set() if storyboard else set(stale_actions(project))
    decisions = {}

    def evaluate(aid):
        if aid in decisions:
            return decisions[aid]
        action = actions[aid]
        record = state["actions"][aid]
        status = record["status"]
        waiting = [n for n in action.get("needs", []) if evaluate(n)["decision"] != "reuse"]
        slot = action.get("selection_slot")
        decision, reason = "run", status
        attempt = state["attempts"].get(record.get("current_attempt"), {})
        if status in ("submitted", "waiting_download", "running"):
            changed = (aid in stale or waiting or record.get("blocked_reason")
                       or attempt.get("fingerprint") != record.get("current_fingerprint"))
            resumable = attempt.get("job") or attempt.get("response_path")
            decision = "resume" if resumable and status != "running" and not changed else "inspect"
            if changed:
                reason = "pending_old_input"
        elif status in ("failed", "unknown", "interrupted"):
            decision = "inspect"
        elif aid in stale:
            decision, reason = "replan", "settings_changed"
        elif waiting:
            decision, reason = "wait", "dependency"
        elif record.get("blocked_reason"):
            decision, reason = "blocked", record["blocked_reason"]["code"]
        elif status == "complete":
            decision = "reuse"
            if slot:
                try:
                    if not project.resolve({"selection": slot}, state):
                        raise NTFError("empty_selection", "请先选取素材。")
                except NTFError as exc:
                    decision, reason = "select", exc.code
            if action["kind"] == "compose":
                render = state["renders"].get(record.get("render"), {})
                path = render.get("video_path")
                if not path:
                    decision, reason = "inspect", "missing_result"
                for name, expected in render.get("artifact_sha256", {}).items():
                    artifact = project.path(name)
                    if not artifact.is_file() or file_digest(artifact) != expected:
                        decision, reason = "inspect", "render_modified"
                        break
            elif not (slot or record.get("outputs")) and action["kind"] != "manual":
                decision, reason = "inspect", "missing_result"
        elif action["kind"] == "manual":
            decision = "manual"
        elif (status == "missing_result" and attempt.get("response_path")
              and attempt.get("fingerprint") == record.get("current_fingerprint")):
            decision = "resume"
        row = {"id": aid, "kind": action["kind"], "decision": decision, "reason": reason, "waiting_for": waiting}
        if action.get("scene_id"):
            row["scene_id"] = action["scene_id"]
        if slot:
            row["selection_slot"] = slot
            if slot in state["selection"]:
                row["selected"] = state["selection"][slot]
        if record.get("outputs"):
            row["outputs"] = record["outputs"]
        if record.get("render"):
            row["render"] = record["render"]
        decisions[aid] = row
        return row

    rows = [evaluate(aid) for aid in actions]
    return {"basis": "storyboard" if storyboard else "workflow", "actions": rows,
            "needs_plan": bool(stale) or saved["actions"] != plan["actions"]
                          or (not actions and bool(project.storyboard.get("scenes"))),
            "removed": [a["id"] for a in saved["actions"] if a["id"] not in actions],
            "reusable": [r["id"] for r in rows if r["decision"] == "reuse"],
            "ready": [r["id"] for r in rows if r["decision"] == "run"],
            "affected": [r["id"] for r in rows if r["decision"] != "reuse"]}


def status(project, refresh_first=True):
    if refresh_first:
        return refresh(project)
    state, plan = project.state, project.plan
    stale = set(stale_actions(project))
    rows = []
    for action in plan["actions"]:
        record = state["actions"].get(action["id"], {})
        dependencies = [n for n in action.get("needs", []) if state["actions"].get(n, {}).get("status") != "complete"]
        ready = record.get("status", "pending") in ("pending", "inputs_changed", "missing_result") and not dependencies and not record.get("blocked_reason") and action["kind"] != "manual" and action['id'] not in stale
        row = {"id": action["id"], "kind": action["kind"], "status": record.get("status", "pending"),
               "ready": ready, "waiting_for": dependencies, "outputs": record.get("outputs", [])}
        if record.get("blocked_reason"):
            row["blocked_reason"] = record["blocked_reason"]
        if record.get("error"):
            row["error"] = record["error"]
        if action['id'] in stale:
            row['plan_stale'] = True
        if action.get("selection_slot") and record.get("status") == "complete" and action["selection_slot"] not in state["selection"]:
            row["needs_selection"] = action["selection_slot"]
        rows.append(row)
    standalone_complete = not rows and any(r.get("video_path") and project.path(r["video_path"]).is_file()
                                          for r in state["renders"].values())
    return {"project": str(project.root), "goal": plan.get("goal"), "actions": rows,
            "resumable": resumable_actions(project.root, state, plan),
            "plan_current": not stale, "stale_action_ids": sorted(stale),
            "complete": not stale and (standalone_complete or (bool(rows) and all(r["status"] == "complete" and not r.get("needs_selection") for r in rows))),
            "asset_count": len(state["assets"]), "selection": state["selection"], "renders": state["renders"]}
