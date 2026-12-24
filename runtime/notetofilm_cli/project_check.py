"""只读核对工程和显式合成清单。检查过程中不调用 refresh、transaction 或合成写盘步骤。"""
from __future__ import annotations

import json
from pathlib import Path, PurePosixPath, PureWindowsPath

from .compose import _settings, _subtitle_warnings, _value, plan_timeline
from .errors import NTFError
from .io import file_digest, inside, read_json
from .preview import _timeline
from .project import Project, validate_storyboard
from .runner import _prepare_manifest
from .workflow import resume_snapshot, settings_fingerprint, validate_plan


class _Check:
    def __init__(self, root, *, portable=False):
        self.portable = portable
        self.digests = {}
        self.root = Path(root).expanduser().resolve()
        self.issues = []
        self.pending = []
        self.assets = {}
        self.selection = {}
        self.scenes = {}
        self.producers = set()

    def issue(self, file, path, code, message, *, severity="error", **details):
        self.issues.append({"file": file, "path": path, "severity": severity, "code": code,
                            "message": message, "details": details})

    def error(self, file, path, exc):
        self.issues.append({"file": file, "path": path, "severity": "error", **exc.as_dict()})

    def document(self, name, *, external=False):
        try:
            # 显式清单遵循 compose 的命令行路径规则，工程自身的文件须留在工程内。
            path = Path(name) if external else inside(self.root, name)
            if not path.is_file():
                self.issue(name, "", "missing_file", "找不到文件，请核对路径或恢复原文件。")
                return None
            doc = read_json(path)
            # Python 的 JSON 解码器也接受 NaN、Infinity，工作流指纹无法使用这些数值。
            json.dumps(doc, allow_nan=False)
        except NTFError as exc:
            if isinstance(exc.__cause__, json.JSONDecodeError):
                exc.details.update(line=exc.__cause__.lineno, column=exc.__cause__.colno)
            self.error(name, "", exc)
            return None
        except (OSError, ValueError, RuntimeError):
            self.issue(name, "", "invalid_document", "请检查文件路径、JSON 嵌套深度和数值范围。")
            return None
        if not isinstance(doc, dict):
            self.issue(name, "", "invalid_document", "文件顶层需要是 JSON 对象。")
            return None
        if not external and (type(doc.get("schema_version")) is not int or doc["schema_version"] != 1):
            self.issue(name, "schema_version", "project_version", "请检查文件的 schema_version，当前支持整数 1。")
            return None
        return doc

    def output(self, file, data):
        # 各输出字段互相独立，逐项复用合成规则，一次列出所有错误。
        values = data.get("output", {})
        if not isinstance(values, dict):
            self.issue(file, "output", "compose_invalid", "output 需要是对象。")
            return
        if self.portable and isinstance(values.get("subtitle_font_file"), str):
            self.local_file(file, "output.subtitle_font_file", values["subtitle_font_file"])
        for key, value in values.items():
            # 清单可从分镜引用设置，解析后由 plan_timeline 校验实际值。
            if file != "project.json" and isinstance(value, dict) and "storyboard_ref" in value:
                continue
            try:
                _settings({"output": {key: value}})
            except NTFError as exc:
                self.error(file, f"output.{key}", exc)

    def local_file(self, file, path, value, code="missing_input"):
        if not isinstance(value, str) or not value.strip():
            self.issue(file, path, "invalid_path", "请填写工程内的文件路径。")
            return None
        if self.portable and (PurePosixPath(value).is_absolute() or PureWindowsPath(value).is_absolute()):
            self.issue(file, path, "absolute_path", "请把文件放在工程内，改用相对路径后再移交。")
            return None
        try:
            target = inside(self.root, value)
            if target.is_file():
                return target
        except NTFError as exc:
            self.error(file, path, exc)
            return None
        except (OSError, ValueError, RuntimeError):
            self.issue(file, path, "invalid_path", "无法解析路径，请检查文件名和符号链接。")
            return None
        self.issue(file, path, code, "请恢复工程内的文件，或修正引用。", source=value)
        return None

    def asset_ref(self, file, path, aid):
        if not isinstance(aid, str) or aid not in self.assets:
            self.issue(file, path, "unknown_asset", "请引用已登记的素材 ID。",
                       asset_id=aid if isinstance(aid, str) else None)

    def references(self, file, path, value, *, planned=False):
        """只遍历制作输入，不到设计笔记和历史快照里猜测采用关系。"""
        if isinstance(value, list):
            for index, child in enumerate(value):
                self.references(file, f"{path}[{index}]", child, planned=planned)
        if not isinstance(value, dict):
            return
        if "storyboard_ref" in value:
            ref = value["storyboard_ref"]
            if (not isinstance(ref, dict) or not isinstance(ref.get("scene_id"), str)
                    or not isinstance(ref.get("field"), str)):
                self.issue(file, path, "invalid_reference", "分镜引用需要 scene_id 和 field。")
            elif ref["scene_id"] not in self.scenes or (
                    ref["field"] not in self.scenes[ref["scene_id"]] and "default" not in ref):
                self.issue(file, path, "missing_input", "请核对所引用的分镜 ID 和字段。")
            return
        if "asset_id" in value:
            self.asset_ref(file, f"{path}.asset_id", value["asset_id"])
        if "selection" in value:
            slot = value["selection"]
            if not isinstance(slot, str) or not slot:
                self.issue(file, f"{path}.selection", "invalid_reference", "采用位需要非空字符串。")
            elif slot not in self.selection:
                if planned and slot in self.producers:
                    self.pending.append({"file": file, "path": path, "selection": slot})
                else:
                    self.issue(file, f"{path}.selection", "missing_input", "请核对采用位，或先选取素材。", selection=slot)
        for key, child in value.items():
            child_path = f"{path}.{key}" if path else key
            if key in ("subtitles_path", "native_subtitles_path") and child is None:
                continue
            if key == "subtitles_path" and value.get("subtitles") is False:
                continue
            if isinstance(child, (list, dict)):
                self.references(file, child_path, child, planned=planned)
            elif (key in ("path", "native_subtitles_path", "subtitles_path")
                  or (self.portable and key == "subtitle_font_file" and child and file == "workflow.json")):
                self.local_file(file, child_path, child)

    def state(self, state):
        file = "state.json"
        for key in ("assets", "selection", "actions", "attempts", "renders"):
            if not isinstance(state.get(key), dict):
                self.issue(file, key, "state_format", f"{key} 需要是对象。")
                state[key] = {}
        self.assets, self.selection = state["assets"], state["selection"]
        for aid, asset in self.assets.items():
            path = f"assets.{aid}"
            if (not isinstance(asset, dict) or asset.get("id") != aid or
                    asset.get("kind") not in ("image", "video", "audio") or not isinstance(asset.get("metadata", {}), dict)):
                self.issue(file, path, "state_format", "请核对素材的 ID、媒体类型和元数据。")
                continue
            target = self.local_file(file, path + ".path", asset.get("path"), "missing_asset")
            if target:
                try:
                    actual = self.digest(target)
                except OSError:
                    self.issue(file, path, "asset_unreadable", "请检查素材文件的读取权限。")
                else:
                    if actual != asset.get("sha256"):
                        self.issue(file, path + ".sha256", "asset_modified",
                                   "文件与登记摘要不符，请恢复原件或另行导入新素材。", source=asset["path"])
            if self.portable and isinstance(asset.get("source"), dict):
                for key in ("page", "file", "request_path"):
                    if asset["source"].get(key):
                        self.local_file(file, f"{path}.source.{key}", asset["source"][key], "missing_edit_source")
            for key in ("subtitles_path", "boundaries_path"):
                if asset.get("metadata", {}).get(key):
                    self.local_file(file, f"{path}.metadata.{key}", asset["metadata"][key])
        for slot, selected in self.selection.items():
            ids = selected if isinstance(selected, list) else [selected]
            if not ids:
                self.issue(file, f"selection.{slot}", "empty_selection", "采用位至少需要一个素材 ID。")
            for aid in ids:
                self.asset_ref(file, f"selection.{slot}", aid)
        for group in ("actions", "attempts"):
            for key, row in state[group].items():
                path = f"{group}.{key}"
                if not isinstance(row, dict) or not isinstance(row.get("outputs", []), list):
                    self.issue(file, path, "state_format", "请检查记录结构，outputs 需要是数组。")
                    continue
                for aid in row.get("outputs", []):
                    self.asset_ref(file, path + ".outputs", aid)
                if group == "actions":
                    attempts = row.get("attempts", [])
                    if not isinstance(attempts, list):
                        self.issue(file, path + ".attempts", "state_format", "尝试记录需要是 ID 数组。")
                    elif any(not isinstance(tid, str) or tid not in state["attempts"] for tid in attempts):
                        self.issue(file, path + ".attempts", "missing_reference", "请核对动作引用的尝试记录。")
                    if row.get("status") in ("submitted", "waiting_download"):
                        tid = row.get("current_attempt")
                        try:
                            attempt = state["attempts"].get(tid) if isinstance(tid, str) else None
                            resume_snapshot(self.root, key, tid, attempt)
                        except NTFError as exc:
                            self.error(file, path + ".current_attempt", exc)
                for field, section in (("current_attempt", "attempts"), ("render", "renders")):
                    if row.get(field) is not None and (
                            not isinstance(row[field], str) or row[field] not in state[section]):
                        self.issue(file, f"{path}.{field}", "missing_reference", f"请核对 {section} 中的对应记录。")
        for rid, record in state["renders"].items():
            path = f"renders.{rid}"
            if not isinstance(record, dict):
                self.issue(file, path, "state_format", "合成记录需要是对象。")
                continue
            timeline = self.local_file(file, path + ".timeline_path", record.get("timeline_path"), "missing_render_file")
            if timeline:
                windows = None
                try:
                    windows = _timeline(read_json(timeline), record.get("duration_seconds"))
                    if not windows or (record.get("scenes") and _timeline(record) != windows):
                        self.issue(file, path + ".timeline_path", "trace_mismatch", "请恢复与登记镜头窗口一致的时间表。")
                except NTFError as exc:
                    self.error(file, path + ".timeline_path", exc)
                except (TypeError, OverflowError):
                    self.issue(file, path, "state_format", "请核对登记时长和时间表中的秒数。")
                if self.portable:
                    try:
                        self.history(path, record, timeline, windows)
                    except NTFError as exc:
                        self.error(file, path, exc)
                    except (OSError, AttributeError, KeyError, ValueError, TypeError, OverflowError, RuntimeError):
                        self.issue(file, path, "invalid_history", "请核对该版输入快照、分轨和交付文件记录。")
                elif not timeline.with_name("inputs.json").is_file():
                    self.issue(file, path, "missing_snapshot", "缺少 inputs.json，只能按这版时间表查看镜头窗口。",
                               severity="warning")
            video = record.get("video_path") or record.get("mp4_path")
            if not (self.portable and timeline):
                if video or record.get("rendered"):
                    self.local_file(file, path + ".video_path", video, "missing_render_file")
                for key in ("subtitles_path", "native_subtitles_path"):
                    if record.get(key):
                        self.local_file(file, f"{path}.{key}", record[key], "missing_render_file")

    def sources(self):
        file = "sources/index.json"
        index = self.root / file
        if not (index.is_file() or index.is_symlink()):
            return
        try:
            data = read_json(inside(self.root, file))
        except NTFError as exc:
            self.error(file, "", exc)
            return
        # 材料索引由 Agent 维护。只查明确声明的本地文件，不访问来源链接。
        rows = data.get("sources") if isinstance(data, dict) else data
        if isinstance(rows, list):
            for i, item in enumerate(rows):
                value = item.get("path") if isinstance(item, dict) else None
                if isinstance(value, str) and not value.startswith(("https://", "http://")):
                    self.local_file(file, f"sources[{i}].path", value, "missing_edit_source")

    def digest(self, target):
        if target not in self.digests:
            self.digests[target] = file_digest(target)
        return self.digests[target]

    def history(self, path, record, timeline, windows):
        """检查制作和交付所需的文件。镜头缓存可以从原件重建。"""
        name = timeline.with_name("inputs.json").relative_to(self.root).as_posix()
        artifacts = record.get("artifact_sha256")
        if not artifacts:
            self.issue("state.json", path, "unverified_render", "旧版缺少交付文件摘要，只能核对文件和已记录的输入。",
                       severity="warning")
        files = {"inputs": name, "timeline_path": record["timeline_path"]}
        video = record.get("video_path") or record.get("mp4_path")
        if video or record.get("rendered"):
            files["video_path"] = video
        for key in ("subtitles_path", "native_subtitles_path"):
            if record.get(key):
                files[key] = record[key]
        for i, stem in enumerate(record.get("stems", [])):
            files[f"stems[{i}].path"] = stem["path"]
        inputs = None
        for field, value in files.items():
            target = self.local_file("state.json", f"{path}.{field}", value, "missing_render_file")
            if field == "inputs":
                inputs = target
            if target and artifacts and self.digest(target) != artifacts.get(value):
                self.issue("state.json", f"{path}.{field}", "render_modified",
                           "请恢复与合成记录一致的交付文件或快照。", source=value)
        if not inputs:
            return
        snapshot = read_json(inputs)
        if snapshot.get("manifest_path"):
            self.local_file(name, "manifest_path", snapshot["manifest_path"], "missing_edit_source")
        manifest = snapshot["manifest"]
        scenes = manifest["scenes"]
        if windows is not None and [s["id"] for s in scenes] != list(windows):
            self.issue(name, "manifest.scenes", "trace_mismatch", "请恢复与该版镜头顺序一致的输入快照。")
        font = manifest.get("output", {}).get("subtitle_font_file")
        if font:
            self.local_file(name, "manifest.output.subtitle_font_file", font)
        background = manifest.get("background_audio") or []
        media = background[:] if isinstance(background, list) else [background]
        for index, scene in enumerate(scenes):
            media.extend(scene["visuals"])
            if scene.get("audio"):
                media.append(scene["audio"])
            for key in ("subtitles_path", "native_subtitles_path"):
                value = scene.get(key)
                if not value or (key == "subtitles_path" and scene.get("subtitles") is False):
                    continue
                field = f"manifest.scenes[{index}].{key}"
                target = self.local_file(name, field, value, "missing_history_input")
                if target and "subtitle_sha256" in record:
                    expected = record["subtitle_sha256"].get(target.relative_to(self.root).as_posix())
                    if self.digest(target) != expected:
                        self.issue(name, field, "history_input_modified", "请恢复该版字幕源文件。", source=value)
        for ref in media:
            if "asset_id" in ref:
                self.asset_ref(name, "manifest", ref["asset_id"])
            target = self.local_file(name, "manifest", ref["path"], "missing_history_input")
            if target and not ref.get("sha256"):
                self.issue(name, "manifest", "unverified_input", "旧版未保存该输入的摘要。", severity="warning",
                           source=ref["path"])
            elif target and self.digest(target) != ref["sha256"]:
                self.issue(name, "manifest", "history_input_modified", "请恢复该版使用的素材文件。", source=ref["path"])

    def workflow(self, plan, document, board):
        try:
            actions = validate_plan(plan)
        except NTFError as exc:
            self.error("workflow.json", "actions", exc)
            actions = {}
        self.producers = {a["selection_slot"] for a in actions.values() if a.get("selection_slot")}
        if board is not None:
            try:
                validate_storyboard(board)
            except NTFError as exc:
                self.error("storyboard.json", "scenes", exc)
            else:
                self.scenes = {s["id"]: s for s in board["scenes"]}
                for index, scene in enumerate(board["scenes"]):
                    for key in ("duration_seconds", "tail_seconds", "native_volume", "narration_volume", "narration_start_seconds"):
                        if scene.get(key) is not None:
                            try:
                                _value(scene[key], key, positive=key == "duration_seconds")
                            except NTFError as exc:
                                self.error("storyboard.json", f"scenes[{index}].{key}", exc)
                    inputs = {key: scene[key] for key in ("audio", "visuals", "references", "video_references",
                              "start_frame", "end_frame", "subtitles_path", "native_subtitles_path", "subtitles") if key in scene}
                    self.references("storyboard.json", f"scenes[{index}]", inputs, planned=True)
        for index, action in enumerate(actions.values()):
            path = f"actions[{index}]"
            self.references("workflow.json", path + ".request", action.get("request", {}), planned=True)
            paths = action.get("settings_paths")
            if paths:
                if not isinstance(paths, list) or not all(isinstance(k, str) for k in paths):
                    self.issue("workflow.json", path + ".settings_paths", "plan_format", "设置路径需要是字符串数组。")
                elif settings_fingerprint(document, paths) != action.get("settings_fingerprint"):
                    self.issue("workflow.json", path, "stale_plan", "工程设置已变更，请重新执行 ntf plan。",
                               action_id=action["id"])

    def manifest(self, file, state):
        raw = self.document(file, external=True)
        if raw is None:
            return None
        before = len(self.issues)
        self.output(file, raw)
        self.references(file, "", raw)
        if before != len(self.issues):
            return None
        project = Project(self.root)
        resolved = _prepare_manifest(project, project.resolve(raw, state))
        timeline, _ = plan_timeline(self.root, resolved)
        self.issues.extend({"file": file, **item} for item in _subtitle_warnings(timeline))
        return {"scene_count": len(timeline["scenes"]), "duration_seconds": timeline["duration_seconds"]}


def check_project(root, *, manifest=None, portable=False):
    check = _Check(root, portable=portable)
    doc = check.document("project.json")
    state = check.document("state.json")
    plan = check.document("workflow.json")
    board_path = check.root / "storyboard.json"
    has_board = board_path.exists() or board_path.is_symlink()
    board = check.document("storyboard.json") if has_board else None
    if state is not None:
        check.state(state)
    if doc is not None:
        if not isinstance(doc.get("defaults", {}), dict):
            check.issue("project.json", "defaults", "project_format", "默认声音和路由设置需要是对象。")
        check.output("project.json", doc)
        check.references("project.json", "background_audio", doc.get("background_audio"))
    check.workflow(plan or {"actions": []}, doc or {}, board)
    result = {}
    if portable:
        check.sources()
        result["portable"] = {"renders": len((state or {}).get("renders", {})), "files_hashed": len(check.digests)}
    if manifest is not None:
        result["manifest"] = None
        if doc is not None and state is not None and (not has_board or board is not None):
            try:
                result["manifest"] = check.manifest(str(manifest), state)
            except NTFError as exc:
                check.error(str(manifest), "", exc)
            except (AttributeError, KeyError, TypeError, ValueError, OverflowError, RecursionError) as exc:
                check.issue(str(manifest), "", "invalid_reference", "请检查清单、分镜和素材记录的引用结构。",
                            reason=type(exc).__name__)
    errors = sum(item["severity"] == "error" for item in check.issues)
    return {**result, "issues": check.issues, "pending": check.pending,
            "summary": {"errors": errors, "warnings": len(check.issues) - errors,
                        "assets": len(check.assets), "selections": len(check.selection)},
            "verification": {"passed": not errors}}
