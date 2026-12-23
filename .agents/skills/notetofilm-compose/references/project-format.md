# 当前项目文件

按当前任务查相应字段。只分析已有文件、比较候选或讨论创意时无需新建项目。NTF 项目使用 JSON，`schema_version` 为 `1`。JSON 中不要填写凭据。读取用户实际文件，不从旧对话补写项目事实。

| 文件 | 正式内容与写入方式 |
|---|---|
| `project.json` | 项目 ID、`brief`、默认声音与输出设置。初始化用 `ntf init`；材料 Agent 更新已知说明，保留其他字段。 |
| `sources/index.json` | 材料 Agent 维护来源 ID、文件相对路径或链接、原文位置。 |
| `materials.md` | 材料 Agent 写可讲内容、来源、原图与缺项。 |
| `storyboard.json` | 导演 Agent 写正式镜头与旁白；通过 `ntf storyboard PROJECT --file FILE` 保存并生成阅读版。 |
| `workflow.json` | 当前具体动作与直接依赖。用 `ntf plan` 生成，或用 `--file` 提交明确计划。 |
| `state.json` | 命令登记动作、尝试、素材、采用关系与成片。不要由多个 Agent 各自读改写整份文件。 |
| `assets/` | 项目实际使用的素材。保留已登记的文件，替换时登记新版本。 |
| `work/` | 请求与处理中间文件。字幕、页面资源等可能仍由工程直接引用，移交前按引用核对。 |
| `cache/segments/` | 工程内共享的无声画面 MOV 和镜头声音 FLAC 或 WAV。可用 `ntf cache` 查看每个文件的引用和状态。 |
| `renders/<ID>/` | 每次合成的 `inputs.json` 和 `timeline.json`，实际编码后另有视频。保留旧结果。 |

## 哪份文件用来改

用途、观众要达到的结果、用户指定的条件可记在 `project.json` 的 `brief` 或已有备稿中。正文和时间线各找一份实际驱动制作的源。标准分镜走 `storyboard.json`。自写工程沿用原有布局，新项目可把脚本和清单放在 `edit/`、页面与本地资源放在 `animation/`。这些目录按需创建，CLI 不依赖这些名称。

`inputs.json` 保存当时的分镜、选片与已解析的合成清单。直接用 `compose --manifest FILE` 且文件在项目内时，另存可选的 `manifest_path` 相对路径。旧快照、计划动作和项目外清单可能没有这个字段。`timeline.json` 记录这一版的镜头窗口。用 `ntf trace PROJECT --render ID` 查历史，修改实际的脚本或源清单后另出新版。

`state.json` 的 `renders[ID]` 可带 `artifact_sha256`（快照、时间表、成片、字幕及分轨）和 `subtitle_sha256`（合成采用的字幕源文件），按项目相对路径记录。实际编码后另有 `segment_cache`，按固定镜头 ID 记录可复用片段。项目仍用 schema 1。

`segment_cache` 中 `format: 2` 的条目分别保存 `video_key`、`audio_key`（有效输入和处理参数）、`video_path`、`audio_path`（工程相对路径）及两份文件摘要。可选的 `audio_format` 与声音文件扩展名一致，取 `flac` 或 `wav`。0.16 的记录省略此字段，按 WAV 读取。缓存格式不参与声音输入指纹，内容相同的文件只保存一份。`cache/segments/` 缺失时仍可查历史、播放成片，重新合成需要对应原件。旧格式的 `picture.mov`、`scene.mov` 仍在 `renders/<ID>/segments/scene_0000/` 等目录，按旧版登记校验后使用。

`renders/<ID>/segments/` 下的合成临时文件默认在成功登记后移除。用 `--stems` 导出的 WAV 属于交付文件。调试可加 `--keep-intermediates`。整理工程先用 `ntf storage PROJECT` 盘点，`ntf clean PROJECT` 预览临时文件，`ntf cache PROJECT --max-bytes N` 单独预览回收共享文件。

额外拼接、混音或加字幕时，在现有说明里记下采用文件、对应时间表、源合成 ID 和后期入口。移交保留项目相对路径和实际依赖，不用复制一份分镜或把外部凭据放进项目。

## 制作输入

图像和视频的新尝试在 `state.json` 以可选字段 `submission_started` 记录是否已进入提交请求的传输步骤。已有项目可直接读取，旧尝试的提交状态依据任务 ID、返回结果、登记素材和错误诊断判断。

使用标准分镜时，`scenes[].id` 是固定镜头 ID，数组位置表示顺序。正式旁白维护在 `narration`，阅读版由它生成。分镜驱动的工作流改稿后再次 `ntf plan`。

标准分镜和合成清单都可在镜头上写 `native_subtitles_path`，指向以镜头起点计时的原声字幕文件。没有显式指定镜头 `duration_seconds` 时，`tail_seconds` 可在推算出的窗口末尾增加非负秒数，省略或填写 `null` 时按 0 处理。若画面素材不够长，需补足画面或在最后一个画面上明确允许 `hold: true`。已经指定镜头总长时，以该总长为准。

已有图音或自写脚本可通过 `ntf compose PROJECT --manifest FILE` 直接合成。清单独立提供镜头和媒体时，无需另写一份分镜。若使用 `storyboard_ref`，需有对应分镜。改稿时同步实际使用的正文、配音和清单，保留动作 ID、素材引用及最终文件对应的时间表。设计备稿模板和示例编号均可自定。

镜头字段分四组，时间单位为秒。

- 每镜都可用：`id`、`narration`、`speech_text`（朗读稿）、`screen_text`；声音策略 `audio_policy`：`edge_tts`（默认，按 `narration` 配音）、`native`（不配音，只用视频原声）、`mix`（配音加原声）、`silent`（无声），配音参数 `voice`、`rate`、`volume`、`pitch` 不写时用项目默认值；`duration_seconds` 是这一镜的合成窗口，也就是它在成片里占的长度，对所有镜头生效，短于旁白会被拒绝（`narration_would_be_truncated`）；不写时有旁白的镜头按旁白结束时刻定，没有旁白的视频镜头按视频长度，没有旁白的静图镜头必须写（否则报 `duration_required`）；已有配音用 `audio` 引用。
- 需要生成图片时（`visual_type` 缺省为 `still`，整镜用这张图）：`visual_prompt`、`references`（参考图列表）、`image_route`、`image_output`。
- 生成视频时：`visual_type` 写 `video`，`video_prompt`（不写时沿用 `visual_prompt`）；`video_mode`：`image_to_video`（默认，先按 `visual_prompt` 出首帧，已有首帧时写 `start_frame`）、`text_to_video`、`reference_to_video`、`first_last_to_video`（`start_frame` 和 `end_frame` 都要写，不自动出首帧）；`video_parameters` 是发给通道的生成参数，请求的片长写 `video_parameters.duration_seconds`；`reference_to_video` 的参考图写 `video_references`（不写时用 `references`）；`route`、`hold`。
- 已有画面直接用：`visuals`（素材引用列表，写法见下文）。写了 `visuals` 的镜头不生成图片和视频，`ntf plan` 只给它排合成。

`source_id` 表示原始资料；`asset_id` 表示可制作媒体。原图采用时先 `ntf import`，使用返回的素材 ID；不要把来源 ID 填成图像素材 ID。文件先导入项目再引用，不把外部绝对路径和临时下载地址写进正式分镜。

制作输入可引用 `{ "asset_id": "实际ID" }`、`{ "selection": "s01.image" }`、`{ "path": "assets/项目内文件.png" }`，或 `{ "storyboard_ref": { "scene_id": "s01", "field": "narration", "default": "" } }`。命令在执行前解析。多参考图使用有序对象列表，并保留 `position`、`role` 与 `instruction`；首尾帧独立记录。

素材 ID 与镜头 ID 不相互代替。一份素材可以被多镜复用，新候选不覆盖旧文件，采用关系通过 `ntf select` 更新。导入文件与原材料复制应留在项目目录内。

阅读版镜头展示01、02等连续顺序，正式id仍用于动作和素材引用。章节与方向说明可保留在分镜的扩展字段。需要运行代码实际加入定时文字时使用text_overlays：text、start_seconds、end_seconds、position；screen_text本身是导演要求，不自动推断文字出现时点。采用的配音自带逐句字幕；画面上已经写着同一句话的镜头可设 `subtitles: false` 不显示字幕。

素材引用中的media_duration_seconds是实测来源长度；visuals[].duration_seconds是明确要求使用的剪辑长度。二者独立，模型多返回一帧不应自动扩大镜头窗口。独立旁白的narration_start_seconds控制镜内开始时间；使用现成audio对象时在audio.start_seconds设置。

视频视觉项可选 source_duration_seconds 与 speed，分别约束源区间和播放速度；speed=fit 将完整源区间适配到输出窗口。镜头 transition 是进入该镜头的重叠转场，会影响后续全片时点；以实际合成时间表为准。动效清单作为制作输入保存在工作文件中，ntf motion 的结果仍登记为普通视频素材，可由 visuals 引用，无需改变项目 schema。
