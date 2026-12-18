# 技能布局与设计方法归属

七个顶层技能按工作职责提供入口，玩法作为导演技能内按需读取的方法。Skill 目录保持客户端可发现的平铺结构；编排、内容设计、素材制作和后期交付通过职责区分。

## 入口职责

| 技能 | 负责的决定和产出 | 何时可直接进入 |
|---|---|---|
| workflow | 选择阶段、依赖、状态恢复与完成范围 | 完整制作、局部修改、中断后继续 |
| prepare | 事实、来源、原图和材料用途 | 材料尚未整理或需要补充来源 |
| direct | 叙事方式、制作路线、视觉语言、章节和正式分镜 | 选玩法、改故事感、改风格、设计音画 |
| image | 图像及参考素材的生成、复用、采用和质量检查 | 画面目标已明确，或独立生图 |
| video | 输入模式、任务提交恢复、原片与可用范围 | 事件目标已明确，或续查已提交任务 |
| audio | 实际配音、读法、时间边界与字幕 | 正式旁白已确定，或独立配音 |
| compose | 剪辑窗口、文字与声音后期、合成、验收和审阅入口 | 已有足够素材与顺序，可直接成片 |

同一 Agent 可连续处理多个阶段。已有工程从当前任务进入，单项比较、配音、生成和返修只查相关资料。需要调用 CLI 时再确认入口，同一环境和版本中已经核实的公共说明可复用。

## 如何判断一段指引该怎么写

先问这次任务需要什么、在哪些条件下适用、偏离后有什么具体后果。把决定权留给用户和创作者。知识放在哪个目录，取决于何时需要它。指令有多强，取决于依据和风险。

| 性质 | 写清什么 | 在 NoteToFilm 中的例子 |
|---|---|---|
| 约束 | 来源、范围和无法满足时的影响 | 用户指定只换旁白。选择自动或事件取帧时，CLI 接受的 `--budget` 为 2–600 |
| 规则 | 为避免具体错误需要采取的动作 | 同一项目串行写状态。已有远端任务先查询，避免重复付费。扫描结果缺失时不能报零 |
| 默认值 | 由谁提供、何时生效、怎样覆盖 | `sheet` 的自动或事件模式省略预算时按 96 帧计算，用户可另设。项目音色只适用于当前项目 |
| 建议 | 适合的情况、收益和代价 | 大批量生成前试最难的动作，降低返工概率。已有可靠素材时可直接剪辑 |
| 创作参考 | 想解决的表达问题、可供借鉴的特征 | 风格、片型、视点和声音可按需借用、混搭或自创，无需为跳过配方写理由 |
| 模板 | 可以复制和裁减的结构 | 段落卡、音画表和页面骨架可单独使用。用户指定的交付格式和程序需要的字段按其要求保留 |
| 示例 | 演示哪种用法、哪些值应替换 | `--budget 48` 演示怎样缩小取样量。事件示例中的秒数、位置和文字来自假设场景 |
| 实测记录 | 条件、看到的现象、未核实的部分 | 某次推近导致人物出画，可提示试写镜头终点。保留试片范围，避免推广到所有模型 |

同一份资料可以包含多种内容。比如用户要求线描淡彩，画风就是本片约束，配方里的配乐和转场仍可另选。模板里放一段 JSON 时，区分 CLI 读取的必需字段、可省字段和示例值。涉及参数限制时以对应版本的程序和 [公共命令说明](../shared/commands.md) 为准。

用自然的条件句表达区别即可。入口留下关键边界、主要判断和按需查阅的链接。长篇方法、示例和通道差异放进对应资料。只在确实需要固定顺序、精确参数或授权的地方给出明确指令。

## 目录结构

```text
NoteToFilm/
├── .agents/skills/
│   ├── notetofilm-workflow/       # 阶段路由与执行组织
│   ├── notetofilm-prepare/        # 材料及来源
│   ├── notetofilm-direct/         # 方案与分镜
│   │   ├── SKILL.md
│   │   ├── assets/
│   │   │   ├── design-brief.template.md  # 设计摘要、美术设定、段落卡、转场对、音画表与草图粗剪
│   │   │   └── style-recipe.template.md  # 可复用的风格配方
│   │   └── references/
│   │       ├── design-map.md      # 片型 × 制作路线 × 视觉语言 × 声音
│   │       ├── formats.md         # 片型配方：十二种片型的结构、开头、手法与坑
│   │       ├── story-design.md    # 叙事方式、事实依据、段落与节拍、节奏和时长
│   │       ├── script.md          # 旁白与画面文字
│   │       ├── art-direction.md   # 美术设定、风格比较、构图分区、参考编号与一致性
│   │       ├── sound-design.md    # 四层声音与声音方向
│   │       ├── visual-language.md # 画风、动作、运镜和转场的总体原则
│   │       ├── techniques/        # 手法卡：camera.md（C01–C14）、info-motion.md（M01–M16）、transitions.md（T01–T15）
│   │       ├── shot-freedom.md    # 单镜约束、动作三状态和镜头覆盖
│   │       ├── examples.md        # 正式分镜字段示例
│   │       ├── pitfalls.md        # 常见默认做法、修正与返工诊断
│   │       ├── styles/            # 风格库：INDEX.md（分层地图与目录）与 49 个风格文件，按人物与场景、传统工艺、角色与小世界、影像、证据与拼贴、图形与讲解、界面与产品、抽象与质感分组
│   │       └── routes/
│   │           ├── evidence-led.md
│   │           ├── image-led.md
│   │           ├── video-led.md
│   │           ├── footage-led.md
│   │           └── hybrid.md     # 按章节组合上述路线
│   ├── notetofilm-image/
│   │   └── references/{image-design,prompts}.md、providers/cpa-images.md
│   ├── notetofilm-video/
│   │   └── references/
│   │       ├── modes.md
│   │       ├── action-prompts.md  # 动作镜头与运镜写法
│   │       ├── providers/uniapi-seedance.md
│   │       ├── resume.md
│   │       └── footage-review.md
│   ├── notetofilm-audio/
│   │   └── references/voice-and-subtitles.md
│   └── notetofilm-compose/
│       ├── assets/code-animation/  # 代码动画骨架：index.html、timing.js、motion.js、kit.js
│       ├── scripts/measure_motion.py  # 和参考片对照的运动量测量（光流，需要 OpenCV）
│       └── references/{timeline,manifest,motion,code-animation,code-recipes,motion-craft,toolbox,sound-mix,delivery}.md
├── shared/                       # 运行说明的维护源
│   ├── runtime.md
│   ├── project-format.md
│   └── commands.md
├── scripts/sync_skill_references.py
├── scripts/build_binary.py       # 构建 dist/ntf
└── runtime/notetofilm_local/      # ntf 执行代码
    ├── config.py                 # 路由解析与连接来源（环境变量、.env、Codex 配置）
    ├── inspection.py             # inspect 媒体探测与 --scan
    ├── motion.py / motion_render.py # 图层动效、关键帧与素材登记
    ├── compose.py / timing.py    # 变速、转场与音画窗口
    ├── loudness.py               # normalize 双遍响度
    ├── sheet.py / review_sheet.py # sheet 常规联系表、事件和局部放大图
    ├── changes.py / review_frames.py # 画面变化检测、显示时间和选帧解码
    ├── compare.py                # compare 多画面并排、叠合与局部放大
    ├── web_render.py             # web-render 网页动画逐帧渲染（data/text_hook.js 供文字检查）
    └── review_server.py          # serve 可拖动审阅服务
```

图中省略各技能共同的 `agents/openai.yaml` 以及 `references/runtime.md`、`project-format.md`、`commands.md`。这些引用随各技能分发，避免依赖相邻技能目录；源文件统一在 `shared/` 维护。

## 玩法怎么分

需要选择方向时可查[设计选择图](../.agents/skills/notetofilm-direct/references/design-map.md)。叙事、画面来源、风格和声音可以独立决定。手法卡编号便于检索，创作者可直接描述要达到的效果。按内容组合路线，也可使用库外方法。

导演交代要表达的事件、必须保持的事实、允许变化的部分及关键验收点。媒体技能将需要执行的内容映射到实际通道支持的请求。路线、手法和画风名称只用于设计，不扩展运行 schema。

采用标准分镜时以 `storyboard.json` 维护正文。已有脚本或独立素材可以走显式合成清单，保留可编辑来源、采用关系、时间表和实际交付文件。只在有交接价值时补充记录，避免维护两份正文。设计参考的出处及改编许可见[第三方参考与许可](../THIRD_PARTY_NOTICES.md)。

## 风格、手法与美术设定怎么分

一支片的视觉按“跟着什么定”放在三处，复盘得到的经验也按这个回写：

- 风格文件（direct 的 `styles/`）：可跨题材复用的媒介特征和方法，包括材质与线条、配色推导、字体、人物造型与表演、动作性格、镜头手感、原生转场、声音音色、生图风格段和制作方式。具体取舍由本片的表达任务决定。
- 手法卡（direct 的 `techniques/` 与 compose 的 `motion-craft.md`）：按段落要解决的问题查，和风格无关，例如推近给出新细节、动作接动作、分步展开。
- 美术设定（设计备稿与制作项目）：只属于一支片的具体人物、贯穿道具、场景和颜色含义。真实人物、参考照片和业务案例只放在这里或 `local/`。

风格文件里的实测结论写进“在 NoteToFilm 中制作”或“坑”，只写通用现象和对策，不带案例名。各层在哪里查，Agent 从 `styles/INDEX.md` 开头的“风格管哪些层”找到。

## 文件放在哪里

- 入口 `SKILL.md`：触发范围、关键决定和需要时读取的资料；纯设计时不提前加载接口与 CLI 全表。
- `direct/references/routes/`：不同画面来源与控制方式的制作方法。叙事结构和视觉语言由相应公共设计资料维护。
- 媒体技能 `references/providers/`：已有独立篇幅的供应商协议、能力边界与验证范围。新增模型先判断能否沿用现有协议说明。
- 技能 `assets/`：实际要复制到制作备稿或产物中的模板。音画表和风格配方是可选备稿，已采用正式分镜的项目以主分镜为准。导演的 `assets/shot-studies/` 放[因果草图](../.agents/skills/notetofilm-direct/references/shot-studies.md)的动图和可改写的 Pillow 制作源。
- 技能 `scripts/`：Agent 在当前 Python 里运行的诊断脚本，只读媒体，不写项目，依赖不进 CLI。compose 的 `measure_motion.py` 需要 OpenCV，只在和参考片对照时用，缺依赖时先问用户。
- `runtime/`：NoteToFilm CLI 的源码，可重复的制作能力通过 `ntf` 参数调用。技能说明引用命令；实现和行为测试在 CLI 中统一维护。
- `shared/`：共同运行说明；业务材料、媒体、私有配置和本机路径留在源码外。

需要新增玩法时优先给对应路线补选择条件；当已有方法无法覆盖且有稳定输入、产出与验收流程时再增加路线文档。只有出现独立的用户触发和工作职责，才考虑新建顶层 Skill。

## 运行与分发边界

NoteToFilm 当前形态是 CLI（`ntf`）加 Skill；Web 工作台暂不维护，以后可能增加 Server 等形态。CLI 源码与技能在同一仓库维护，`.agents/skills/` 是技能的唯一维护源；安装器复制这些文件并生成每台机器的运行定位。

| 位置 | 职责 | 依赖 |
|---|---|---|
| `.agents/skills/` | Agent 的阶段选择和制作方法 | 客户端工具与实际 `ntf` 入口 |
| `scripts/ntf.py` | 从源码启动命令 | `runtime/notetofilm_local/` |
| `runtime/notetofilm_local/` | 项目状态、媒体适配、处理与交付 | 标准库、按功能选用的媒体依赖 |
| `shared/` | 三份公共运行说明的维护源 | 同步生成各 Skill 的自包含引用 |
| `scripts/install.py` | 独立运行环境与七个技能的安装 | 根目录 `pyproject.toml`、`plugin.json` 和正式源码 |
| `scripts/package.py` | CLI 与 Skill 源码包 | 显式组件清单 |
| `tests/cli/` | CLI、媒体与分发安装回归 | `scripts/check_cli.py` 严格入口 |

CLI 与 Web 的 `app/` 相互独立。Web 保留现有服务、数据库及验证入口，当前不合并两套状态管理。路由配置使用 `configs/` 样例；地址与凭据来自环境变量、启动时读入的 `.env`（当前目录，其次源码根目录）或即时读取的 Codex 配置，详见[通道配置说明](company-protocols.md)。制作项目由用户指定目录管理。

新增 CLI 命令时修改 `runtime/` 及对应测试；调整制作方法时修改相关 Skill；公共入口说明只修改 `shared/` 再同步。分发与安装验证会移走解压源码，再从独立入口完成真实合成，检查这些边界。

## 维护与验证

更新 shared 后在源码根目录执行：

```bash
python3 scripts/sync_skill_references.py --write
python3 scripts/sync_skill_references.py --check
```

同步工具只管理源码中的三份公共引用。安装器继续生成各机器的实际运行位置；不要用源码同步替换已安装的定位文件。

技能校验检查入口元数据、整个技能内的相对引用、共享副本、打包包含项与私有文件排除。路线评审看实际选择的工具、改动和产物。叙事质量在实际成片中审阅。

### 用具体请求复查改动

按本次改动选取相关场景。以下是维护者的验证示例，制作时无需逐项执行。

| 请求或输入 | 观察什么 |
|---|---|
| 只讨论创意，人物不出镜，用自创风格 | 允许物件、记录或声音交代决定，无建项目、套风格或调用模型的附加步骤 |
| 一镜到底，只留环境声 | 不强行切镜、加配乐或启动网页渲染。能区分有意停留和意外冻结 |
| 只比三张候选图 | 直接比较，按需看原图局部，保留原件 |
| 现有页面只改一个数字，或只重配一句话 | 能找到实际来源，保留无关素材，按时长是否改变核对后续切点 |
| 扫描返回空结果、缺少字段或只有一次重叠提示 | 区分已查未报、无法判断和待复核，不要求凑出固定数量的问题 |
| 恢复已有视频任务 | 优先按旧动作和原通道查询，不重新提交已有任务 |
