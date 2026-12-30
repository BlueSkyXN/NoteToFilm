# 常见错误与处理

`ntf` 出错时向 stderr 输出 `{"error": {"code", "message", "details"}}`，退出码为 2。`ntf run` 执行的动作若失败、结果不明或中断，退出码同样为 2，详情在输出的 `executed` 中。先按 `code` 在下表查找；表中没有的错误码，读 `message` 和 `details`。

`check` 和 `inspect` 退出码为 2 时也看 stdout。拿到检查报告时，先看 `verification`，再按工程的 `issues` 或媒体的 `decode_error`、`audio_streams` 定位。

模型通道返回的错误另带 `details.diagnostic`，其中 `category`、`summary` 和 `next_action` 说明错误类别与建议，见文末[通道错误类别](#通道错误类别)。

## 安装与依赖

找不到 `ntf` 时，先看安装器返回的 `ntf_command` 能否运行。可以运行时，检查 `bin_command` 所在目录是否在当前终端的 `PATH` 中。若省略了 `--bin-dir`，直接使用 `ntf_command` 即可。可编辑安装则激活对应的虚拟环境。

显示了意外的版本或缺少子命令时，用 `command -v ntf`（Windows 用 `where.exe ntf`）查看命令位置，再核对 `ntf install-info` 的 `package` 和 `python`。如果是其他工作树或旧安装，改用目标环境的绝对路径。安装器遇到不同的同名命令会停止，`--upgrade` 不覆盖它。

安装器提示目录或安装方式不匹配时，核对原运行目录下 `installation.json` 的 `runtime_dir`、`skills_dir`、`runtime_only` 和各 Skill 的 `agents/notetofilm-install.json`。用原来配对的目录升级。全新安装请选空目录并去掉 `--upgrade`。升级后要找回改过的技能文件，请查看安装结果中的 `skills_backup`。

| code | 原因 | 处理 |
|---|---|---|
| `audio_dependency_missing` | 没装 Edge TTS | 安装 `audio` extra，或安装器加 `--with-audio` |
| `render_dependency_missing`、`text_dependency_missing` | 动效、联系表、子帧模糊、网页动画局部重渲（`--range`）或 Pillow 字幕需要 Pillow | 安装 `render` extra，或安装器加 `--with-render` |
| `web_dependency_missing` | 当前入口无法导入 Playwright 同步接口 | 本机构建的 `dist/ntf` 不含 Playwright，请切换到 Python 安装版。在目标环境安装 `web` extra，或用安装器加 `--with-web`。用 `ntf install-info --require-web` 复查 |
| `web_browser_missing` | 找不到无头浏览器 | 安装 Google Chrome，或执行 `python -m playwright install chromium` |
| `media_tool_missing` | 找不到 `ffmpeg` 或 `ffprobe` | 安装 FFmpeg 并确认在 `PATH` 中；`ntf install-info` 显示实际找到的路径 |
| `subtitle_filter_missing` | 当前 FFmpeg 没有 subtitles 滤镜 | 改用 Pillow 绘制字幕（`subtitle_renderer: pillow`，安装 `render` extra 并提供 `subtitle_font_file`），或换带 subtitles 滤镜的 FFmpeg |
| `text_filter_missing` | Pillow 字幕需要 FFmpeg 的 overlay 滤镜，当前版本没有 | 换带 overlay 滤镜的 FFmpeg |
| `text_font_required`、`font_missing`、`font_invalid` | 绘制文字需要可读取的字体文件 | 指定包含所用字符的字体文件；`ntf install-info --font-file FONT` 可检查 |

## 配置与连接

| code | 原因 | 处理 |
|---|---|---|
| `config_exists` | `config-init` 的目标文件已存在 | 直接编辑该文件，或换一个文件名 |
| `config_format` | `config-init` 只写 JSON；读取 YAML 需要 PyYAML | 用 `.json` 文件名；读 YAML 时安装 `yaml` extra |
| `config_invalid`、`config_version` | 配置文件无法读取或结构不对 | 对照 `configs/` 中的样例检查 `routes`、`connections` |
| `config_credentials` | 配置里直接写了密钥或认证头 | 配置只写环境变量名（`auth.env`、`header_envs`），密钥放 `.env` |
| `route_missing` | 指定的路由不在配置中 | `ntf routes --config FILE` 查看可用路由 |
| `model_missing` | 路由没有写模型 ID | 填写网关接受的精确模型或部署 ID |
| `adapter_unconfigured` | 路由没有选择适配器 | 按网关实际接口填写 `adapter`，不会根据模型名推断 |
| `auth_unconfirmed` | 认证方式仍是 `unconfirmed` | 填写 `bearer`、`header` 或 `none` |
| `capability_unknown` | 能力、参考图上限或 `supports_mask` 未确认 | 按网关约定填写能力；未实测的组合不要标为可用 |
| `connection_missing` | 路由没有可用地址 | 在 `.env` 或环境变量中设置对应的 `*_BASE_URL`，或为连接声明 `codex_provider`；`ntf routes` 显示每条路由的来源和实际读取的 `env_files` |
| `credential_missing` | 认证引用的环境变量没有值 | 在 `.env` 或环境变量中设置；`ntf routes` 的 `credential` 为 `missing` 时就是这个问题。`.env` 按当前目录、源码根目录的顺序读取，安装器装出的 `ntf` 只读当前目录（或 `NTF_ENV_FILE` 指定的文件）；`env_files` 可以核对实际读到了哪个 |
| `codex_config_missing`、`codex_config_invalid`、`codex_provider_missing` | 读不到 Codex 配置，或其中没有指定的 provider、`base_url` | 检查 `~/.codex/config.toml`（或 `$CODEX_HOME`），也可以改用环境变量提供地址与令牌 |
| `connection_invalid`、`url_invalid`、`endpoint_origin` | 地址带了凭据、查询参数，或提交与查询路径指向其他域名 | 地址只写协议、域名和前缀；绝对路径必须与配置地址同源 |
| `connections_format`、`connections_binding` | `--connections-file` 文件格式不对、连接 ID 对不上，或路由没有声明专用的 `auth.env` | 文件需为 `{"connections": {"ID": {"base_url", "credentials": {"api_key"}}}}`，ID 与路由配置一致，路由声明 `auth.env` |

## 生成请求

| code | 原因 | 处理 |
|---|---|---|
| `request_invalid`、`request_format`、`request_kind` | 请求结构不对，或用 `generate` 请求配音 | `generate` 用扁平 JSON：`kind`（`image` 或 `video`）、`route`、`mode`、`prompt`，再加实际需要的参考和参数；配音用 `ntf audio` |
| `route_modality`、`unsupported_mode` | 图片请求用了视频路由，或模式不属于该类型 | 图片模式：`text_to_image`、`reference_to_image`；视频模式：`text_to_video`、`image_to_video`、`reference_to_video`、`first_last_to_video` |
| `mode_inputs` | 参考图、首尾帧与模式不匹配，或 `mask` 用在了 `reference_to_image` 以外 | 图生视频给 `start_frame`，首尾帧给 `start_frame` 与 `end_frame`，参考图模式给 `references` |
| `unsupported_parameter` | 适配器不能发送这个参数，或一次请求要了多个视频 | 删掉该参数；视频每个动作只出一个结果，多个候选拆成多个动作 |
| `parameter_missing`、`parameter_combination`、`parameter_conflict` | 缺少必填参数、组合不被支持，或 `parameters`、`output`、顶层 `duration_seconds` 给了不同的值（路由默认值可被覆盖） | 按路由能力声明调整；同一参数只写一处 |
| `reference_limit`、`reference_order`、`reference_role`、`reference_invalid` | 参考图超过上限、`position` 与数组顺序不一致，或 `role`、`instruction` 不是字符串 | 减少参考图；`position` 从 1 开始，与数组顺序相同；`role`、`instruction` 写成文字 |
| `mask_invalid` | 蒙版不是 PNG，或与第一张参考图尺寸不同 | 用同尺寸 PNG，透明区域为要修改的部分 |
| `path_outside_project`、`reference_missing` | 引用了项目外的文件或读不到 | 先 `ntf import` 导入项目，再用返回的素材 ID 或项目内路径 |

## 执行、续做与重做

| code | 原因 | 处理 |
|---|---|---|
| `submission_unknown` | 提交后没拿到任务 ID，无法确认网关是否受理 | 不要直接重发。先在网关记录或用量中核对；确认没有受理后再用 `ntf run --retry` |
| `retry_required` | 上次尝试失败、结果不明或被中断，命令没有自动重做 | 用 `ntf status` 查看状态。`unknown` 按 `submission_unknown` 核对，其余按错误原因修正，再加 `--retry`；生成请求会产生新费用 |
| `pending_old_input` | 上次提交的远端任务还没取回，这个动作的输入已经改了 | 要原任务的结果时用 `ntf run PROJECT --action ID --poll-only`；要按新输入重做时加 `--retry`，会产生新费用 |
| `action_busy` | 另一个本地进程正在处理这个动作 | 等它结束，用 `ntf status` 查看 |
| `already_complete` | 动作已经完成 | 需要新版本时加 `--force`，会产生新费用 |
| `action_exists` | 动作 ID 已占用，或无法确认历史尝试均未发出 | 先查原动作，已有远端任务用 `ntf run PROJECT --action ID --poll-only` 继续。新增动作换 ID |
| `wait_seconds` | 等待时间无效 | 用有限的非负秒数设置 `--wait-seconds`，不等待时填 0 |
| `plan_restore_failed` | 写入动作状态失败，原工作流也未能恢复 | 暂停执行。若有 `details.backup`，用工程内该备份核对 `workflow.json`，再对照 `state.json` 检查动作和尝试 |
| `audio_synthesis_failed` | Edge TTS 没有返回可用的配音 | 检查网络和 `voice` 名称，按 `details.exception_type` 排查后加 `--retry`；工程里已有的配音不受影响 |
| `no_resumable_task` | 指定动作没有待续取的当前任务，或尝试已变化 | 先用 `ntf ready PROJECT` 看 `resumable`，再核对 `status` 和已登记素材。仅在确认要新生成时才提交 |
| `resume_snapshot` | 请求和指纹不符、通道快照缺失或任务与下载记录无法核对 | 用 `ntf check PROJECT` 定位动作和尝试，从同一份工程备份恢复相应的 `state.json` 记录及 `work/<尝试 ID>/`，再用 `--poll-only` 续取 |
| `missing_storyboard` | 执行 `ntf plan` 时还没有分镜 | 先用 `ntf storyboard PROJECT --file FILE` 保存分镜；只做单个素材时用 `ntf generate` 或 `ntf audio` |
| `plan_missing` | 分镜已保存，还没有生成计划 | 先 `ntf plan PROJECT`，再 `run` |
| `stale_plan` | 项目设置改了，计划已过期 | 重新 `ntf plan`；已提交的远端任务用 `--poll-only` 取回 |
| `manual_action` | 这个动作需要 Agent 先准备输入 | 按动作说明写好输入文件，再继续 |
| `result_not_ready` | 任务还没有可下载的结果 | 稍后 `ntf run` 继续查询 |
| `job_mismatch`、`job_route_mismatch` | 查询返回的任务与记录不符，或路由已被改动 | 保留原记录，核对网关；续查使用原路由快照 |
| `upstream_status`、`upstream_format` | 网关返回了无法识别的状态或结构 | 保留任务 ID，稍后再查；持续出现时核对网关版本 |
| 退出码 2 且状态为 `unknown` | 生成请求在结果不明时中断 | 同 `submission_unknown`：先核对，再决定是否 `--retry` |

## 项目与素材

| code | 原因 | 处理 |
|---|---|---|
| `project_exists` | `ntf init` 的目标目录已有项目 | 直接使用这个项目，或换一个目录 |
| `not_a_project` | 目录里没有 `project.json` | 先 `ntf init`，或检查路径 |
| `storyboard_format`、`duplicate_scene`、`invalid_id` | 分镜结构不对、镜头 ID 重复或含非法字符 | 镜头 ID 只用字母、数字、点、下划线和连字符 |
| `missing_narration`、`missing_visual_prompt`、`missing_video_prompt` | `ntf plan` 发现镜头缺必要字段 | 补齐旁白或画面描述，或改用已有素材、静音／原声策略 |
| `missing_input`、`unknown_asset` | 引用的素材或分镜字段不存在 | 用 `ntf status` 查看实际素材 ID 与镜头 ID |
| `asset_modified` | 已登记的素材在磁盘上被改动 | 用 `ntf import` 登记新版本，不要直接覆盖文件 |
| `absolute_path`、`missing_edit_source` | 移交时仍有机器专用路径或缺少可编辑源 | 保留工程内的原件、页面、配乐脚本、字体或请求文件，用相对路径引用 |
| `render_modified`、`history_input_modified`、`missing_history_input` | 交付文件、快照或历史素材被覆盖或遗失 | 按对应版本找回原文件，以新路径保存修订素材 |
| `cache_parameters` | 容量为负，或直接执行了没有目标容量的回收 | 先用 `ntf cache PROJECT --max-bytes N` 预览，确认后再加 `--apply` |
| `flac_unavailable`（合成提示） | 当前 FFmpeg 缺少 FLAC 读写支持，新声音缓存使用 WAV | 本次成片可继续使用。要缩小后续缓存，请换用支持 FLAC 编解码和封装的 FFmpeg |
| `cache_format` | 待登记的镜头片段扩展名异常 | 检查当前 CLI 版本和本次合成的临时片段，保留原件并重新合成 |
| `cache_directory`、`cache_changed` | 共享目录指向链接，或共用文件在合成期间发生变化 | 核对工程内的 `cache/segments/` 和 `ntf cache PROJECT`，停止其他写入后再合成 |
| `storage_invalid`、`storage_unreadable` | 工程记录、目录或权限不足以盘点 | 检查读取权限和工程文件，运行 `ntf check PROJECT` |
| `storage_render_missing` | 指定的合成 ID 不在工程里 | 用 `ntf trace PROJECT` 找到需要检查的版本 |
| `missing_asset`、`missing_render_file` | 素材或该版合成文件缺失 | 按 `issues[].details.source` 找回原文件，核对项目相对路径后重跑 `check` |
| `missing_snapshot` | 该版缺少输入快照 | 保留时间表，按需从备份恢复同一版的 `inputs.json` |
| `empty_selection` | 采用时没有指定素材 | 用 `ntf select` 指定实际存在的素材 |
| `selection_index` | `generate` 的 `select_index` 超出本次返回的候选数 | 改成有效序号，或之后用 `ntf select` 采用 |
| `output_exists`、`output_input_collision` | 输出已存在、会覆盖制作输入或无法核实旧目录 | 换一个新的输出目录。抽帧时可从 `details.references` 和 `details.unreadable_records` 查找引用或无法核对的记录 |
| `frames_restore_failed` | 抽帧目录替换和回退均失败 | 从 `details.backup` 核对并取回原帧，保留目标位置后来写入的文件 |

清理预览没有预期的文件时，先查 `protected`、`blocked_renders` 和 `unreadable_records`。新版本成功登记后通常已自动移除临时文件。`referenced` 表示仍有引用，`modified` 表示文件比完成时的时间表更新，`linked` 表示有硬链接。遇到 `render_modified` 先用 `ntf check PROJECT --portable` 核对历史版本。若 `cleanup.issues` 非空，确认成片可用后可重新运行 `ntf clean PROJECT --render ID` 预览。

## 合成

| code | 原因 | 处理 |
|---|---|---|
| `unknown_field` | 输出字段疑似拼错 | 核对 `details.path` 和 `details.suggested`，如将 `widht` 改为 `width` |
| `subtitle_invalid`、`subtitle_overlap` | 字幕格式错误或同轨重叠 | 格式错误按 `details.line` 修正时间行，重叠提醒按开始和结束秒数核对画面 |
| `media_decode_failed` | 所选的音视频流无法完整解码 | 按 `decode_stream_indices` 和 `decode_error.details.stderr` 核对文件是否损坏或缺解码器，必要时重新导出 |
| `compose_invalid`、`compose_unsupported` | 合成清单的字段或取值不对 | 按 `message` 中的字段名修正；清单写法见 compose Skill 的 `manifest.md` |
| `narration_would_be_truncated` | 镜头时长短于实际旁白 | 加长镜头，或用 `ntf timing` 按实测旁白回填时长 |
| `visual_too_short`、`visual_gap_unplanned` | 画面比该镜的旁白或镜头时长短 | 按 `details` 里的秒数补画面或调整时长；需要停在末帧时，在最后一个画面写 `"hold": true` |
| `native_audio_missing` | 镜头用了 `audio_policy: native`，所选视频都没有声音 | 换带声音的视频，或把 `audio_policy` 改为 `silent`、`edge_tts` |
| `transition_too_long`、`transition_narration_overlap`、`transition_subtitle_overlap`、`transition_text_overlap` | 转场太长，或与旁白、字幕、配字重叠 | 缩短转场，或调整旁白开始时间与字幕时段 |
| `text_does_not_fit` | 字幕或配字比画面还高 | 调小字号或缩短文字 |
| `media_duration_unknown` | 读不到视频或旁白时长 | 用 `ntf inspect --decode` 检查该文件是否完整 |
| `render_duration_mismatch` | 视频轨时长与时间表不符 | 若旧版含一两帧的片段，升级到 0.17.1 或更高版本后重新合成。仍有偏差时，用 `--keep-intermediates` 核对镜头时长、素材和变速参数 |
| `timing_audio_missing` | `ntf timing` 按实测回填时，`details.scene_id` 这一镜还没有配音 | 先 `ntf run PROJECT --kind audio`；只想估算时长时用 `--mode estimate` |
| `timing_requires_split` | 有镜头超过 `--max-seconds` | 先拆分镜头，再回填时长 |

## 网页动画

| code | 原因 | 处理 |
|---|---|---|
| `web_page_invalid` | 页面不在项目内，或找不到 `index.html` | 把页面目录放进项目，`--page` 用项目内相对路径 |
| `web_page_not_ready` | 页面没有提供 `window.render(t)`，或 `window.READY` 一直不为 true | 按 compose Skill 的代码动画骨架补齐约定 |
| `web_page_error` | 页面脚本报错或资源加载失败 | 修正脚本；字体和图片放在页面目录内 |
| `web_render_parameters` | 参数越界 | `--dpr` 1–3，`--subframes` 1–8，`--shutter` (0, 1]，`--grain` 0–40 |
| `web_patch_base` | 局部重渲的页面、画幅、帧率、时长或渲染参数与已采用的版本不一致 | 核对采用位和 `details`，沿用原设置，或去掉 `--range` 重新渲染整片 |
| `web_render_mismatch` | 导出视频与计划的画幅、帧率、时长或音轨不符 | 检查项目输出设置、`window.DUR` 和命令行指定的参数 |
| 预览返回 `deterministic: false` | 画面不只由时间决定 | 按 `nondeterministic` 列出的时刻，查跨帧状态、随机数、实时时钟或晚到的资源 |

## 代码合成配乐

| code | 原因 | 处理 |
|---|---|---|
| `score_parameters` | 脚本不在项目内、没有 `score(S)` 或 `DUR`、音名或和弦写错、总线参数越界，或没往任何总线放声音 | 按报错修脚本；`DUR` 也可用 `--duration` 指定；音名写成 A3、C#4、Eb2 或 MIDI 数字 |
| `score_failed` | 脚本运行时报错 | 报错里带异常类型和信息，修正后重跑 |
| `media_command_failed`（来自 `score`） | FFmpeg 混音或母带失败 | 看 `details.stderr`；FFmpeg 需 4.4 以上（`amix` 的 `normalize` 选项） |

## 审片

| code | 原因 | 处理 |
|---|---|---|
| `diff_snapshot_missing`、`diff_modified`、`diff_invalid` | 缺少可核对的版本输入或时间表 | 恢复对应的 `inputs.json` 和 `timeline.json`，只有窗口时可用 `trace` |
| `reuse_render_missing`、`diff_scene_missing` | 基准版或预期镜头 ID 找不到 | 用 `ntf trace PROJECT` 列出版本，再核对该版镜头 ID |
| `trace_parameters`、`trace_render_missing`、`trace_no_match` | 没有指定正确的版本或时间窗口 | 先用 `ntf trace PROJECT` 核对版本，再加 `--render ID` 对镜头表。结束秒数不属于该镜头 |
| `trace_timeline_missing`、`trace_input_invalid`、`trace_mismatch` | 时间表缺失，或快照与登记的镜头、素材不匹配 | 恢复同一版本的 `timeline.json` 和 `inputs.json`，不要把当前选片填回历史版本 |
| `preview_parameters`、`preview_render_missing` | `--render` 值为空、参数组合冲突，或指定的合成 ID 不存在 | 用 `ntf trace PROJECT` 核对 ID 和脚本变量。选择已登记版本用 `--render ID`，指定最终文件用 `--video FILE`，不要同时传入 |
| `preview_timeline_mismatch` | 指定版本的镜头窗口、时间表或成片与登记不符，或外部时间表与最终文件或分镜不匹配 | 用 `ntf trace PROJECT --render ID` 核对镜头顺序和时点，用 `ntf check PROJECT --portable` 核对原件。后处理成片请选用对应的时间表 |
| `sheet_parameters`、`review_parameters` | 时段、帧率或选帧方式冲突 | 用片内秒数，结束晚于开始。剪点用 `--cuts` 单独看。只按事件取帧时省去 `--fps` |
| `compare_parameters` | 对比的输入、时刻、区间或选项不匹配 | 同步回放需要两个视频，各写 `FILE@秒数`，时刻早于片尾，并去掉 `--at`、`--overlay`、`--columns` 和 `--font-file`。提示超出帧数或像素上限时，缩短 `--window` 或减小 `--cell-width` |
| `sheet_events` | 事件备稿有误或窗口内没有事件 | 核对 `events[].time`。按镜号定位时传本版 `--timeline`，检查 `scene` 仍存在，`offset` 小于镜长。窗口用全片秒数，`crop` 用 0–1 比例，见[示例](tutorial.md#4-看出片子哪里不对) |
| `sheet_budget` | 指定事件和窗口边界放不下 | 按 `details.required` 调大 `--budget`，超过 600 则分段 |
| `sheet_too_many_frames`、`review_too_many_samples` | 固定抽帧超过 600 帧或自动扫描超过 18,000 个采样时点 | 降低 `--fps` 或按 `--start`、`--end` 分段。降低输出预算不减少扫描次数 |
| `review_audio_stream` | 所选文件流不是音轨，或原片没有声音 | 用 `ntf inspect FILE` 核对 `audio_streams[].index`，只需画面时加 `--no-audio` |
| `review_timing` | 导出文件的帧数、显示时间或声音时长与区间不符 | 先用 `inspect --decode --all-streams` 核对原片，查看错误详情，再检查 FFmpeg 编码和时间基支持 |
| `review_decode` | 源视频解码不完整、画幅改变或 FFmpeg 缺少输出编码器 | 用 `inspect --decode` 核查，查看 `details.stderr`。画幅改变时分段检查，精简版 FFmpeg 确认支持 ppm |

## 不算错误、但值得注意

- `trace` 的 `inputs.exists` 为假时，只能查到镜头窗口。素材的 `exists` 为假时，按快照相对路径找回原件。

- `inspect --scan` 报告的冻结、低运动、黑场和静音只是提示。静态画面和有意停留同样会出现，结合设计判断。
- `web-render --grain` 会让文件大幅变大：实测一段 7 秒 720p 画面从 42 KB 变成约 57 MB，合成重新编码后仍约 28 MB。用法见 compose Skill 的 `motion-craft.md` 第 9 节。

## 通道错误类别

`details.diagnostic.category` 的取值：

| 类别 | 含义 | 建议 |
|---|---|---|
| `authentication` | 认证被拒绝 | 检查凭据是否有效、认证头格式是否符合网关约定 |
| `permission` | 凭据没有该模型或操作的权限 | 核对模型、分组和通道权限；例如没有权限的模型 ID 会返回 403 |
| `quota` | 额度不足 | 核对凭据额度与计费限制 |
| `rate_limit` | 频率或并发受限 | 参考 Retry-After 等待或降低并发，再决定是否新建请求 |
| `invalid_request` | 请求参数被拒绝 | 按错误中的参数名修正 |
| `content_rejected` | 内容或素材被拒绝 | 查看服务给出的拒绝原因 |
| `model_unavailable` | 模型不可用 | 核对精确模型 ID 和网关的模型映射 |
| `resource_not_found` | 404 | 用请求 ID 核对网关命中的渠道和路径；仅凭 404 不能确定根因 |
| `unsupported_operation` | 操作或格式不受支持 | 核对路径、方法和请求编码 |
| `upstream_failure` | 服务端故障 | 先核查已有任务或用量，确认状态后再决定是否重新提交 |
| `request_timeout`、`connection_error` | 等待超时或连接中断 | 生成请求先核查，查询和下载可继续已有任务 |
| `dns_error`、`tls_error` | 域名解析或证书失败 | 检查域名、DNS、代理和证书信任配置 |
| `redirect` | 接口要求跳转，未自动跟随 | 核对配置的地址与路径 |
| `invalid_response`、`invalid_media` | 响应或媒体格式不符合约定 | 保留任务 ID，核对网关记录；已取得结果时优先恢复下载 |
| `task_failed` | 远端任务明确失败 | 查看失败原因再决定后续处理 |
| `business_error`、`http_error` | 其他业务错误或未归类的 HTTP 错误 | 结合错误码、正文和请求 ID 核对网关记录 |
| `local_io`、`local_error` | 结果已返回，本地处理失败 | 检查输出目录权限与磁盘空间，复用已取得的结果 |
