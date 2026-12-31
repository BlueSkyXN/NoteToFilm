# NoteToFilm CLI 命令

先按操作查表。要查细节，按命令名定位下方小节或运行 `ntf <命令> --help`。首次使用或环境变化时按 `runtime.md` 确认 `ntf` 入口。同一环境和版本可复用已核实的信息。示例中的路径、时间、裁区和预算按实际任务替换。省略参数时按命令默认值或项目设置执行，具体范围以当前版本为准。

命令成功时向 stdout 输出 JSON。`check`、`inspect`、`install-info` 完成检查且 `verification.passed` 为 `false` 时，报告仍在 stdout，退出码为 2。命令无法完成时，错误 JSON 写到 stderr，形如 `{"error": {"code": …, "message": …, "details": …}}`，退出码为 2；要读取 stderr 才能拿到 `code`、`message` 和具体信息。`run` 中有动作失败、结果不明或被中断时，结果仍在 stdout 的 `executed[]` 里，退出码同样是 2；Ctrl-C 中断时 `code` 为 `interrupted`，退出码 130。不把错误输出当成媒体结果。

公司调用失败时读取 `details.diagnostic`：`category` 是错误类别，`submission_outcome` 表示提交结果是否确定，`request_id` 用于关联网关记录，`next_action` 给出处理方向。`reported_layer` 仅记录响应声明的层级；404 不能直接推定模型不支持。生成结果为 unknown 时先核查任务或用量，已有任务 ID 时继续原任务。

| 操作 | 命令 |
|---|---|
| 建项目 | `ntf init PROJECT --title TITLE` |
| 查看 CLI 来源、媒体依赖和字体可用性 | `ntf install-info [--require-audio] [--require-render] [--require-web] [--font-file FONT --font-index N]` |
| 查看实际通道 | `ntf routes --config FILE` |
| 导入媒体 | `ntf import PROJECT FILE --select SLOT` |
| 项目声音、画幅、字幕和路由默认值 | `ntf settings PROJECT [--voice VOICE --rate=-8% --width 1280 --height 720 --fps 24]` |
| 保存正式分镜 | `ntf storyboard PROJECT --file FILE` |
| 从分镜生成媒体计划 | `ntf plan PROJECT` |
| 使用指定计划 | `ntf plan PROJECT --file FILE` |
| 估算旁白或应用实测片长 | `ntf timing PROJECT --mode estimate` / `ntf timing PROJECT --apply --min-seconds 4 --max-seconds 15 --preserve-planned` |
| 给代码动画页面导出镜头窗口与逐词时间 | `ntf timing PROJECT --apply --js animation/film/film-timing.js` |
| 看当前可执行项 | `ntf ready PROJECT` |
| 只读核对工程，可附带合成清单或检查移交文件 | `ntf check PROJECT [--manifest FILE] [--portable]` |
| 按用途、版本和执行尝试查看文件大小 | `ntf storage PROJECT [--files]` |
| 核验共享缓存，查看引用它的版本 | `ntf cache PROJECT` |
| 预览按容量回收共享缓存 | `ntf cache PROJECT --max-bytes N` |
| 预览可清理的合成临时文件 | `ntf clean PROJECT [--render ID]` |
| 删除指定版本符合条件的临时文件 | `ntf clean PROJECT --render ID --apply` |
| 预判改稿影响和可复用动作 | `ntf impact PROJECT [--storyboard]` |
| 比较两版镜头、声音、字幕和全片设置 | `ntf diff PROJECT --from OLD --to NEW [--expect-scene ID]` |
| 预判新清单的变化与片段复用情况 | `ntf diff PROJECT --from OLD --manifest FILE` |
| 看进展与输入变化 | `ntf status PROJECT` |
| 列出合成版本和预排记录 | `ntf trace PROJECT` |
| 查一版的镜头及输入快照位置 | `ntf trace PROJECT --render ID` |
| 按镜头或秒数查当时用的文件 | `ntf trace PROJECT --render ID --scene SCENE` 或 `--at SECONDS` |
| 汇总各通道的生成量 | `ntf status PROJECT --usage` |
| 执行或继续具体动作 | `ntf run PROJECT --action ID --config FILE --wait-seconds 20` |
| 明确重做已完成动作 | `ntf run PROJECT --action ID --config FILE --force` |
| 采用指定素材 | `ntf select PROJECT SLOT ASSET_ID` |
| 单独生成媒体 | `ntf generate PROJECT --request FILE --config FILE` |
| 单独配音 | `ntf audio PROJECT --text TEXT --voice zh-CN-XiaoxiaoNeural` |
| 按明确清单合成，可复用已有版本的片段 | `ntf compose PROJECT --manifest FILE [--reuse-from OLD]` |
| 执行指定的合成动作并复用片段 | `ntf run PROJECT --action film.compose --reuse-from OLD` |
| 保存预排记录和时间表，跳过编码 | `ntf compose PROJECT --manifest FILE --plan-only` |
| 合成并另存旁白轨与每层背景声 | `ntf compose PROJECT --manifest FILE --stems` |
| 制作参数化动效素材 | `ntf motion PROJECT --manifest FILE [--scene ID]` |
| 动效预检与压缩预览 | `ntf motion PROJECT --manifest FILE --plan-only` / `--preview-only --preview-time SECONDS` |
| 截取带声音的审片片段 | `ntf clip FILE --start 12 --end 16 --output review/cut.mp4` |
| 单独提取一段声音 | `ntf clip FILE --start 12 --end 16 --audio-only --output review/sound.wav` |
| 制作全片代理视频 | `ntf proxy FILE --width 960 --output review/proxy.mp4` |
| 定位短暂异常和复查区间 | `ntf inspect FILE --anomalies [--start 12 --end 16] [--all-streams] [--timeline TIMELINE]` |
| 解码全部音视频流并逐轨验收声音 | `ntf inspect FILE --decode --all-streams --audio-check` |
| 探测媒体、解码首条画面和音轨并抽帧 | `ntf inspect FILE --decode --frames 3 --output DIR --max-width 960` |
| 标出冻结、低运动、黑场和静音区间，统计剪点与镜长 | `ntf inspect FILE --scan [--timeline TIMELINE] [--hold 16.5-20] [--low-motion-seconds 1.5]` |
| 看声音：频段平衡、重拍前的呼吸、波形与频谱图 | `ntf inspect FILE --audio-check [--drop 15 --beat-seconds 0.5] --output DIR` |
| 按时间看视频的联系表 | `ntf sheet FILE --output DIR [--timeline TIMELINE] [--fps 2]` |
| 定位画面变化，列出前后时刻和裁区 | `ntf inspect FILE --changes [--timeline TIMELINE] [--start 12 --end 16 --fps 8]` |
| 长片概览，限制查看的源帧数 | `ntf sheet FILE --adaptive --budget 48 --output DIR [--timeline TIMELINE]` |
| 看局部变化的全景位置和前后放大图 | `ntf sheet FILE --changes --start 12 --end 16 --output DIR` |
| 按全片秒数或镜内时点核对动作和文字 | `ntf sheet FILE --events events.json --output DIR [--timeline TIMELINE] [--adaptive]` |
| 并排看指定时刻的画面、比较候选图 | `ntf compare A.mp4 B.mp4 --at 3 --at 9 --output DIR` / `ntf compare a.png b.png c.png --output DIR` |
| 对齐两版的同一动作，循环播放或逐步查看 | `ntf compare A.mp4@3.4 B.mp4@4.6 --window 1 2 --output DIR`，需要试听时加 `--with-audio` |
| 剪点两侧叠图核对位置 | `ntf compare prev.mp4@11.0 next.mp4@0.1 --overlay --output DIR` |
| 局部放大查小字和细节 | `ntf compare clip.mp4@12.2 --crop 0.1,0.75,0.45,0.15 --cell-width 640 --output DIR` |
| 看每个剪点前后 | `ntf sheet FILE --output DIR --timeline TIMELINE --cuts --fps 8` |
| 复看指定时段 | `ntf sheet FILE --output DIR --start 12 --end 16 --fps 8` |
| 网页动画静帧预览与确定性检查 | `ntf web-render PROJECT --page animation/s02 --scene s02 --preview-time 1 --preview-time 3.5` |
| 网页动画整片文字检查 | `ntf web-render PROJECT --page animation/film --scene film --text-scan 0.25` |
| 只重渲网页动画的几段并拼回整片 | `ntf web-render PROJECT --page animation/film --scene film --subframes 4 --range 42-47 --range 80-83` |
| 网页动画渲染为项目素材 | `ntf web-render PROJECT --page animation/s02 --scene s02 [--duration SECONDS]` |
| 把采用的视频片段抽成页面读取的帧序列 | `ntf frames PROJECT --select s05.video --output animation/film/media/s05 [--fps 24]` |
| 合成原创配乐与音效 | `ntf score PROJECT --file animation/score.py --select film.background [--stems]` |
| 导出已登记版本的审阅页 | `ntf preview PROJECT --render ID --output DIR` |
| 导出指定最终成片的审阅页 | `ntf preview PROJECT --video FINAL_FILE --output DIR` |
| 后处理成片携带对应时间表导出 | `ntf preview PROJECT --video FINAL_FILE --timeline TIMELINE --output DIR` |
| 双遍响度校准并保留原片 | `ntf normalize MP4 --output FINAL_MP4 --lufs -17 --true-peak -2 --report REPORT` |
| 启动可拖动的本地审阅服务 | `ntf serve --directory DIR --port 0` |
| 创建待配置样例 | `ntf config-init FILE` |

PROJECT 与文件参数都传具体路径。动作 ID 从计划或 `ready` 结果读取，不依赖“第二项”之类临时位置。无需用户手填 JSON：Agent 根据正式材料写入工作文件再调用。

## 运行环境和连接 · install-info、routes

`ntf install-info` 显示当前入口的 `package`、`python` 和媒体依赖。按任务选用 `--require-audio`、`--require-render`、`--require-web` 或 `--font-file FONT`。任一指定检查失败都返回非零退出码。`--require-web` 检查能否导入 Playwright 同步接口并找到 FFmpeg，不启动浏览器。要确认浏览器能渲染项目页面，用 `web-render --preview-time` 取一帧。

`routes`、`generate`、`run`接受`--config ROUTES`，也可设置 `NTF_CONFIG`。ROUTES保存模型、协议、能力和认证环境变量名，不含密钥。密钥取认证引用的环境变量；环境变量没有设置时，命令启动时读入 `.env`（读取顺序见 `runtime.md`）。地址依次取 ROUTES 里直接写的 `base_url`、`base_url_env` 指向的环境变量，以及连接声明 `codex_provider` 时即时读取的 Codex 配置；`routes` 显示每条路由的来源和实际读取的 `env_files`。需要临时使用另一份私有连接时加 `--connections-file PRIVATE`，它只提供匹配connection ID的base_url及credentials.api_key，仅在当前操作内绑定，不复制私有文件、不导出密钥，也不覆盖模型与协议路径。

客户端提供的图片、视频和音频工具由 Agent 在授权范围内直接调用，运行 Python 命令不会自动获得这些工具。只查看或比较已有媒体无需建项目或导入文件。外部素材要在工程中登记和采用时再用 `ntf import`。

## 执行与续做 · run、generate

同一项目写状态的命令串行执行。需要并发生成时批次提交，让远端任务并行，再串行轮询；不要用多个进程同时改项目状态。独立 `generate` 候选的采用可通过显式合成清单完成，保存动作 ID，避免以重新提交代替继续查询。

`run --kind audio|image|video|compose` 选择阶段，`--scene ID` 可重复，使用固定 ID。`--submit-only` 只启动待执行动作，跳过已有远端任务。`--max-new-actions N` 限制本次创建的动作数，`--stop-on-error` 在失败或结果不明后停止本批。

已有任务先看 `ntf ready PROJECT` 或 `ntf status PROJECT` 的 `resumable`。用 `ntf run PROJECT --action ID --poll-only` 单独续取，省略 `--action ID` 则按批次续取。按原请求的类型和镜号筛选，每个动作只处理当前尝试。此模式只查询或下载，不与 `--retry`、`--force`、`--submit-only` 并用。原请求、指纹、通道或下载记录无法核对时，先按 `blocked_reason` 或 `executed[].error` 恢复原文件。

重新规划后，`in_plan: false` 的任务仍可续取。新计划中的前置动作尚未完成，也可查询原任务。已移出计划、输入已变或新依赖未满足时，旧结果只登记为素材，核对 `executed[].outputs` 中的 ID 后再用 `ntf select` 采用。

`run` 和 `generate` 的 `--wait-seconds` 使用有限的非负秒数，仅控制本次等待。未取得文件时继续查询已有动作，不新建相同任务。提交超时且结果不明时，保留动作与请求信息；只有明确决定重发时才使用 `--retry`，不要把它当成循环轮询参数。

`generate` 的请求是扁平 JSON，包含 `kind`（`image` 或 `video`）、`route`、`mode`、`prompt` 及实际需要的参考和参数；不嵌套 `request`。可指定 `action_id`、`selection_slot` 和 `select_index`。已有动作通常用 `run` 继续。仅当原动作失败、所有尝试都能确认没有发出且没有结果时，才可修正请求后用同一 `action_id` 和同一 `kind` 再次 `generate`。新增或替换动作前，命令先检查等待时间、加载配置、绑定指定的连接并校验计划。上述步骤失败时，原计划和失败记录保持不变。

## 设置、计划和时长 · settings、storyboard、plan、timing

`settings`不带修改参数时读取项目默认值。声音可控voice/rate/volume/pitch，画幅可控width/height/fps，文字可控subtitles（sidecar、burn、embed、none）/subtitle-renderer/font-file/font-index（TTC/OTC 合集中的字形序号，默认 0）/font-size（ASS 单位，按画幅高度换算，720p 下 13 约 33 像素），音轨可控audio-tracks（single或dual），路由可控image-route/video-route。修改后重新plan；字体和配字时点仍在合成清单中明确。

`storyboard` 只保存分镜，`plan` 才生成动作。分镜已有镜头、还没有计划时，普通 `run` 返回 `plan_missing`。用 `impact PROJECT --storyboard` 预览标准计划。执行 `plan` 或 `plan --file` 后，`removed` 列出本次移出的动作，`resumable` 列出仍待续取的任务。普通 `run` 只执行当前计划。

生成计划按动作记录相关项目设置。`settings` 改变被引用的默认值后，`status` 返回 `plan_current=false` 及 `stale_action_ids`。开始受影响的新动作前，`run` 返回 `stale_plan`，重新规划后继续。字体或画幅只影响合成，默认音色只影响使用默认值的配音。明确提交的自定义计划保持其自有参数。

`timing --mode estimate`只报告估时，不伪造字幕；默认按约每秒 4.6 个发音单位（中文字、数字各算一个，英文词算两个）并随项目或镜头的 `rate` 换算，`--units-per-second` 可指定固定语速；`timing --apply`要求已有真实音频，以lead/tail、最小/最大片长和preserve-planned选项计算窗口，并更新未采用现有画面的video_parameters.duration_seconds。超限时拒绝整次写入，返回待拆镜项；之后重新plan。

`timing --js FILE` 把正式分镜的镜头窗口（`planned_window`，先 `--apply`）和所采用配音的词边界写成项目内的 ES 模块：`TL`（`dur` 与各镜 `id`、`start`、`dur`、`voice`、`words`，秒从片头算起）、`DUR`、`SC`、`W(id, word, n)`（某镜第 n 次说到 word 这个词的时刻，逐字相同）和 `P(id, phrase, n)`（某镜第 n 次说到短语的时刻：从某个词的开头起，连续几个词拼起来以它开头，忽略空格和标点；词边界常把一句话切成“120 个”“取件”“码”这样的块，用 P 才落得准，“能”也不会落在“功能”上；找不到时两者都报错）。页面里的字和动作落在 `W('s05', '通知')` 或 `P('s05', '通知顾客')` 这样的时刻上，不要自己写按包含关系找词的函数；改旁白或重新 `--apply` 后重新导出。词边界缺失的镜头列在 `scenes_without_words`，那几镜用 `SC[id].voice` 加秒数。

## 生成与采用量 · status --usage

`status --usage` 按路由、模型和媒体类型汇总。`attempts` 和 `by_status` 统计本地尝试。`submissions` 分列已受理（`accepted`）、已拒绝（`rejected`）、未发送（`not_sent`）和结果未知（`unknown`）。`outputs` 统计已经登记的同类素材，包括后续选片失败时已取得的素材。

`used_in_renders` 是各版已编码成片直接引用的不同素材数，支持素材 ID、采用位，以及与登记路径和 SHA-256 都吻合的文件引用。`video_seconds` 与 `used_video_seconds` 分别累计全部生成源片和其中被引用源片的完整时长。某一版实际截取的源片秒数见该版 `timeline.json` 中的 `source_used_seconds`。复制进动画页面或加工后重新导入的素材单独登记。`missing_render_inputs` 列出缺少可读输入清单的成片，其引用量待核。费用按通道账单核对。

## 只读核对工程 · check

`ntf check PROJECT` 检查项目文件结构、已有分镜、工作流依赖和设置变更，逐个核对登记素材的文件与 SHA-256、采用位和动作引用，检查已登记合成的时间表、视频和字幕路径。大工程的耗时与素材总量有关。检查不刷新状态、不登记合成、不执行生成动作。计划中尚待生成的采用位列入 `pending`，完成进度另看 `status`。

`ntf check PROJECT --manifest FILE` 另按 `compose` 的规则解析显式清单、探测本机媒体并计算镜头、转场、字幕和背景声窗口。清单路径相对当前工作目录，里面的媒体路径相对工程。通过时 `manifest` 列出镜头数量和预计总时长。要保存预排，请用 `compose --manifest FILE --plan-only`。字体、实际编码和成片解码需另行验证。

移交工程前可加 `--portable`。它检查来源索引中明确的本地路径、制作请求、页面入口、配乐脚本、显式字体文件、项目内清单、历史素材和字幕、交付文件与分轨。可用旧文件摘要时核对内容，旧版缺少交付摘要会提示 `unverified_render`。移交检查要求保留历史输入快照和被引用的文件，允许省去可重建的镜头缓存。另查页面内部资源、脚本动态加载的文件、外部链接、系统字体和使用授权。检查只读，不打包或上传。

从 `issues` 读取 `file`、`path`、`severity`、`code`、`message`、`details`。先修正错误再复查，引用或时间计算受阻时，依赖它的后续检查可能尚未执行。`summary` 汇总错误和提醒。有错误时退出码为 2，仅有提醒时为 0。例如 `output.widht` 会提示改为 `width`。同轨字幕重叠会给出 `subtitle_overlap` 提醒和秒数，转场导致两镜旁白字幕冲突仍会报错。旧版缺少输入快照时可继续按时间表追溯。

## 工程占用和合成临时文件 · storage、clean

`ntf storage PROJECT` 只读统计普通文件的数量和逻辑字节数。加 `--files` 后，`entries` 逐项列出相对路径、类别和大小。文件系统共享数据块、硬链接和压缩会影响实际磁盘空间。`skipped` 列出未计入的符号链接和特殊文件。

工程内的目录链接指向 `renders/` 时，`storage` 和 `clean` 会核对已读取的工程记录和清单中经该链接引用的临时文件。核对时逐段还原目录链接，再从链接目标解释后续的 `..`。链接名只有大小写不同时，优先匹配拼写完全一致的名称。核对依据是路径字符串，标题等字段的值恰好是文件路径时也可能保留该文件。链接指向某个具体版本目录时，仍保留该目录内的全部临时文件。

- `categories` 分列原始材料 `sources`、素材 `assets`、交付文件 `delivery`、记录 `records`、有索引的镜头片段 `cache`、旧版未索引片段 `unindexed_segments`、可清理文件 `temporary`、需保留的临时文件 `protected`、尝试目录 `attempts`、其余工作文件 `work` 和 `other`。只列非空类别。
- `renders` 按合成目录汇总。`attempts` 另按尝试 ID 汇总 `work/<ID>/` 和 `assets/<类型>/<ID>/`，`current` 表示当前动作仍指向这次尝试。这两组是同一批文件的不同统计口径，不能和分类合计相加。
- `cleanable_files` 和 `cleanable_bytes` 只计符合清理条件的文件。先看 `protected`、`blocked_renders` 和 `unreadable_records` 中的位置和原因。

`ntf clean PROJECT` 默认只预览，`candidates` 列出相对路径和逻辑字节数。用 `--render ID` 指定单个版本，省略时覆盖所有登记版本。检查页面、外部脚本和其他工程是否还要用这些文件。用户确认删除范围后，在同一命令上加 `--apply`，命令重新扫描并直接删除符合条件的文件。同一工程的写操作串行执行。

只从已完成的合成中识别时间表对应的单段画面、拼接列表、转场拼接片、原声、双音轨和不同格式硬切拼接时的临时 WAV，以及叠字或内封字幕前的临时 MP4。工程记录、输入快照、编辑清单和请求中仍引用的路径会保留。旧版无交付摘要时按登记记录、成片大小、镜头窗口、文件名和修改时间核对。无法从记录推断动态加载或项目外的引用。素材、工作目录、交付分轨、镜头缓存、预排和未登记的合成都不清理。

`--apply` 返回 `removed_files`、`removed_bytes` 和 `issues`。执行期间文件变化、删除失败、引用记录不可读或指定版本无法核对时，检查报告并留意退出码 2。已成功删除的文件不会自动恢复。修正问题后重新预览。

新建合成时，`compose` 和 `run` 在成片与输入快照、时间表及镜头缓存登记成功后移除本次生成的临时文件，结果见 `cleanup` 或 `executed[].cleanup`。清理异常时仍保留已登记成片，查看 `cleanup.issues`。需要调试时加 `--keep-intermediates`，可在排查后再手动清理。预排不产生中间媒体，不能把该选项与 `--plan-only` 同用。

## 共享缓存与容量回收 · cache

`ntf storage PROJECT` 的 `shared_cache` 统计已登记且仍在工程内的共享文件数、逻辑字节数、引用次数和缺失文件数。其中 `audio_formats` 逐项列出当前存在的 `flac`、`wav` 文件数和字节数。共用文件只计一次，已经包含在 `categories.cache` 中。后者还可能包含旧版按镜头保存的 MOV。各版本的 `renders` 只统计对应版本目录里的文件。

`ntf cache PROJECT` 只读核验共享文件。`objects` 按文件列出画面或声音、相对路径、引用次数、版本 ID、最近引用它的合成登记时间和状态。声音条目的 `audio_format` 与该文件的扩展名一致。`verified` 已核验，`missing` 缺失或已回收，`modified` 摘要不符，`linked` 是链接，`unreadable` 无法读取，`referenced` 另被工程输入引用。缓存缺失时，原件齐全即可在下次合成时重建所需部分。

`ntf cache PROJECT --max-bytes N` 预览把已登记共享文件的逻辑总量降至 N 字节以内。优先回收最近一次被合成引用时间较早的文件。`0` 表示回收全部符合条件的共享文件。查看 `candidates`、`cleanable_bytes` 和 `projected_bytes`，核对受影响的版本、制作原件和工程外引用。用户确认范围后，加 `--apply` 重新核验并执行。按完整文件回收，可能低于目标。该选项只作用于本次操作。

回收保留正式输入、交付文件、历史记录、旧版 MOV、未登记文件和无法安全核验的对象。被当作制作输入的缓存也保留。出现删除失败、引用记录不可读或无法达到目标时，查看 `remaining_bytes`、`issues` 及 `objects`，退出码为 2。与其他写工程的命令串行执行。普通 `clean` 只处理合成临时文件。

## 追溯已有合成 · trace

`trace` 只读历史记录。先核对 `rendered`、`video.path` 和 `video.exists`，明确该版 ID。预排有时间表但没有编码视频。另行后期的最终文件需要自己的对应表。

跨系统移交后，`trace` 和 `diff` 按输入快照中的工程相对路径找文件，允许历史时间表保留原机器的 Windows 或 POSIX 绝对路径。制作输入仍应使用工程相对路径。`check --portable` 会报告需要调整的绝对路径。

- `--render ID` 列出镜头窗口。`inputs` 指向当时的输入快照。若有 `edit_manifest`，它指向当时传给 `compose` 的项目内清单，当前内容可能已经变了。
- `--scene` 与 `--at` 二选一，均需指定版本。前者列整镜，后者按该版秒数选画面、旁白、背景声和叠字，含起点、不含终点，重叠转场可命中两镜。窗口用全片秒数，`trim_start` 和 `source_end_seconds` 用素材秒数。字幕文件按镜头列出，具体哪句在显示需对照时间表。
- `exists` 只查当前位置是否有文件，`sha256` 来自合成时的记录。`inputs.exists` 为假时只返回镜头窗口。登记素材可能附带页面、配乐脚本或请求文件位置。只按路径引用时，`source.matched_asset_id` 表示当前登记表里路径和摘要唯一吻合的候选。`source_project`、`source_scene` 取自快照中同 ID 分镜的可选字段，只作追查线索。跨项目来源和页面内部引用要继续查源文件。`status` 用于查看当前任务进度。

## 局部返修 · impact、diff、--reuse-from

`ntf impact PROJECT` 只读推演已存工作流，按当前输入、登记结果和依赖判断动作。加 `--storyboard` 时临时按当前分镜生成标准计划，可在写入 `workflow.json` 前看 `needs_plan` 和将移出的 `removed`。自定义计划用默认方式。两种方式都不写状态、不提交任务。

- `reusable` 列可沿用的动作，`affected` 列其余动作。`ready` 是当前可新执行的动作 ID，执行前还需确认通道和费用。`actions` 给出每项的 `decision`、`reason`、`waiting_for` 和已有素材或版本 ID。
- `reuse` 可沿用，`run` 需执行，`wait` 先处理上游，`replan` 先更新计划，`select` 需选片，`blocked` 需修正输入。`resume` 用原任务继续，`inspect` 核实已有请求或结果，`manual` 留给人工处理。远端结果不明时先查原任务。

`ntf diff PROJECT --from OLD --to NEW` 按固定镜头 ID 比较两版的输入快照和时间表。用 `--manifest FILE` 替换 `--to NEW`，可只读预排当前清单并检验旧片段。预排版本也可用于比较。缺少输入快照时，改用 `trace` 查看时间窗口。旧记录没有快照摘要时 `verified_snapshot` 为假。

- `added`、`removed`、`reordered` 分列增删和共有镜头的次序变化。`changed` 列镜头字段及其前后值，`storyboard.narration`、`storyboard.speech_text` 是当时的文稿，实际配音看 `audio`。字幕和叠字按镜内秒数比较。`before`、`after` 窗口和 `shifted` 的起点变化使用全片秒数。
- `--expect-scene s03` 可重复，`unexpected_scenes` 列出其他镜头的直接改动。另看 `shifted`、`global_changes` 和 `global_values`，全片参数和背景声可能影响内容未改的镜头。`review_scenes` 提示新版值得复看的镜头，包含重叠转场的邻镜。范围提示不改变退出码。两版实际像素和声音可再用 `compare`、`inspect` 或直接播放核对。

`ntf compose PROJECT --manifest FILE --reuse-from OLD` 或 `ntf run PROJECT --action film.compose --reuse-from OLD` 指定同一工程中的合成 ID。后者仅适用于明确指定的合成动作，仍遵守原有就绪和重试规则。合成时不与 `--plan-only` 同用。

`reuse.scene` 的镜头画面和声音都能沿用，`reuse.picture` 只沿用画面，`reuse.audio` 只沿用声音，`reuse.rebuild` 两者都重做。原因见 `reuse.reasons`。改变原声音量只影响新格式的声音轨。修改画幅或静图时，如果声音输入和镜头时长未变，可以保留声音。转场、字幕、背景声和最终编码仍按新时间表执行。

不指定 `--reuse-from` 时从源文件计算，内容相同的缓存仍共用一份。指定旧版时，先检查当时的输入指纹和文件摘要，能用的旧版 MOV 会抽取所需轨道。预排、未保存摘要的旧版本或缺失片段从原件重做。每一版仍独立保存成片、快照、分轨和字幕。

新制镜头声音默认使用无损 FLAC，可与旧 WAV 一起合成。当前 FFmpeg 缺少 FLAC 编码、解码或文件读写支持时，新生成的声音改用 WAV，见 `compose` 的 `warnings` 或 `run` 的 `executed[].warnings` 中的 `flac_unavailable`。只能读取时仍可复用已有 FLAC。不能读取时，`reuse.reasons` 中会出现 `audio_decoder_unavailable`，合成会从原始素材重做对应声音。若原始素材本身也需要这种解码器，请换用支持它的 FFmpeg。

## 画面和网页动画 · motion、frames、web-render

`motion` 使用图层与关键帧清单，输出无声视频并登记到 `motion.<scene_id>`。`--select-prefix` 改采用前缀；`--stage picture` 生成 `<prefix>.<id>.picture` 净画面，`--stage annotate` 复用该采用位置并添加 draw 图层。相同输入可复用，`--force` 另生成新素材。`--plan-only` 不生成媒体，`--preview-only` 只输出缩小 JPEG；详细字段在 compose Skill 的 motion 说明。

`frames` 把一个采用位（`--select`）或素材（`--asset`）的视频按 `--fps`（默认 24）抽成 `000.jpg` 起编号的 JPEG。默认缩放到项目画幅，可设 `--width`、`--height` 和 `--jpeg-quality`（2–31，默认 3，越小越好）。返回的 `frames` 和 `fps` 填进代码动画骨架 `clips.js` 的片段库，页面按 `floor(秒 × fps)` 取帧。

每段用项目内独立的空目录，例如 `--output animation/film/media/s01`。避开项目根、源视频所在目录及 `assets/`、`sources/`、`work/`、`renders/`、`cache/`、`views/` 等托管目录。保留目录中的 `.ntf-frames.json` 校验记录。重抽时加 `--force`，新帧抽取成功后才替换原序列。

旧目录缺少记录、混有其他文件、帧被改动或登记成素材、已知清单或历史版本引用了帧、引用记录无法读取时，请换空目录并更新页面引用。脚本动态加载的文件和工程外引用另行核对。替换成功后若 `cleanup.issues` 非空，新帧已可用，旧目录的残留文件见 `cleanup.backup`。核对残留内容即可，无需再次抽帧。

`web-render` 打开项目内提供 `window.render(t, frame)` 的页面，按项目画幅和帧率逐帧截图并编码为无声视频，登记后采用到 `web.<scene>`（`--select` 可改）；时长默认读页面的 `window.DUR`。需要异步加载的入口应先同步设置 `window.READY = false`，再提供 `window.render`，资源就绪后设置为 `true`。入口未声明 READY 时，提供 render 即可截图。`--preview-time` 可重复，只输出静帧，并按另一种渲染顺序比对画面是否只由时间决定；加 `--text-check` 时报告文字出界、重叠和过小并输出标注图，`counts` 按类型计数；项目把字幕烧进画面（`subtitles_mode: burn`）时，另报落进字幕区的文字（`SUBTITLE`），字幕区按项目的字幕字号和渲染方式算单行字幕的位置，略往上多留一点，结果里的 `subtitle_band` 给出这块区域；字幕区按整行宽度算，而字幕居中、通常较短，画面两侧角落的标注常被报出却碰不到字幕，看标注图判断；字幕折成两行时实际更高，文字只有底板贴着字幕时不报，该镜关了字幕或那几秒没有旁白时可以忽略；整段落在画外的字不报，页面把上下文的 `ntfDecorative` 设为 true 期间画的字不记录（骨架 `kit.js` 的 `decorative()`）。`--text-scan 间隔秒数` 按间隔对整片做同样的检查（加 `--range 开始-结束` 只扫这一段，可重复），不出静帧，只给每处问题第一次出现时的标注图；同一处问题在相邻取样里接连出现时并成一个区间，`spans` 列出类型、文字、起止秒数和取样次数：只在一次取样里出现的多半是镜头移动途中经过，连续几次都在的是停住时就有的问题。渲染可加 `--dpr`（超采样，1–3）、`--subframes`（子帧运动模糊，1–8，`--shutter` 调快门比例）和 `--grain`（编码时叠加颗粒，0–40）。页面目录内容与参数不变时复用已有素材，`--force` 另生成新版本。

不配 `--preview-time` 或 `--text-scan` 时，`--range 开始-结束` 重绘显示时间与指定区间相交的帧（含起点，不含终点），其余帧从当前采用位（`web.<scene>` 或 `--select`）里同一页面的整片解码，一起重新编码成新素材并采用，返回 `patched`、`frames_rendered` 和 `base_asset_id`。`--range` 可重复，几处修改一次写全，整片只重新编码一遍；重叠或相接的区间先合并，多段命中同一帧只重绘一次，一段时返回和素材记录用 `range`，多段时用 `ranges`；画幅、帧率或时长与那支整片不一致（旁白或时间表改过）时拒绝，要整支重渲；`--dpr`、`--subframes`、`--shutter` 须与那支整片相同，不同时拒绝并列出原值（没有记录这三项的较早整片不作比较）。整片渲染时加过 `--grain` 的，局部重渲只给新渲的帧补上同样的颗粒，命令里不另加 `--grain`。需要 Playwright（web 可选依赖）和 Chromium 或本机 Chrome，局部重渲另需 Pillow（render 可选依赖）；页面写法在 compose Skill 的代码动画说明。

`web-render` 调用 `render(t, frame)`：`frame.time` 是这一帧的名义时刻，`frame.fps` 是帧率。开 `--subframes` 时各子帧的 `t` 围绕 `frame.time` 前后取样，页面按 `frame.time` 选镜头、镜头内的运动用 `t`，硬切处就不会混出一帧叠影；只接受 `t` 的旧页面照常工作。

用 `drawImage` 复制 Canvas 上的文字时，`--text-check` 和 `--text-scan` 按源矩形和目标缩放检查副本。画布可以复制自身。图片本身的文字需要看画面核对。

## 声音后期 · settings、score、normalize

`settings`支持`--background-audio ASSET_ID`、`--background-volume`、`--background-start-seconds`、`--background-trim-start`、`--background-duration`、`--background-loop`、`--background-fade-in/out`。`--no-background-audio`移除背景轨；`--loudness-lufs`和`--true-peak-db`设置全片响度处理，`--no-loudness-normalization`关闭归一化。修改后重新plan。这些参数只管单层背景声；`project.json` 里是多层列表时，它们和 `--background-audio` 都报错，要换成单层先执行 `--no-background-audio`。多层背景声和旁白让位（`duck`）写在合成清单的 `background_audio` 列表里，`compose --stems` 另存旁白轨和各层 WAV，写法在 compose Skill 的声音后期说明。

`score` 运行项目内的配乐脚本（定义 `DUR` 与 `score(S)`），只用标准库合成乐器、音效和环境声，按总线做滤波、侧链让位和共享混响，母带到 −16 LUFS、峰值限制在 −1.5 dBFS，输出 48 kHz 立体声 WAV 并登记采用到 `film.score`（`--select` 可改）。`--duration` 覆盖脚本里的 `DUR`；`--stems` 另存每条总线未经母带的分轨到 `work/`。再次运行同一入口脚本时，脚本目录内的 .py、.json、.js、.txt、.csv 与时长不变即可复用已有素材，`--force` 另生成新版本。写法在 compose Skill 的声音后期说明。

`normalize` 可设置 `--lufs`、`--true-peak`、`--lra`，可选 `--report` 保存实际响度。先测量、带测量参数处理，再复测 AAC 输出；保留原片和视频码流，不覆盖已有目标。输出只含第一条视频和第一条音轨；双音轨或内封字幕的成片不要用它，改在合成清单中设置 `output.audio_loudness_lufs`。它处理已完成的音轨，配音及混音仍在 audio/compose 阶段完成。

## 本机截片与代理视频 · clip、proxy

两条命令直接读取已有文件，用 FFmpeg 和 ffprobe 在本机处理。无需工程。使用新的输出文件名，媒体和同名追加 `.json` 的映射文件都要留空位。映射含本机路径，向外提供素材前核对授权和分享范围。

- `ntf clip FILE --start S --end E --output review/cut.mp4` 取左闭右开区间，单位为秒。起点非负，终点不超过原片时长，区间至少 1 毫秒。按首条画面的首个显示帧计时。起点在两帧之间时，先显示当时正在播放的帧，仅保留它剩下的显示时间。视频重编码为 H.264。
- `ntf clip FILE --start S --end E --audio-only --output review/track.m4a` 可从视频或声音文件提取区间音频。M4A 使用 AAC，WAV 使用 16 位 PCM。纯音频输入从所选音轨的起点计时。
- `ntf proxy FILE --output review/proxy.mp4` 导出整片的 H.264 审阅副本。视频的 `--width` 表示最大宽度，取 16 至 8192 之间的偶数。代理默认 960，截片默认沿用原宽，较小的画面不放大。保留显示比例，编码尺寸对齐到偶数。实际大小看 `source_size_bytes` 和 `output_size_bytes`。
- 视频默认带首条音轨，原片无音轨时只保留画面。用 `--no-audio` 明确去掉声音，或用 `--audio-stream N` 选取 `inspect` 的 `audio_streams[].index`。例如文件流 0 是视频、1 和 2 是音频时，第二条音轨用 `--audio-stream 2`。导出不带独立字幕轨和章节，已烧入画面的文字仍在。所选音轨若晚起、提前结束或有时间戳空缺，按画面时钟补静音。
- 从 `cut.mp4.json` 读取 `source_start_seconds`，加上短片内的秒数即为原片时点。整片代理从 0 起算。`frames.first_frame_seconds` 是原始首帧的显示起点，可能更早。导出视频会比对帧数、每帧时间和总时长，`frames.max_drift_seconds` 给出最大显示时间偏差。缩小画面和重新编码可能损失细节，查小字或精确色值时回到原片。

## 媒体与声音检查 · inspect

`inspect FILE` 的 `audio_streams` 按文件顺序列出音轨的流索引、编码、声道数、采样率、时长和默认标记。流本身未声明时长时该项为 null。首条音轨可能与播放器默认选择不同。

- `--decode` 严格解码首条画面和首条音轨。加 `--all-streams` 覆盖全部音视频流，排除封面、字幕和数据流。`decode_stream_indices` 给出选中的文件流索引。解码报错或所选流没有输出时，查看 `full_decode` 和 `decode_error.details.stderr`。
- `--all-streams` 扩大已请求检查的范围。配 `--scan` 时在各音轨的 `silence` 中列出静音区间，配 `--audio-check` 或 `--expect-loudness-lufs` 时分别测量电平与响度，同一组阈值用于每条音轨。按 `verification.checks[].stream_index` 找到未达到要求的轨道。允许个别音轨静音时，先用 `--scan` 定位。
- 顶层电平、响度、静音区间及频段、重拍分析、波形和频谱图对应首条音轨。画面扫描、变化分析仍看首条画面。

`inspect --expect-width W --expect-height H --expect-fps FPS --expect-duration SECONDS --duration-tolerance .1 --expect-audio yes`核对实际规格；`--audio-check`测量音量和响度。`--min-mean-dbfs`、`--max-peak-dbfs`控制静音和样本峰值判定，`--expect-loudness-lufs`及`--loudness-tolerance`控制整体响度判定。返回verification.checks；任何指定检查失败时退出码为2。无验收参数时只探测，不声明质量通过。

`inspect --scan` 报告冻结（默认至少 1 秒，可用 `--freeze-seconds` 调整）、黑场和低电平停顿（低于 −35 dBFS，默认至少 0.5 秒，可用 `--silence-seconds` 调整）。`low_motion` 列出画面几乎不动的区间：画面缩到 64×36 灰度、每秒 10 帧，相邻两帧平均像素差的 0.5 秒滑动中位数低于 `--low-motion-level`（默认 1.2，0–255）、连续至少 `--low-motion-seconds`（默认 1.5 秒），剪点处断开；安静的观察片、长停留的落版可以放宽秒数；字幕和标签在变、人物和镜头不动时，冻结扫描不报，这里会报。`pace` 给出剪点时刻（场景变化分数高于 0.3，0.4 秒内的并为一次）、镜头数、每分钟切换次数、中位镜长、最长镜头和低运动占比。剪点只算整屏突变：甩镜、穿越、遮挡这类连续转场和一镜到底的长页面不算剪点，会显出很长的“镜头”，这时看 `low_motion` 判断画面是否在动。加 `--timeline` 可定位镜头。每段停顿的 `near_silence_seconds` 累计连续至少 0.2 秒低于 −70 dBFS 的时间，`digital_silence_seconds` 累计解码后所有声道连续至少 1 毫秒样本为零的时间。按区间复听，结合设计判断停顿是否自然。`--hold START-END` 可重复，声明有意停留（落版、读字、静态证据），落在其中（前后放宽 0.35 秒）的冻结和低运动区间标 `intended: true`。黑场区间附 `bright_pixel_share`（中间一帧亮度超过 25% 的像素占比）和 `has_content`：深色底上有字或图形时为 true，看原帧判断，不必为此改底色。

`inspect --audio-check` 另给 `audio_balance`：各倍频程能量相对 1 kHz 的分贝数（粉红噪声约为 0），低频（31–125 Hz）和高频（4–8 kHz）偏离常见范围时在 `notes` 里提示。`--drop SECONDS` 可重复，按 `--beat-seconds`（默认 0.5）量重拍前最后半拍比前一小节低多少、重拍比前一小节高多少，写进 `audio_drops`；半拍凹陷不到 4 dB 或重拍没有更响时提示。带 `--output` 时写出 `audio_wave.png`、`audio_spectrum.png`。这些是看不到听感时的线索，不进入 verification。

### 逐帧定位疑点 · inspect --anomalies

`ntf inspect FILE --anomalies` 需要 `render`。按第一条画面的每个显示帧分析，最长边缩到最多 320 像素。可用 `--start S --end E` 限定区间，前后会多读少量画面和声音以辨认边界，只报告与指定区间相交的事件。可加 `--timeline FILE` 对齐镜头，`--all-streams` 将声音分析扩大到全部音轨。

| `anomalies.items[].kind` | 触发线索 |
|---|---|
| `black_flash`、`white_flash` | 短暂出现近乎全黑或全白的画面，两侧有别于该状态 |
| `single_frame`、`brief_return` | 一帧或一小段画面改变后回到接近原状。背景运动时也检查局部单帧亮度突变 |
| `repeated_frames` | 运动中连续至少 3 帧近似相同，持续 0.09 秒至不足 1 秒。更长停留查 `--scan` |
| `brightness_jump` | 相邻状态平均亮度相差至少 50 级，量程 0 至 255 |
| `audio_gap` | 声音中间降到 −55 dB 以下约 30 至 400 毫秒后恢复，`stream_index` 标出文件流 |

短暂闪现和回退的时长上限是 0.25 秒。读取 `start_seconds`、`end_seconds` 看事件本身，`review_start_seconds`、`review_end_seconds` 各多留至多 0.5 秒，适合直接传给 `clip`。`first_frame` 从 0 计数。局部 `regions` 可供 `compare --crop` 使用。结果按时间列出前 100 项，`detected`、`counts` 和 `omitted` 分别给出总数、分类数量和省略数。检查过的画面与音轨见 `analyzed_frames` 和 `audio_stream_indices`。

这些提示不参与 `verification`。剪点、闪光特效和自然语音停顿都可能触发提示。变化很小、对比度低或缺少前后参照时可能漏报，关键动作仍需按原片核对。

## 取样与局部复查 · sheet、inspect --changes

`sheet` 输出 JPEG 联系表和 `sheet.json`。传 `--timeline` 时按帧的显示时间标注镜头 ID，JSON 里列出对应字幕。复查同一帧用 `sheets[].frames[].time_seconds` 的完整数值，图上的秒数只保留两位或三位小数。每次选空目录。默认每秒取 2 帧，单次最多约 600 帧。`--cuts` 单独看剪点或转场前后 `--cut-padding` 秒。`--start`、`--end` 选片内时段，含起点、不含终点。`sheet` 和 `inspect --changes` 都需要 render 依赖中的 Pillow。

`inspect --changes` 在 `changes.items` 列出最多 100 组变化。每组有 `before_seconds`、`after_seconds`、镜头 ID、强变化像素占比、变化块占比和最多三个局部区域 `regions`。每个区域按 `[x, y, 宽, 高]` 给出 0–1 比例，可转成 `compare --crop` 的四个逗号分隔数。要定位同一帧，把 JSON 中完整的秒数传给 `compare --at`，图上的时间已取整到小数点后两位或三位。大面积变化只列前后帧。`--fps` 只调节 `--changes` 的取样率。`--start` 和 `--end` 同时限制 `--changes` 与 `--anomalies`，组合使用的 `--scan` 仍检查整片。变化提示不参与 `verification`。

按需选下面的方式。自动选帧和事件取帧都能限定时段，和 `--cuts` 分开运行。

- `sheet --adaptive` 保留窗口首尾，结合镜头起点、时间覆盖和画面变化选帧。`sheet --changes` 也会自动选帧，优先找局部细节，另出 `changes_*.jpg`，先看全景黄框，再看同一裁区的前后状态。相邻两组变化位置重合时会把中间帧也列在同一行。自动局部对照最多展示 `--budget` 一半的行数，`changes.omitted_regions` 统计已选变化中未放大的区域数。画面静止或主要是整屏运动时可能没有局部图。
- `inspect --changes` 与自动选帧默认每秒扫描 6 次，`--fps` 大于 0 且不超过 30。每次最多 18,000 个扫描时点，另看窗口末帧。读 `changes.sampled_frames` 看实际扫描帧数，`detected_pairs`、`omitted_pairs` 分别是检测到和未列出的变化对数。相邻帧间的小变化会累计比较。极小、短暂或低对比度的内容仍需按已知时点复查。
- `sheet --events FILE` 取每个指定时刻及前后各 0.25 秒正在显示的帧，超出窗口时取边界处的帧。即使画面没有变化也取。单用时不传 `--fps`，和 `--adaptive` 或 `--changes` 合用时先留事件。文件是独立的审片备稿，可放在项目的 `work/`，格式如下。

```json
{
  "events": [
    {"time": 2.4, "subject": "指示灯", "expected": "由灰变绿", "crop": [0.6, 0.2, 0.25, 0.2]},
    {"time": 3.8, "subject": "提示框", "type": "disappear", "expected": "提示框消失，按钮仍可见"}
  ]
}
```

`events` 包含 1–600 项，每项只需 `time`。数字从被审文件首个显示帧起算，单位秒，不含片尾。要让事件跟着镜头移动，可写 `{"time":{"scene":"s03","offset":0.6}}` 并传入本版 `--timeline`。从镜头在成片中的起点算起，含进入转场，`offset` 为非负秒数，不含本镜终点。两种写法可以混用。结果的 `time` 始终是全片秒数，按镜号定位时另有 `anchor` 保留原来的 `scene` 和 `offset`。若镜内剪入点、速度或动作改变，重新核对偏移。

可选的 `subject`、`type`、`expected` 作为审片说明原样记录。给出 `crop` 时，`events_*.jpg` 显示事件当时的全景和前、中、后三幅局部图。全景上标有取帧时刻。按文件顺序用 E1、E2 等对照 `sheet.json` 的 `events`，C1、C2 等对应自动选中的 `changes.items`。先核对所有事件，再按全片的 `--start`、`--end` 筛选。前后帧可跨剪点，落在同一帧的时刻共用一格。`frame_times` 是实际帧的显示起点，可能早于请求时刻。

这三种 `sheet` 模式的 `--budget` 限制不同源帧的总数（2–600，默认 96），`--max-cells` 控制每张全景联系表的格数。事件和必要边界超预算时，按 `details.required` 增大预算或缩小窗口。`sheet.json` 的 `selected_frames` 给出选中帧数，`sheets[].frames[]` 给出帧号、时刻和选取原因，`detail_sheets` 列出局部图及每行时点。自动模式的 `fps` 是分析频率，列出的画面间隔可能不同。

## 多图和跨版对照 · compare

两种用法都需要 `render` 和空输出目录。

**动作回放。** 先在两版各找出同一个事件，例如第一次亮灯。用 `ntf compare A.mp4@3.4 B.mp4@4.6 --window 1 2 --output DIR` 对齐 A 的 3.4 秒与 B 的 4.6 秒，看事件前 1 秒至后 2 秒。时刻从各自首个显示帧算起，须在片内。只保留双方都有画面的区间，含起点、不含终点。直接打开 `DIR/index.html`，或用 `ntf serve --directory DIR`。

- 空格播放或暂停，左右箭头走到任一侧的上一次或下一次换帧，数字 0 回到事件。事件在一帧中间时也保留这一步。两侧各标原片帧号和该帧的显示起点。浏览器播放可能跳帧，查短暂状态用逐步查看。精查画质回到原片。
- 可按顺序给两个 `--label`，中文直接显示。默认只导出画面。加 `--with-audio` 将各自第一条音轨的对应区间转为 48 kHz 双声道，缺音处补静音。有声音的一侧可单独试听，响度沿用原片。页面内嵌缩图、标签和所选声音，分享前核对内容授权。
- `--window` 前段可为 0，后段须大于 0，合计最多 12 秒。两侧合计最多 1200 帧、9600 万像素。可用 `--crop` 先裁出两边同一区域，或用 `--cell-width` 减小回放画面长边上限（默认 480，范围 120–960 像素）。
- `compare.json` 的 `steps` 给出每步的相对秒数 `offset_seconds` 和 A、B 原片帧号 `frames`。在各自的 `inputs` 中用 `frame_times[帧号 - first_frame]` 查原片显示时间。事件对应 `steps[anchor_step]`。下标和帧号都从 0 开始。两边换帧相差不超过 1 微秒时，在保留事件和全部原帧的前提下合并为一步。

**静帧对比。** 不带 `--window` 时，按下列方式取图。

`compare` 接受 1–12 个图片或视频输入，输出 `compare.jpg` 和 `compare.json`。视频按 `--at` 取该时刻正在显示的帧，每行一个视频。对比图不含声音和取样点之间的过程。`FILE@秒数` 指定单帧，时刻从首个显示帧起算，必须小于片长。图上标注实际帧时间。JSON 的 `times` 保留请求时刻，`frame_times` 给出对应帧的显示起点。全部是单帧时按 `--columns` 排成宫格。`--overlay` 等权叠合，各输入按原比例居中对齐到首个画面的格子。`--crop x,y,宽,高` 按 0–1 比例裁出同一区域，每个输入的裁区宽高至少为一个像素。中文标签用 `--font-file` 指定字体。输出目录须为空。

## 审阅入口 · preview、serve

使用 `--render ID` 时，ID 不能为空或全是空白，也不能同时指定 `--video FILE`。违反任一条件会报 `preview_parameters`，不创建审阅目录。

审阅已登记的版本用 `--render ID`。卡片顺序和时点取自该版时间表，缩图从该版成片取帧。只有 `inputs.json` 与该版登记的文件摘要相符、快照中合成清单的镜头顺序与时间表一致时，才从快照取项目名、镜头标题和旁白。快照分镜中同一镜号出现多次时，仅该镜显示镜头 ID，旁白留空，不采用重复分镜的裁切设置。旧版没有快照摘要或快照无法核对时，所有卡片都显示镜头 ID，旁白留空。预排没有成片，只有快照中记录的原素材与其摘要相符时才取缩图。

省略 `--render` 和 `--video` 时默认选择最近成功成片，按当前分镜生成卡片。后处理后用 `--video FILE --timeline TIMELINE` 指定最终文件和对应时间表。时间表须与视频时长匹配，有正式分镜时还需匹配镜头 ID。卡片按时间表排列，文字取自当前分镜。

`preview` 导出审阅页、卡片数据、JPEG 和可播放成片，不复制项目配置或任务快照。返回的 `serve_argv` 调用支持 byte range 的 `ntf serve`，只服务独立导出目录。
