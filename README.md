# NoteToFilm CLI 与七个制片 Skill

用一个 Agent 和七个 Skill 整理材料、设计分镜、制作图片／视频／配音，再通过 `ntf` 完成剪辑、字幕、声音后期与 MP4 交付。项目、素材和历史成片保存在本机；图像、视频和 Edge TTS 按配置访问外部服务。

NoteToFilm 目前有两种形态：**NoteToFilm CLI**（命令 `ntf`）加七个 Skill，是当前的开发重点；Web 工作台（`app/`，说明见 `WEB.md`）暂不维护。以后可能增加 Server 等形态，`ntf` 专指命令行形态。

Python 发行包和插件 ID 为 `notetofilm-cli`，模块源码位于 `runtime/notetofilm_cli/`，七个 Skill 的源码位于 `.agents/skills/`。CLI 版本为 **0.20.1**，制作项目 schema 保持 **1**。工作原理、网关接入、错误处理和开发说明见[文档索引](docs/README.md)。

## 开始使用 ntf

已有可用的命令时，在制作项目所在的目录运行。`install-info` 中的 `package` 和 `python` 可以确认当前使用的代码与解释器。

```bash
ntf --version
ntf install-info
ntf --help
```

两种安装方式都需要 Python 3.11 或更高版本，处理媒体还需要 FFmpeg 和 ffprobe。装好后可直接运行 `ntf`，也可用同一环境的 Python 调用 CLI。

| 安装方式 | 适用场景 | 更新方式 |
|---|---|---|
| **稳定版安装** | 日常制作。从[发行页](https://github.com/BlueSkyXN/NoteToFilm/releases)下载对应版本的 ZIP 或 tar.gz，[只安装命令](#只安装命令)或[同时安装七个 Skill](#安装到其他客户端) | 安装后可移走源码。升级时沿用原安装方式和目录，加 `--upgrade`。使用 0.20.0 或更早的安装器时，还要带上原来的 `--with-*` |
| **源码开发安装** | 需要修改代码。在长期保留的工作树里做[可编辑安装](#从仓库运行) | 源码改动在下次运行时生效。依赖、包名或命令入口变化时重新安装 |

已有 Python 环境、只需要 CLI 时，也可用 `python -m pip install /path/to/package.whl` 安装发行页的 wheel，将路径换成实际文件。wheel 不含七个 Skill，升级也使用 pip。旧版本的文件名和调用方式见该版本随附的 README，切换包名时按[迁移说明](#从旧包名升级)操作。

### 只安装命令

在解压后的源码包根目录执行。下面的 macOS / Linux 示例假设 `$HOME/.local/bin` 在 `PATH` 中。安装器只在指定位置创建入口，保留其他同名命令，不改 Shell 配置。

```bash
python3 scripts/install.py --runtime-only \
  --runtime-dir "$HOME/.local/share/notetofilm-cli" \
  --bin-dir "$HOME/.local/bin"
ntf --version
```

若目录不在 `PATH` 中，可直接运行安装结果里的 `ntf_command`。`--bin-dir` 可省略。Windows 的命令入口为 `ntf.cmd`。同一环境中也可通过 Python 调用，例如上面的独立安装可运行以下命令。

```bash
"$HOME/.local/share/notetofilm-cli/venv/bin/python" -I -m notetofilm_cli --version
```

基础安装无需下载第三方 Python 依赖。按需加 `--with-audio` 配音、`--with-render` 制作联系表和渲染图文，或 `--with-web` 渲染网页动画。功能和依赖见[安装到其他客户端](#安装到其他客户端)。

## 从仓库运行

在准备开发的仓库或工作树根目录执行。若已建好环境，跳过第一行。激活后，命令和 Python 模块都使用这个工作树的代码。

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[audio,render]'
ntf install-info --require-audio --require-render
python -m notetofilm_cli --version
```

可编辑安装会跟随该目录的源码变化。切换工作树后请切换环境，或直接用该工作树的 `.venv/bin/ntf`。不安装包时仍可用 `python3 scripts/ntf.py --help`，离开仓库则传入脚本的绝对路径。详见[开发环境与工作树](docs/development.md#准备环境)。

`scripts/build_binary.py` 可生成自带 Python 的本机程序，不含网页动画渲染。使用时保留整个 `dist/ntf-runtime/` 目录，源码更新后重新构建。常规发行包无需分发这套运行库。

## 先合成一条离线样片

在具备媒体依赖的环境中，从仓库根目录执行：

```bash
python3 examples/create_media_fixture.py --output /path/to/new-demo --render
ntf inspect /path/to/new-demo/output/video.mp4 --decode --expect-width 640 --expect-height 360 --expect-fps 15 --expect-duration 4.6 --expect-audio yes
```

输出约 4.6 秒的 H.264／AAC 视频，包含图片与视频混排、裁剪、末帧延长、旁挂字幕和四种声音策略。素材来自程序生成的图案和测试音，整个示例不调用模型或配音服务。每次选择新目录；字幕烧录与详细输出见 [离线媒体示例](examples/MEDIA_FIXTURE.md)。

## 使用七个 Skill

支持项目技能的客户端可从本仓库的 `.agents/skills/` 发现入口。委托制作时可以直接给材料和用途。

> 用 notetofilm-workflow 把这些材料做成给新同事看的横版讲解视频。只用本机已有资源。

工作流 Skill 指导 Agent 选择讲法、制作并检查首版。已有明确规格、原稿、授权或预算时一起说明。只想先看分镜时，直接说“先给分镜，暂不制作”。

| Skill | 负责的工作 |
|---|---|
| `notetofilm-workflow` | 阶段、依赖、多版衔接、局部修改和中断后继续 |
| `notetofilm-prepare` | 材料、来源、原图和制作目标 |
| `notetofilm-direct` | 视频创意、脚本与审稿、制作路线、画风、正式旁白和分镜 |
| `notetofilm-image` | 生图、参考编辑、图片复用与采用 |
| `notetofilm-video` | 视频片段提交、查询、下载与选片 |
| `notetofilm-audio` | Edge TTS、读法、实际时长和字幕边界 |
| `notetofilm-compose` | 动效、剪辑、文字与声音后期、成片检查和审阅 |

只想讨论创意、写脚本、审稿或按定稿配画面时，可以直接用 `notetofilm-direct`，无需建项目。看[同一项产品功能的三种剪法](.agents/skills/notetofilm-direct/references/commercial-example.md)，比较展台循环屏、售前演示和上岗培训各自值得保留的画面。

想看具体镜头怎么做，可以打开[可修改的动画示例](.agents/skills/notetofilm-compose/references/shot-examples.md)。从[机柜定位](.agents/skills/notetofilm-compose/assets/shot-previews/locator.gif)看点击与反馈，从[锁舌与卡槽](.agents/skills/notetofilm-compose/assets/shot-previews/latch.gif)看模块怎样锁住，从[一封信的旅程](.agents/skills/notetofilm-compose/assets/shot-previews/letter.gif)看同一物件怎样跨镜。每段都附带本地源码，支持换数据、改时点和重新渲染。

改版后想看观众能不能更快找到那盏灯？先看[原版与引导版对照](.agents/skills/notetofilm-compose/assets/shot-previews/locator-compare.gif)。如果两版在不同时间亮灯，用 `ntf compare old.mp4@3.4 new.mp4@4.6 --window 1 2 --output review/light` 对齐各自的第一次亮灯。打开 `review/light/index.html` 可循环播放、逐步查看。需要 `render`，可选配乐见[示例做法](.agents/skills/notetofilm-compose/references/shot-examples.md#比较视线引导和声音)。

按任务进入需要的 Skill。让同一份材料做表彰片，先看观众能否认出贡献者。做培训片，先看能否照着做对。导演从[用途](.agents/skills/notetofilm-direct/references/purpose.md)选择[讲法与投入](.agents/skills/notetofilm-direct/references/design-map.md)，已有方案或局部修改直接从相应环节开始。详见[技能布局](docs/skill-layout.md)。

## 安装到其他客户端

在源码根目录运行，目标路径由使用者选择，且与源码目录分开：

```bash
python3 scripts/install.py \
  --skills-dir /path/to/client/skills \
  --runtime-dir /path/to/notetofilm-cli \
  --bin-dir "$HOME/.local/bin" \
  --with-audio --with-render --with-web
```

安装器为 CLI 建立独立 Python 环境，复制七个 Skill，并在每个 Skill 的 `references/runtime.md` 开头记录配套入口。客户端按自身要求重新加载技能。安装后源码可移走。

| 安装结果 | 用途 |
|---|---|
| `ntf_command` | 运行环境中命令的绝对路径，供 Skill 和自动化固定版本来源 |
| `bin_command` | 传入 `--bin-dir` 时创建或复用的快捷入口。遇到其他同名命令时换目录或省略这个选项 |
| `python_module_argv` | 同一环境的 Python 模块调用参数。脚本可在该数组后追加子命令和参数，再交给 `subprocess.run` |

首次安装时按需选择依赖，省略所有 `--with-*` 选项仍能处理已有媒体。使用 wheel 或可编辑安装时，方括号内是对应的 Python extra。

| 需要的功能 | 安装器选项 | Python extra |
|---|---|---|
| Edge TTS 联网配音 | `--with-audio` | `[audio]` |
| JPEG 联系表、逐帧异常定位、图层动效和 Pillow 文字处理 | `--with-render` | `[render]` |
| 网页动画逐帧渲染 | `--with-web` | `[web]` |

`--with-web` 安装 Playwright。可使用本机 Chrome，缺少浏览器时用对应环境的 Python 执行 `-m playwright install chromium`。子帧模糊和局部重渲另需 `render`。JSON 和 TOML 使用标准库，YAML 配置需要 `[yaml]`。安装后按需用 `ntf install-info --require-audio --require-render --require-web` 检查。

### 升级安装器管理的 CLI 和 Skill

使用新版源码包里的安装器。整套升级时沿用原来的 `--runtime-dir` 和 `--skills-dir`，升级后在客户端重新加载技能。只装过 CLI 时用 `--runtime-only` 代替 `--skills-dir`。换目录或改用另一种安装方式时，选用新的空目录单独安装，避免让客户端同时加载两套同名技能。

```bash
python3 scripts/install.py --upgrade \
  --runtime-dir /path/to/notetofilm-cli \
  --skills-dir /path/to/client/skills
```

完整升级会重建 Python 环境。当前源码的安装器沿用 `installation.json` 中记录的功能，新增功能用 `--with-audio`、`--with-render` 或 `--with-web`，取消对应功能用 `--without-audio`、`--without-render` 或 `--without-web`。例如保留图文功能、取消网页动画，只需在原命令中加 `--without-web`。自行装进环境的其他包需要另行处理。使用 **0.20.0 或更早的安装器** 时，请显式带上所有要保留的 `--with-*` 选项，并自行备份改过的 Skill。

当前安装器替换七个 Skill 前，会把有本地改动的目录存为运行目录旁的 `.tar.gz`，结果中的 `skills_backup` 和 `backed_up_skills` 列出备份位置和内容。旧版安装没有文件摘要，首次升级会备份整套。要保留自己的修改，请先解压到其他目录，再把需要的内容合入新版。

仅安装过 CLI 且希望复用解释器和依赖时，可用 `--runtime-only --upgrade --code-only` 只更新代码，省略功能选项。启动检查失败时恢复旧包。

### 从旧包名升级

命令仍是 `ntf`，原制作项目无需迁移。新脚本使用 `python -m notetofilm_cli`。兼容入口继续支持 `python -m notetofilm_local` 和原来的模块导入。升级后用 `ntf install-info` 核对 `package` 指向 `notetofilm_cli`，并检查 `python` 是否为目标环境的解释器。

- **用安装器安装的 CLI 或 Skill**　按上面的[升级步骤](#升级安装器管理的-cli-和-skill)操作。安装器识别旧标记，升级后写入新标识。
- **用 pip 或可编辑模式安装的旧包**　两个发行包都提供 `ntf`。在目标虚拟环境里先卸载旧发行包，再安装新 wheel 或从新版源码重新做可编辑安装。沿用原来需要的可选依赖。例如在新版源码根目录执行以下命令。

```bash
python -m pip uninstall notetofilm-local
python -m pip install -e '.[audio,render]'
ntf install-info
```

## 配置图像与视频通道

```bash
ntf config-init /path/to/routes.json
ntf routes --config /path/to/routes.json
```

初始文件包含七条待配置路由；需要按实际网关确认地址、认证、模型、协议和能力后使用。`configs/` 提供通用结构及协议样例。协议和能力由配置声明，支持 `openai-images`、`ark-video`、`newapi-video`、`gemini-veo`；各模型实际可用模式取决于所选服务。

密钥不写进路由配置和 Skill。地址与密钥有两种来源：

- **环境变量或 `.env`**　变量名如 `NTF_UNIAPI_BASE_URL`、`NTF_UNIAPI_API_KEY`，`.env` 每行写一个 `NAME=value`。从源码运行时放在仓库根目录（已被 git 忽略），用安装器装出的 `ntf` 时放在运行命令的目录，也可用 `NTF_ENV_FILE` 指定文件。
- **Codex 配置**　路由连接写 `"codex_provider": "selected"` 时，每次请求即时读取 Codex 配置中当前 provider 的 `base_url` 与令牌；也可写具体 provider 名称。`configs/cpa-uniapi.example.json` 的生图连接按此方式与 Codex 共用。

同时设置时，环境变量优先于 `.env` 和 Codex 配置，路由配置里直接写的 `base_url` 优先于三者。完整顺序见[地址与凭据的来源](docs/company-protocols.md#地址与凭据的来源)。

`ntf routes --config FILE` 显示每条路由的地址来源、凭据来源和实际读取的 `env_files`。仍可用 `--connections-file /path/to/connections.private.json` 为单次调用绑定私有连接。业务材料和生成媒体放在源码之外。请求、模式及失败处理见 [通道配置说明](docs/company-protocols.md)。

提交结果不明时先检查动作状态。已有任务可用 `ntf ready PROJECT` 查看 `resumable`，再用 `ntf run PROJECT --action ID --poll-only` 查询或下载。`--retry` 和 `--force` 可能产生新费用。

## 制作项目与修改

| 文件或目录 | 内容 |
|---|---|
| `project.json` | 制作说明、声音、画幅和默认路由 |
| `sources/`、`materials.md` | 原始资料、来源索引与可讲事实 |
| `storyboard.json` | 使用标准分镜时的正文与镜头来源，`views/` 提供阅读版 |
| `workflow.json` | 当前动作及依赖 |
| `state.json` | 已执行尝试、素材、采用关系和状态 |
| `assets/` | 实际取得的图像、视频与音频 |
| `renders/` | 各版成片、清单和时间表 |

重新规划前，用 `ntf impact PROJECT --storyboard` 预览 `removed`。执行 `ntf plan PROJECT` 后，`removed` 列出本次移出的动作，`resumable` 列出仍可续取的任务。已移出计划的动作不参与普通 `run`。用 `--poll-only` 取回计划外或输入已变的结果后，从 `executed[].outputs` 找到素材 ID，核对后按需用 `ntf select` 采用。

接手工程时，可用 `ntf check PROJECT` 只读核对素材、采用关系和登记文件。检查一份剪辑清单时加 `--manifest FILE`，查看 `issues` 中的文件、字段和修正建议。需要保存时间表时再用 `compose --plan-only`。交付多音轨成片时，用 `ntf inspect FINAL_FILE --decode --all-streams` 检查各路音视频能否解码。各音轨都有声音要求时再加 `--audio-check`，详见[检查说明](shared/commands.md)。

接手旧片时，先用 `ntf trace PROJECT` 核对合成版本。用 `ntf trace PROJECT --render ID` 看镜头表，加 `--at 12.4` 或 `--scene s03` 追到该版采用的画面、声音和字幕。秒数和镜头 ID 按实片替换。另行剪辑或混音的版本请保留最终时间表和[修改入口](.agents/skills/notetofilm-workflow/references/revision.md)。

如果只改第三镜的一句旁白，分镜项目可以先用 `ntf impact PROJECT --storyboard` 预判要重做的动作，再重新 `ntf plan`、重配该句。已有剪辑清单时直接修改源清单。用下列命令先比较，再合成，最后核对新版。把 `OLD` 和 `NEW` 换成合成 ID，`s03` 换成实际镜头 ID。

```sh
ntf diff PROJECT --from OLD --manifest FILE --expect-scene s03
ntf compose PROJECT --manifest FILE --reuse-from OLD
ntf diff PROJECT --from OLD --to NEW --expect-scene s03
```

新声音适合原来的镜头窗口时，可以沿用该镜画面。片长变了还要复查随之后移或提前的切点和音乐。移交工程前用 `ntf check PROJECT --portable` 核对原件和历史版本。同一项目的写状态命令串行执行，远端已提交任务可以并行处理。

支持按现有图音直接合成、图片与视频混排、图层关键帧、裁切与变速、跨镜转场、字幕配字、背景轨、混音、双遍响度校准和审阅页。审片时，Agent 可以用客户端直接查看允许读取的音视频。判断动作和声音的衔接要保留前后过程，横向比较可用 `ntf sheet` 或 `ntf compare` 并排看画面，查冻结、黑场和静音区间可用 `ntf inspect --scan`。需要准确又连续的图解动画时，可以写一个按时间绘制的网页，用 `ntf web-render` 逐帧渲染为项目素材（需要 `web` 可选依赖与 Chromium 或 Chrome）。

只想核对现有视频时，无需建项目。用 `ntf proxy film.mp4 --width 960 --output review/proxy.mp4` 做全片小样。怀疑某处闪了一帧或短暂断音时，可用 `ntf inspect film.mp4 --anomalies` 定位，再按建议区间用 `ntf clip` 截取带前后动作的短片。两个导出命令都保留原片并另存时间映射。详见[从异常时段截取复查片段](docs/tutorial.md#从异常时段截取复查片段)。

长片可用 `ntf sheet film.mp4 --adaptive --budget 48 --output overview` 选取最多 48 个不同的源帧。图解中的节点、状态灯或数字变化很小，试用 `ntf sheet film.mp4 --changes --output details` 查看全景位置和前后放大图。已知某处应当出现什么时，用 `--events` 核对指定时点，即使那里没有检测到变化。需要 `render`，用法见[审片示例](docs/tutorial.md#4-看出片子哪里不对)。

### 占用、清理与缓存复用

```sh
ntf storage PROJECT                        # 按用途统计文件大小
ntf clean PROJECT --render ID              # 预览某一版可清理的合成临时文件
ntf cache PROJECT --max-bytes 1000000000   # 预览把共享缓存降到 10 亿字节以内
```

三条命令都只读。核对候选路径、制作原件和工程外引用后，在 `clean` 或 `cache` 命令后加 `--apply` 才会删除。共享缓存由多个版本共用，回收后可从原件重建。

新成片登记后默认已移除本次的临时文件，需要排查时在 `compose` 或 `run` 后加 `--keep-intermediates`。镜头画面和声音分开缓存，合成时加 `--reuse-from OLD` 可跳过已核验的部分。例如只改一镜的配音、其他条件不变时，只需重做这一镜的声音。清理范围、缓存格式和统计口径见[命令说明](shared/commands.md)。

## 开发、验证与打包

```bash
python3 -m pip install -e '.[audio,render,test]'
python3 scripts/check_cli.py
version=X.Y.Z  # 替换为待发布的 CLI 版本号
python3 scripts/package.py --output "dist/cli-v${version}/notetofilm-cli-${version}.zip"
```

命令请用装好上述依赖的解释器执行；环境准备、回归不覆盖的部分与发版步骤见[开发与发版](docs/development.md)。严格入口要求测试数大于零、无失败且无跳过，包含真实本地媒体处理、协议与恢复测试，以及从源码包安装七个 Skill 和真实 CLI、移走源码后再合成与检查的验证。模型与 TTS 使用测试替身。

改 `shared/` 下的公共说明后，运行 `python3 scripts/sync_skill_references.py --write` 同步到七个 Skill。

分发器按 CLI 组件清单收集 CLI 源码、技能、配置样例、示例生成器、文档和测试。ZIP 与 tar.gz 都保留仓库布局；不复制 Web 应用、已安装环境、制作项目或 `local/`。解压后从其中的 `README.md` 开始。

GitHub Actions 在推送和 PR 时运行四项 CLI 检查，包括严格回归、真实 Chromium 渲染、Windows 安装与升级、历史工程移交与返修。各项依赖和本地复现方法见[开发与发版](docs/development.md#ci)。Web 工作台的 `offline-regression` 仍只在手动触发时运行。

## 当前边界

- 自动化检查覆盖协议处理、项目状态与媒体技术规格；真实服务连通性及内容质量需要按实际环境验收。
- Edge TTS 需要联网，服务返回时间边界后才能生成对应字幕；缺少边界时保留缺项。
- 复杂摄影动作与人物／设备连续性由素材及生成服务承担，按镜头选择参考与可用区间。
- 当前没有拖拽时间线、跨设备账号或集中调度服务；本地项目状态由 CLI 管理。

## 许可

NoteToFilm 以 GPL-3.0-or-later 发布，全文见 [LICENSE](LICENSE)。从第三方复用或改编的代码和文本遵循原作者的协议，来源与位置见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
