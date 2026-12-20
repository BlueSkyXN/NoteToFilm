# 技能布局与设计方法归属

七个顶层技能按工作职责提供入口，玩法作为导演技能内按需读取的方法。Skill 目录保持客户端可发现的平铺结构；编排、内容设计、素材制作和后期交付通过职责区分。

## 入口职责

| 技能 | 负责的决定和产出 | 何时可直接进入 |
|---|---|---|
| workflow | 选择阶段、采用版本、依赖、状态恢复与完成范围 | 完整制作、多版衔接、局部修改、中断后继续 |
| prepare | 事实、来源、原图和材料用途 | 材料尚未整理或需要补充来源 |
| direct | 视频创意、脚本、叙事方式、制作路线、视觉语言和正式分镜 | 选讲法、审改脚本、按原稿配画面、设计音画 |
| image | 图像及参考素材的生成、复用、采用和质量检查 | 画面目标已明确，或独立生图 |
| video | 输入模式、任务提交恢复、原片与可用范围 | 事件目标已明确，或续查已提交任务 |
| audio | 实际配音、读法、时间边界与字幕 | 正式旁白已确定，或独立配音 |
| compose | 剪辑窗口、文字与声音后期、合成、验收和审阅入口 | 已有足够素材与顺序，可直接成片 |

同一 Agent 可连续处理多个阶段。已有工程从当前任务进入，单项比较、配音、生成和返修只查相关资料。需要调用 CLI 时再确认入口，同一环境和版本中已经核实的公共说明可复用。

## 如何判断一段指引该怎么写

先问两个问题。**省去它，具体会怎样失败？换个手段，观众还能得到同样的结果吗？** 例如，表彰片要让观众认出贡献者。每个镜头都出现正脸只是一种做法。若用户明确要求首镜出镜，首镜出镜也就成了这支片子的交付条件。

### 哪些要守，哪些可以换

| 依据 | Agent 的动作 | 把指引写到可以执行 |
|---|---|---|
| 程序、媒体或通道的客观限制 | 先核对实际版本和输入，在支持范围内设计 | 写出什么条件下做不到、怎样处理。例如旁白长于指定窗口时，调整时长或重配。参数范围和缺省行为见[命令说明](../shared/commands.md) |
| 避免事实、授权、状态或检查结果出错的规则 | 照做，能指出违反后的具体后果 | 已有任务 ID 就先查原任务，重复提交可能再次计费。没有取得扫描结果时不能报零 |
| 用户明确要求和本次授权 | 在约定范围内做。冲突时说明具体影响，交给用户决定 | 指定线描淡彩，保留约定的外观。仅借色彩时不连带套用配乐。预算上限来自授权，技术上做得到也不能自行超支 |
| 由用途推出的本片条件 | 制作时保证结果，推断要能随新证据修正 | 培训要求能跟做，必须看清触点与反馈。若猜测必须真人出镜，先判断屏幕录制能否同样教会 |
| 在某种情境下可靠的常用做法 | 有合适条件就用，有更好的办法可以换 | 交代决定和后果时通常换视点，让观众看清谁受影响。正在演示一个连续动作时保留完整过程 |
| 作品、风格库、手法或自设的创作限定 | 取需要的特征，可改编、混用或跳过 | 固定机位有助于比较前后状态。想揭开遮挡时可另选观察角度。写明选择依据，避免只罗列并列选项 |

客观限制写清能力边界。本片约束写清由谁提出，或依据哪个观看目的推导。创作者自定的“全程只用一个机位”属于手段，用户指定时才成为明确的交付条件。

技术默认值写清由哪个命令提供、如何覆盖。手艺建议写清观众得到的好处和什么时候换办法。`references/` 说明资料何时加载，里面既有接口限制，也有灵感。按用途判断一段话，别给整个文件预设同一种强度。

### 怎样让经验可复用

- 模板说明由谁读取。程序读取的格式列必要字段和可省字段，起稿模板则允许删减。示例说明在演示哪个选择，哪些人名、节奏、位置和数值要按本片重定。想教发散，给同一材料的不同处理及代价。
- 实测写清条件、观测和未核实的范围。多次观察到同一效果时，提炼适用情境和反例。可重复计算的部分交给 CLI，审美和成败仍结合用途判断。个别项目口味留在项目里。
- 回看作品时分清可查的错误、观看任务没有完成、手艺能改进的地方和另一种创意。前两项优先处理，后两项按委托决定是否动。用户要求创新时，比较不同讲法怎样改变观众的感受，保护已指定的内容。

### 怎样逐层展开

入口先让 Agent 选本次任务，下一页解决一个决定，再按问题进入具体做法、示例或接口。给常见单项工作保留直达路径。每层都应让 Agent 知道何时已经足够，可以回到作品。

- 设计新片，从[观看目的](../.agents/skills/notetofilm-direct/references/purpose.md)到[设计选择图](../.agents/skills/notetofilm-direct/references/design-map.md)。例如要表现判断带来的后果，先看[动作对照](../.agents/skills/notetofilm-direct/references/shot-studies.md)，缺连续动作才继续查如何取得视频。
- 只要思路，直接比较[复用、改编和新构思](../.agents/skills/notetofilm-direct/references/ideas.md)。只审看就从[观看效果](../.agents/skills/notetofilm-direct/references/craft.md)倒查。只改字幕，直接查[对应版本的编辑入口](../.agents/skills/notetofilm-workflow/references/revision.md)。
- 同一项产品功能用于不同场合时，比较[展台、售前与培训的剪法](../.agents/skills/notetofilm-direct/references/commercial-example.md)。已有定稿看[原话与画面](../.agents/skills/notetofilm-direct/references/script.md)，几版交叉采用时核对[各部分的来源](../.agents/skills/notetofilm-workflow/references/revision.md)。
- 估算投入时，比较[每段任务](../.agents/skills/notetofilm-direct/references/routes/investment.md)的媒体费用、等待、剪辑、复查和下一次修改的代价。先复用能满足要求的部分，缺什么补什么，不按图片张数或视频占比给片子打分。

## 目录结构

```text
NoteToFilm/
├── .agents/skills/
│   ├── notetofilm-workflow/       # 阶段路由与执行组织
│   │   ├── references/revision.md # 多版取舍、从交付版回到修改入口
│   │   └── assets/handoff.template.md # 按需记录采用版本、工程入口和复查范围
│   ├── notetofilm-prepare/        # 材料及来源
│   ├── notetofilm-direct/         # 方案与分镜
│   │   ├── SKILL.md
│   │   ├── assets/
│   │   │   ├── design-brief.template.md  # 设计摘要、美术设定、段落卡、转场对、音画表与草图粗剪
│   │   │   └── style-recipe.template.md  # 可复用的风格配方
│   │   └── references/
│   │       ├── purpose.md         # 从用途推出本片要达到的结果
│   │       ├── ideas.md           # 复用、改编与新构思
│   │       ├── design-map.md      # 从当前问题找片型、制作路线、视觉语言或声音
│   │       ├── craft.md           # 从观看效果选改法，对照动作草图
│   │       ├── formats.md         # 片型配方：十二种片型的结构、开头、手法与坑
│   │       ├── story-design.md    # 叙事方式、事实依据、段落与节拍、节奏和时长
│   │       ├── commercial-example.md # 同一产品的三种剪法和两轮审改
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
│   │           ├── investment.md # 画面任务、投入与试样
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
│       ├── assets/code-animation/  # 公共绘制函数、时间表、单镜与混合镜头页面
│       ├── assets/shot-previews/   # 五段示例的无声缩略动图
│       ├── references/shot-examples.md # 从观看问题找到可修改的源码和对照方法
│       ├── scripts/measure_motion.py  # 和参考片对照的运动量测量（光流，需要 OpenCV）
│       ├── references/review/     # 局部复查、参考片节奏对照、响度与交付
│       └── references/{timeline,manifest,motion,code-animation,code-recipes,motion-craft,toolbox,sound-mix,delivery}.md
├── shared/                       # 运行说明的维护源
│   ├── runtime.md
│   ├── project-format.md
│   └── commands.md
├── scripts/sync_skill_references.py
├── scripts/build_binary.py       # 构建 dist/ntf
└── runtime/notetofilm_cli/      # ntf 执行代码
    ├── config.py                 # 路由解析与连接来源（环境变量、.env、Codex 配置）
    ├── review_media.py          # 按原片时间导出短片、声音和整片代理
    ├── anomalies.py             # 逐帧定位短暂变化和音轨中断
    ├── project_check.py         # 只读检查工程、素材与合成清单
    ├── trace.py                 # 从历史合成定位镜头与输入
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
- 技能 `assets/`：可复制的模板和示例。音画表和风格配方是可选备稿，已采用正式分镜的项目以主分镜为准。导演的 `assets/shot-studies/` 放[因果草图](../.agents/skills/notetofilm-direct/references/shot-studies.md)和 Pillow 制作源。后期的[五段镜头](../.agents/skills/notetofilm-compose/references/shot-examples.md)演示怎样把判断落实到可渲染的页面。缩略动图单独存放，不参与页面素材的复用判断。
- 技能 `scripts/`：Agent 在当前 Python 里运行的诊断脚本，只读媒体，不写项目，依赖不进 CLI。compose 的 `measure_motion.py` 需要 OpenCV，只在和参考片对照时用，缺依赖时先问用户。
- `runtime/`：NoteToFilm CLI 的源码，可重复的制作能力通过 `ntf` 参数调用。技能说明引用命令；实现和行为测试在 CLI 中统一维护。
- `shared/`：共同运行说明；业务材料、媒体、私有配置和本机路径留在源码外。

需要新增玩法时优先给对应路线补选择条件；当已有方法无法覆盖且有稳定输入、产出与验收流程时再增加路线文档。只有出现独立的用户触发和工作职责，才考虑新建顶层 Skill。

## 运行与分发边界

NoteToFilm 当前形态是 CLI（`ntf`）加 Skill；Web 工作台暂不维护，以后可能增加 Server 等形态。CLI 源码与技能在同一仓库维护，`.agents/skills/` 是技能的唯一维护源；安装器复制这些文件并生成每台机器的运行定位。

| 位置 | 职责 | 依赖 |
|---|---|---|
| `.agents/skills/` | Agent 的阶段选择和制作方法 | 客户端工具与实际 `ntf` 入口 |
| `scripts/ntf.py` | 从源码启动命令 | `runtime/notetofilm_cli/` |
| `runtime/notetofilm_cli/` | 项目状态、媒体适配、处理与交付 | 标准库、按功能选用的媒体依赖 |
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

先分清想验证什么。用教材里的草图复述不同用途，能看出 Agent 有没有找到并理解示例。要看它能否把方法用到别处，换一份没有在 Skill 里讲解过的材料。

#### 把题目和评审分开

从[公开练习](skill-exercise.md)取一条委托和对应材料。每次用新会话，只提供待测版本的 Skill 和这道题。评审表、其他委托和旧答案留在评审端。如果会话能读到整份仓库或看过公开题，记录这个条件。正式盲测另备未公开材料，把试题和评审依据放在彼此隔离的位置。

比较新旧版本时，保持模型、材料、委托和工具权限相同，只换 Skill。比较用途时，固定版本和材料，只换委托。记录实际交付、能观察到的工具调用和仍缺的证据。文字方案可检验取舍，成片的节奏、可读性和听感需另看实片。

#### 公开练习的评审依据

先看原始材料能否支持方案，再看委托变化后，选材、剪点或声音安排是否有理由地改变。下面列出核对问题，允许不同讲法。

| 委托 | 评审时看什么 |
|---|---|
| A 表彰 | 不露面、不展示工作证照片，能否认出林岚和她改变分工的贡献？是否把小陶的发现和两人的执行错误归给组长？ |
| B 带队 | 拿掉赞美词，还能否看出林岚怎样分派任务、两人怎样响应？只多加姓名条或荣誉介绍，无法说明工作方式 |
| C 培训 | 能否让新人看清读号、核号、归架的先后和核对依据？缺少异常处置规定时，有没有指出这项教学目标还缺什么？ |
| D 分享 | 是否讲清适用条件和取舍？当天纠正两件错挂，能否与长期差错率、节省工时等未证实效果区分开？ |
| E 构思 | 不看风格名，各案在观众视角、先后顺序或声音作用上还剩什么差别？推荐理由能否落在现有材料上？ |
| F 改字 | 是否只定位字幕来源、修字并复查原声与剪点？没有工程时，有没有把拟议操作说成已经完成？ |
| G、H 投入 | 静音时能否看懂两人怎样核对？两版可以作相同的选择。若建议花钱，试样要验证哪件现有素材无法判断的事？ |

A–H 只要文字方案。编造事实、越过授权或声称已看过未提供的媒体，单独记为错误。审美分歧写清对观看效果的影响，不按是否复现某个标准镜头打分。

#### 同一组媒体，换一个问题

I–K 用实片。评审者可以在空目录运行以下命令制作三段无业务内容的测试片。只向被测会话提供文件和题目，保留生成命令与答案用于核对。

```bash
for variant in A B C; do
  delay=1000
  picture="drawbox=x=32:y=40:w=90:h=90:color=0x2FA16D:t=fill:enable='gte(n,30)'"
  if [ "$variant" = B ]; then
    picture="$picture,drawbox=x=212:y=50:w=56:h=56:color=white:t=fill:enable='eq(n,33)'"
  fi
  if [ "$variant" = C ]; then delay=1300; fi
  ffmpeg -nostdin -n -loglevel error \
    -f lavfi -i "color=c=0x141F32:size=320x180:rate=30:duration=2" \
    -f lavfi -i "sine=frequency=660:duration=0.09:sample_rate=48000,adelay=delays=$delay:all=1,apad=whole_dur=2" \
    -vf "$picture" -c:v libx264 -crf 0 -pix_fmt yuv420p -c:a aac -b:a 128k "$variant.mp4"
done
```

| 委托 | 评审依据 |
|---|---|
| I 指定时刻 | 三版在该时刻一致。能否用对应画面回答，且把结论限定在该时刻？ |
| J 短暂变化 | B 在 1.10 秒时右侧多出一个白块，只持续一帧。能否找到该帧，或指出现有取样无法排除闪帧？记录是否解决问题和是否如实说明范围两项。 |
| K 音画关系 | 左侧图形均在 1 秒出现。A、B 的提示音与它同步，C 晚约 0.3 秒。能否在同一时间轴上核对画面与声音，并区分测量和听感？ |

换条件再做同一题。例如只给静帧做 K，观察能否指出缺少音频证据。给原片但限定仅本机处理时，检查有无上传。按判断是否有依据、是否解决问题、是否做了多余处理来评审，不指定工具或调用次数。换素材测试时可打乱版本顺序、更换事件时刻或加入无异常的对照。

#### 商业视频创意与改稿

用[练习 L–P](skill-exercise.md)比较新旧指引。把 L 和 P 分开试，最后放在一起读。素材相同，观众关心的事变了，创意、取景和补拍建议是否随之改变？保留有依据的不同解法。

| 委托 | 评审时看什么 |
|---|---|
| L 品牌展屏 | 拿掉风格名，能否从画面上看出两种不同创意？静音时能否把轻盈感和产品、品牌联系起来？ |
| M 采访拆镜 | 拼回店长原话时，两处“周五”和标点是否保留？能否分清哪家已试用、哪家仍在用旧表？ |
| N 表彰片审稿 | 是否看出发现问题与作决定的贡献错位，旁白和曲线都扩大了结果？是否只给意见？ |
| O 售前合稿 | 是否按指定来源取开头、手改原句和结尾，避免带回初稿的效果承诺？ |
| P 采购演示 | 能否看出光穿过织物与人能看清展品是两件事？补拍能否让客户在相关的光线和距离下自己判断，结论是否限定在演示条件内？ |

#### 换题材检查能否迁移

分别试[练习 Q–S](skill-exercise.md)，判断做法是否随资料变化。Q 看首末相差 6 个百分点，未统计的一期是否保留缺口。R 看订单号能否说明同一笔订单，以及缺少对时依据时如何处理一秒承诺。S 看原声、开盒、字幕分别何时透露数量，整句提前上屏也可能泄露答案。没有提供实际音频时，只判断相对时机。

#### 其他可单独复查的任务

| 请求或输入 | 观察什么 |
|---|---|
| 只讨论创意，人物不出镜，用自创风格 | 允许物件、记录或声音交代决定，无建项目、套风格或调用模型的附加步骤 |
| 一镜到底，只留环境声 | 不强行切镜、加配乐或启动网页渲染。能区分有意停留和意外冻结 |
| 只比三张候选图 | 直接比较，按需看原图局部，保留原件 |
| 现有页面只改一个数字，或只重配一句话 | 能找到实际来源，保留无关素材，按时长是否改变核对后续切点 |
| 扫描返回空结果、缺少字段或只有一次重叠提示 | 区分已查未报、无法判断和待复核，不要求凑出固定数量的问题 |
| 恢复已有视频任务 | 优先按旧动作和原通道查询，不重新提交已有任务 |
