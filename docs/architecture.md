# 工作原理

NoteToFilm 由三部分协作：Agent 做判断，Skill 提供方法，NoteToFilm CLI（`ntf`）执行并记录。本文说明三者的分工、一条片子从材料到成片经过哪些步骤、项目里每个文件管什么，以及几项关键设计的理由。命令参数见[命令说明](../shared/commands.md)，项目字段见[项目文件](../shared/project-format.md)。

## 三层分工

| 层 | 位置 | 负责 | 不负责 |
|---|---|---|---|
| Agent | 用户使用的客户端（Codex、Claude Code 等） | 读材料、定叙事和画面、写分镜、挑素材，按任务选择观察方法并判断观看效果 | 直接改写 `state.json` |
| Skill | `.agents/skills/` 七个目录 | 告诉 Agent 每个阶段怎么判断、常见做法和取舍、什么时候用哪条命令；附带少量只读媒体的诊断脚本，在 Agent 当前的 Python 里运行 | 写项目文件、调用模型通道 |
| `ntf` | `runtime/notetofilm_cli/` | 维护项目状态、调用模型通道、处理媒体、合成和导出审阅材料 | 判断内容是否合格 |

`ntf` 给出能力和查看提示，例如 `inspect --scan` 标出冻结和静音、`web-render --text-check` 标出文字出界，是否合格由 Agent 依据设计判断。Skill 不设 hook 或强制门禁。

七个 Skill 的职责见[技能布局](skill-layout.md)。导演先从用途推导观看结果，再挑制作方法。同一段停留，跟做教学可能需要它读清反馈，强调连贯动作时则可能暴露缺帧。CLI 提供时点、素材和检查结果，Agent 结合目标与实片决定是否调整。

## 用正式分镜制作成片

```text
材料 ──prepare──▶ sources/、materials.md
                     │
               direct│ 写正式分镜
                     ▼
        ntf storyboard ──▶ storyboard.json（+ views/ 阅读版）
                     │
                     ▼
            ntf plan ──▶ workflow.json：每镜的 <镜头>.audio / .image / .video 动作 + film.compose
                     │
          ntf ready / status   查看哪些动作可执行、缺什么输入
                     │
                     ▼
             ntf run ──▶ 提交 → 查询 → 下载 → 登记素材 → 写入采用位
                     │        （image、video 走模型通道，audio 走 Edge TTS）
          ntf select   需要时改选候选
                     │
                     ▼
  film.compose / ntf compose ──▶ renders/：MP4、时间表、字幕
                     │
  ntf inspect / clip / proxy / sheet / compare / preview / serve   审片
                     │
          ntf normalize   交付前校准响度（仅单音轨成片）
```

`ntf normalize` 只保留第一条视频和第一条音轨，其他音轨和内封字幕不会进入输出。双音轨或内封字幕的成片，在合成清单中设置 `output.audio_loudness_lufs`，由合成阶段处理响度。

不走整套流程也可以：`ntf generate`（单次生图或生视频）、`ntf audio`（单段配音）、`ntf motion`（参数化动效）、`ntf web-render`（网页动画）、`ntf score`（代码合成的配乐与音效）各自登记素材，再用显式合成清单交给 `ntf compose`。使用正式分镜驱动计划时，改稿后重新 `ntf plan`。自写工程用实际脚本和清单接续，交付时保留与最终文件对应的来源和时间。

### 独立审片

`compare --window` 对两个视频分别读取原帧显示时间。以用户指定的事件为相对零点，在两边都有画面的区间合并换帧时刻。每一步列出两边当时正在显示的帧。离线页面只携带选定区间的缩图、标签、时间和可选的声音。音轨按各自首帧时钟截取，和 `clip` 使用相同的起点换算。

`inspect --anomalies` 用视频的显示时间定位画面变化和声音中断。`clip` 和 `proxy` 沿用同一时间基准，导出后再从文件读回帧时间，与原片逐帧核对。媒体和对应的 JSON 映射保存在指定位置，不登记为工程素材，也不改变采用关系。正式合成继续引用原素材。

## 项目里有什么

`ntf init` 创建基础目录、项目设置和状态。其他文件按制作方式陆续产生。项目放在用户指定的目录，与源码分开。

| 路径 | 内容 | 谁写 |
|---|---|---|
| `project.json` | 项目 ID、制作说明 `brief`、默认声音、输出画幅与帧率、默认路由 | `ntf init`、`ntf settings`；Agent 可补充说明 |
| `sources/`、`materials.md` | 原始资料、来源索引、可讲事实 | Agent（prepare） |
| `storyboard.json`、`views/` | 唯一正式分镜；阅读版 | Agent 写文件，`ntf storyboard` 校验保存 |
| `workflow.json` | 当前动作及依赖 | `ntf plan`，或提交明确计划 |
| `state.json` | 动作状态、尝试、素材、采用关系、成片记录 | 只由命令写 |
| `assets/images`、`assets/videos`、`assets/audio`、`assets/layouts` | 实际取得的媒体 | 命令登记 |
| `work/` | 任务记录与中间文件。移交前先查有无字幕、脚本等仍被引用的输入 | 命令或 Agent |
| `renders/` | 按合成 ID 保存输入快照、时间表，编码后另有视频 | `ntf compose` 或合成动作 |

几个概念之间的关系：

- **动作（action）**：一项具体工作，如 `s03.image`。`needs` 列出它依赖的动作。
- **尝试（attempt）**：动作的一次执行，记录请求、路由快照、远端任务 ID 和结果。重做会新增尝试，旧尝试保留。
- **素材（asset）**：登记过的媒体文件，有固定 ID。新候选不覆盖旧文件。
- **采用位（selection slot）**：如 `s03.image`、`web.s02`，指向当前采用的一个或多个素材。合成清单引用采用位，换素材只改采用关系。
- **合成记录（render）** 包括预排和编码完成的版本。`rendered` 标明是否编码，采用哪一版由交付记录确定。

### 只读检查与预排

`ntf check PROJECT` 读取工程记录，核对素材摘要和引用。传入 `--manifest FILE` 时，检查和合成共用媒体探测与时间表计算。检查只在内存中计算。需要留下输入快照和时间表时，用 `compose --plan-only` 创建预排版本。查看可执行动作时，`status` 和 `ready` 会刷新动作状态。

### 从成片回到工程

`ntf trace PROJECT` 只读列出版本。指定 `--render ID` 看镜头窗口，加 `--at SECONDS` 或 `--scene SCENE` 展开当时的输入。时间按该版 `timeline.json`，素材按同目录 `inputs.json` 中已解析的清单。即使项目搬家或后来换过采用位，也能用当时的项目相对路径找文件。若快照缺失，只列镜头窗口。

直接合成时，CLI 把项目内清单的相对路径记为快照里的可选 `manifest_path`，供下次查找。旧快照不补写。清单可由脚本生成，外部后期也能改动时间轴，交接还需说明最终文件、相应时间表和实际可编辑的源。见[交接摘记](../.agents/skills/notetofilm-workflow/assets/handoff.template.md)。

### 返修与复用

`impact` 在内存中执行与工作流刷新相同的输入和依赖判断，再列出待选片、待续查等事项。`diff` 用历史快照的素材身份和时间表的实际窗口比较两版。字幕和叠字先换算成镜内秒数，前一镜延长时，后续镜头只报告位置变化。用清单预判时与合成共用预排和缓存检查逻辑。

`--reuse-from` 按固定镜头 ID 匹配两条轨道。无声 H.264 画面按实际画面输入、裁切、变速、窗口、画幅和帧率匹配。48 kHz、16 位双声道声音按镜头长度、声音策略、保留的原声窗口和音量、旁白文件、起点及音量匹配。命中时校验文件内容。硬切按顺序读取两条轨道，重叠转场对画面和声音采用同一窗口。独立原声轨仍按原片窗口制作，背景混音与字幕按新版处理。

成功合成后，工程在 `cache/segments/` 按内容共享画面 MOV 和声音文件。新声音采用 FLAC 5，统一每块 4608 个采样，避免硬切列表沿用首段解码参数后丢失较大的音频块。旧 WAV 可继续沿用。FFmpeg 的编解码器和文件读写能力由本机能力表分别确认，缺少任一项时新声音保存为 WAV。版本记录使用相对路径。命中时直接使用共用文件，未指定复用版本时仍可从原件重新渲染。旧版组合 MOV 可按原有规则校验并抽取轨道，旧文件保留原位。共享缓存不属于交付文件。移交时可在原件齐全的前提下省去可重建缓存。

镜头内的画面片段和全片硬切列表均按时间表指定拼接边界。只有一两帧的 H.264 片段与长片段的解码起点可能不同。含这类短片段时，复制视频流的同时按包顺序生成连续的解码时间戳（DTS），按原有显示顺序对齐显示时间戳（PTS）。旧缓存仍可复用。

硬切时，同格式声音直接按列表拼接。WAV 和 FLAC 混排时先分别解码，顺序拼成临时的 `segments/mixed_full.wav`。两种路径都以采样数校正全片尾端。转场继续逐镜解码并交叉淡化。正式 MP4 只在最后编码 AAC，交付分轨保持 WAV。

### 合成文件的保留范围

`compose` 和计划内的合成动作先编码并核对成片，登记输入、时间表、输出和镜头缓存后，再按本次镜头数量、转场、双音轨和字幕处理步骤移除临时文件。失败时保留现场。需要排查成功合成的过程时加 `--keep-intermediates`。底层 Python 媒体函数单独运行时不负责工程清理。

`storage` 和 `clean` 共用同一份文件分类。旧工程只在显式执行 `clean --apply` 时删除候选项。它核对已登记合成的目录、成片和时间表，排除已知输入引用、链接、更新过的文件和未知文件。外部脚本和动态引用需另外核实。

### 动作状态

动作状态依次为 `pending`、`submitted`、`waiting_download`、`complete`，异常时为 `failed`、`unknown`（付费请求结果不明）或 `interrupted`（本地中断）。

普通执行以 `workflow.json` 为准。重新规划只替换当前动作与依赖，`removed` 给出移出的动作 ID。`--poll-only` 从 `state.json` 找每个动作仍待续取的当前尝试，在工程锁内核对请求指纹和通道快照，使用原任务 ID 查询或继续下载。已移出的动作仍可续取，结果登记在原尝试下。新计划输入已变、依赖尚未满足或动作已移出时，保留当前采用关系。

## 模型通道

```text
路由配置（configs/*.json）
  route：模型 ID、适配器、能力声明
  connection：地址与认证的来源
        │
        ▼
适配器（adapters/）：openai-images、newapi-video、ark-video、gemini-veo
        │ submit → poll → fetch
        ▼
公司网关
```

- 能力按路由、按模式声明，未确认的模式和参数在发出请求前就会被拒绝。
- 地址依次取连接配置里直接写的 `base_url`、环境变量、即时读取的 Codex 配置；密钥取认证引用的环境变量或 Codex 配置的令牌。没有设置的环境变量从 `.env` 补齐，读取顺序见[地址与凭据的来源](company-protocols.md#地址与凭据的来源)。
- 每次尝试冻结路由快照（含地址，不含令牌），续查时使用原地址。

协议细节见[通道配置说明](company-protocols.md)。

## 模块与媒体处理

| 模块 | 命令 | 做法 |
|---|---|---|
| `compose.py`、`timing.py` | `compose`、`timing` | FFmpeg 拼接图片与视频、裁切变速、转场、混音；H.264（CRF 20）＋ AAC；按实测配音定片长，并给代码动画导出镜头窗口与逐词时间（`timing --js`） |
| `storage.py` | `storage`、`clean`、`cache` | 文件大小、版本占用、临时文件预览、合成收尾和共享缓存回收 |
| `revision.py`、`segments.py` | `diff`、`--reuse-from` | 比较版本和预排、校验镜头缓存 |
| `audio_post.py` | `compose` 的声音后期 | 混入多层背景声、旁白让位，处理成片响度 |
| `text_overlay.py` | `compose` 的字幕与配字 | FFmpeg subtitles 滤镜或 Pillow 逐帧绘制；也可内封为字幕轨 |
| `motion.py`、`motion_render.py` | `motion` | Pillow 绘制参数化图层与关键帧 |
| `web_render.py` | `web-render` | Playwright 驱动 Chrome 或 Chromium，调用页面的 `render(t, frame)` 逐帧截图；`frame.time` 是名义帧时刻，开子帧时页面据此选镜头；文字检查由 `data/text_hook.js` 采集 |
| `frames.py` | `frames` | 把采用的视频片段抽成 `000.jpg` 起编号的帧序列，供代码动画页面按需取帧 |
| `synth.py` | `score` | 只用标准库合成乐器、音效与环境声；总线滤波、混音、母带与限幅交给 FFmpeg |
| `sheet.py`、`compare.py`、`inspection.py` | `sheet`、`compare`、`inspect` | 按时间抽帧拼联系表；多画面并排、叠合与局部放大；探测、全量解码、冻结与低运动（可标有意停留）、剪点与镜长、黑场（区分全黑与深色有内容）与停顿检测（区分极低电平与全声道零样本）；倍频程平衡、重拍前凹陷与波形频谱图 |
| `changes.py`、`review_frames.py`、`review_sheet.py` | `inspect --changes`、`sheet --adaptive/--changes/--events` | 按视频帧的显示时间定位，在长边最多 768 像素的画面上找变化，回到原帧裁切放大 |
| `compare_playback.py` | `compare --window` | 按同一事件对齐两版视频，用 `data/compare.html` 生成可逐帧查看的离线回放页 |
| `anomalies.py` | `inspect --anomalies` | 逐帧定位短暂的画面变化和音轨中断 |
| `review_media.py` | `clip`、`proxy` | 按原片时间导出短片、区间声音和整片代理，附时间映射 |
| `loudness.py` | `normalize` | 双遍 loudnorm；复制第一条视频，只处理第一条音轨 |
| `preview.py`、`review_server.py` | `preview`、`serve` | 导出审阅页；本地服务支持拖动进度 |
| `project_check.py`、`trace.py` | `check`、`trace` | 只读核对工程、素材与合成清单；从历史合成定位镜头与输入 |
| `config.py` | `routes`、`config-init` | 读取路由配置、连接来源 |
| `capabilities.py`、`http_diagnostics.py`、`adapters/` | `run`、`generate`、`audio` | 发出请求前核对能力声明，转换各通道协议，归类通道返回的错误 |
| `project.py`、`workflow.py`、`runner.py`、`usage.py` | `init`、`plan`、`run` 等 | 项目文件、计划生成、执行与登记 |
| `cli.py`、`media.py`、`io.py`、`errors.py` | 全部命令 | 解析参数并输出 JSON，调用 FFmpeg 与 ffprobe，读写文件，提供稳定的错误码 |

### 如何选择审片画面

Agent 可以直接使用客户端支持且获准的音视频读取能力，也可借助本地工具。审看已有媒体无需先建项目或转成图片。构图差异适合并排看，动作与节奏要有时间上下文，听感要有实际声音。技术检查和工程追溯由 CLI 提供测量与记录。

固定间隔联系表可概览不同时刻的画面。自动选帧把查看机会分散到时间轴上，兼顾首尾、镜头起点和变化较大的时刻。局部对照优先选容易放大查看的区域。事件由人或 Agent 在独立备稿里指定，优先级高于自动选帧。即使两个状态看起来完全一样，也能对照预期检查是否漏掉了动作。

变化分析按 16×16 像素分块。先比较 RGB 三通道中差异最大的通道，用强变化像素密度和块内平均色差找小目标和大面积换色。对较弱的变化用亮度结构相似度（SSIM）补查细线和字形。合并相邻变化块，裁区留一格边距。全画面变化较大时看全景。采样之间若一直没有明显变化，也会与较早的画面比较，捕捉逐渐积累的变化。报告给出的是两个观察时刻，实际变化可能发生在两者之间。

## 分发形态

NoteToFilm CLI 的命令为 `ntf`，Python 发行包、插件 ID 和源码压缩包顶层目录统一使用 `notetofilm-cli`。`runtime/notetofilm_cli/` 是唯一实现。旧模块只转发 Python 调用，安装器升级时识别两代安装标记。见[从旧包名升级](../README.md#从旧包名升级)。

- **命令与 Python 模块**　安装包把 `ntf` 注册到 `notetofilm_cli.cli:main`。同一解释器的 `python -m notetofilm_cli` 调用同一个入口。两者使用相同的子命令、JSON 输出和退出码。只从源码运行时可用 `python3 scripts/ntf.py`。
- **独立安装**　`scripts/install.py` 创建隔离环境。`--bin-dir` 可把快捷入口放在用户指定的目录。Skill 保留配套命令的绝对路径，不受同名命令或工作树切换影响。
- **发行包**　wheel 只提供 Python 运行包和命令入口。源码包另含七个 Skill 和安装器。两种方式都复用系统提供的 Python，音频、图片和网页渲染依赖按需安装。
- **可执行程序（可选）**　`scripts/build_binary.py` 把解释器和本机依赖打包到 `dist/ntf-runtime/`，通过 `dist/ntf` 启动。`size_bytes` 统计目录内普通文件的逻辑大小，跳过指向库的符号链接。它仍需要 FFmpeg，不含网页渲染，源码更新后需重新构建。

开发与发版步骤见[开发与发版](development.md)。

## 设计取舍

| 决定 | 理由 |
|---|---|
| `state.json` 只由命令写 | 多个 Agent 或多次中断时，状态仍与实际文件一致；同一项目的写状态命令串行执行 |
| 新候选不覆盖旧文件，采用关系单独记录 | 改稿时可以回到任何旧版本，换素材不必重新生成 |
| 付费请求结果不明时不自动重发 | 避免超时后重复扣费；已有任务 ID 时继续查询原任务，重发要显式 `--retry` |
| 能力未确认不发请求 | 模型名称不能说明网关实际支持什么，猜测的参数可能被静默丢弃或报错扣费 |
| 凭据不进路由配置和项目快照 | 配置和项目可以分享、提交；令牌只在请求时读取 |
| 检查结果只做提示 | 静态画面、有意停留也会被标成冻结；好坏需要结合设计判断 |
| 制作项目 schema 保持 1 | 新设计记录先放备稿或已有扩展字段，旧项目无需迁移 |
| 可执行程序用目录模式 | 单文件模式每次启动都要解包，且被系统重新检查，约 6 秒；目录模式只在首次启动时检查 |
