"""Concrete dependency plans; creative decisions remain in the Skills."""

from __future__ import annotations

import copy
from pathlib import Path

from .errors import NTFError
from .io import atomic_json, digest, file_digest, now, project_lock
from .project import Project, check_id
from .usage import usage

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


def save_plan(project: Project, plan):
    validate_plan(plan)
    plan = copy.deepcopy(plan)
    plan["schema_version"] = 1
    plan.setdefault("goal", "compose")
    with project_lock(project.root):
        atomic_json(project.root / "workflow.json", plan)
        state = project.state
        for action in plan["actions"]:
            state["actions"].setdefault(action["id"], {"status": "pending", "attempts": [], "outputs": []})
        atomic_json(project.root / "state.json", state)
    return refresh(project)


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
        if scene.get("subtitles_path"):
            compose_scene["subtitles_path"] = field(sid, "subtitles_path")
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
    """更新传入的状态副本。只有 refresh 在事务中写回。"""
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
            "plan_current": not stale, "stale_action_ids": sorted(stale),
            "complete": not stale and (standalone_complete or (bool(rows) and all(r["status"] == "complete" and not r.get("needs_selection") for r in rows))),
            "asset_count": len(state["assets"]), "selection": state["selection"], "renders": state["renders"]}
