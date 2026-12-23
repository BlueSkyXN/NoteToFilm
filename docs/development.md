# 开发与发版

面向修改 NoteToFilm CLI 与 Skill 的开发者。开发范围、目录职责和协作规则以仓库根目录的 `AGENTS.md` 为准（源码包不含此文件）；Web 工作台（`app/` 等）暂不维护。

## 准备环境

需要 Python 3.11 及以上，以及带 libx264、libmp3lame、aac、png、ppm 编码器的 FFmpeg 和 ffprobe。严格回归还需要 FFmpeg 的 FLAC 编解码器和文件读写支持，以便验证无损往返和混合拼接。日常合成缺少这些能力时仍可用 WAV 缓存。变化分析和事件取帧通过 PPM 管道读取旋转后的 RGB 画面。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[audio,render,test]'
```

可编辑安装后，`.venv/bin/ntf` 和 `.venv/bin/python -m notetofilm_cli` 都调用当前工作树的代码。只改 Python 源码时，下次运行即可看到改动。更改入口声明或依赖时重新执行安装命令。沿用旧包名的环境先按[迁移说明](../README.md#从旧包名升级)切换发行包。

希望在任意目录直接运行开发版时，从长期保留的主工作树做一次链接。以下命令适用于 macOS / Linux，前提是 `$HOME/.local/bin` 已在 `PATH` 中且不存在其他同名入口。

```bash
mkdir -p "$HOME/.local/bin"
ln -s "$PWD/.venv/bin/ntf" "$HOME/.local/bin/ntf"
ntf install-info
```

这个链接跟随目录中的源码。切换主工作树的分支会更换它实际运行的代码，移走该目录或卸载所在磁盘会让命令失效。需要脱离源码使用时，选择[独立安装](../README.md#只安装命令)。

在其他 worktree 里建立各自的 `.venv` 并做可编辑安装，开发时用 `. .venv/bin/activate` 或直接调用本树的 `.venv/bin/ntf`，保留原有用户级入口。对照 `ntf install-info` 的 `package` 与本树的 `runtime/notetofilm_cli/`，即使版本号相同也能辨认来源。

可选依赖如下。

| extra | 用途 | 额外要求 |
|---|---|---|
| `web` | `ntf web-render`（Playwright） | 本机 Google Chrome，或 `.venv/bin/python -m playwright install chromium` |
| `build` | 可选：`scripts/build_binary.py`（PyInstaller）本机构建 `dist/ntf`，不随发版 | — |
| `yaml` | 读取 YAML 路由配置 | — |

下文命令都用装好上述依赖的解释器执行（示例为 `.venv/bin/python`）。系统 `python3` 若缺少 edge-tts、Pillow 或 PyYAML，严格回归会在依赖检查处退出。

构建后端要求 setuptools 77 及以上。普通 `pip install` 会在隔离环境中自动取得；使用 `--no-build-isolation` 时，当前环境的 setuptools 需要满足这个版本。

## 回归

```bash
.venv/bin/python scripts/check_cli.py
```

严格回归依次检查 Python 版本、测试依赖、FFmpeg 编码器、`shared/` 与七个 Skill 的同步状态，再运行 `tests/cli/test_*.py`。要求测试数大于零，且没有失败、错误或跳过。模型通道与 TTS 使用替身，不联网，不产生费用。浏览器、原生安装和历史版本专项检查单独执行，见 [CI](#ci)。

只跑部分测试：

```bash
PYTHONPATH=runtime:tests/cli .venv/bin/python -m unittest test_company_protocols -k config_init
```

### 严格回归之外的验证

| 部分 | 怎么验证 |
|---|---|
| `web-render` 的真实浏览器渲染 | CI 有独立的 Chromium 任务。需要逐步查看画面和参数时按下方步骤渲染骨架页 |
| 真实模型通道 | 需要网络与私有连接，会产生费用，须事先获得授权；结果记入路由的 `capabilities.evidence` |
| 画面与叙事质量 | 用真实小样生成联系表（`ntf sheet`）查看 |

安装 `web` 和 `render` 并准备好浏览器后，运行 `.venv/bin/python tests/cli/check_canvas_text.py`，验证同一画布复制、离屏画布裁切和缩小文字的检查结果。此项会启动真实浏览器，独立于 `check_cli.py`。

改[可编辑镜头](../.agents/skills/notetofilm-compose/references/shot-examples.md)时另跑 `.venv/bin/python tests/cli/check_shot_examples.py`。它从浏览器画面测量柱长，对照当帧读数、竖屏换稿、定位灯起亮帧、改编号后的引导线与两个信封剪点。手动预览其他镜头时，在下面的 `web-render` 命令里把 `animation/s01` 换成对应页面，例如 `animation/s01/letter.html`，同时换用该段的镜号和时点。更新动图可从渲染的原片生成，输出到新文件，看过再替换对应的预览。

改同步回放页后，按[机柜定位示例](../.agents/skills/notetofilm-compose/references/shot-examples.md#比较视线引导和声音)导出两份对照。直接打开页面，检查两版第一次亮灯都在相对零点，退一步时灯还暗着。切换声音和播放速度，再回到事件。另把一版剪掉 0.6 秒片头，将它的事件改为 2.8 秒，复查两边是否仍对齐。

```bash
ffmpeg -n -i INPUT.mp4 -filter_complex "fps=10,scale=480:-2:flags=lanczos,split[a][b];[a]palettegen=max_colors=128:stats_mode=diff[p];[b][p]paletteuse=dither=none:diff_mode=rectangle" -loop 0 PREVIEW.gif
```

手动验证 `web-render`（在仓库根目录执行，临时制作项目建在仓库外）：

```bash
W=$(mktemp -d)
.venv/bin/python scripts/ntf.py init "$W/proj" --title web-render
mkdir -p "$W/proj/animation"
cp -R .agents/skills/notetofilm-compose/assets/code-animation "$W/proj/animation/s01"
.venv/bin/python scripts/ntf.py web-render "$W/proj" --page animation/s01 --scene s01 --preview-time 1 --preview-time 3.5 --text-check
.venv/bin/python scripts/ntf.py web-render "$W/proj" --page animation/s01 --scene s01 --text-scan 0.25
.venv/bin/python scripts/ntf.py web-render "$W/proj" --page animation/s01 --scene s01
.venv/bin/python scripts/ntf.py web-render "$W/proj" --page animation/s01 --scene s01 --range 2-3
.venv/bin/python scripts/ntf.py web-render "$W/proj" --page animation/s01 --scene s01 --range 5-6 --range 0.5-1 --range 5.5-6.5
```

预期：预览返回 `deterministic: true`，文字检查没有问题项；整片扫描返回 `text_scanned`、28 次取样、`spans` 为空；渲染得到 1280×720、30fps、7 秒的无声视频，再次执行返回 `status: reused`；`--range 2-3` 返回 `patched`、`frames_rendered: 30`，时长仍是 7 秒；三段 `--range` 返回 `ranges: [[0.5, 1.0], [5.0, 6.5]]`、`frames_rendered: 60`，时长仍是 7 秒。

## 常见改动

| 改动 | 需要同时做的事 |
|---|---|
| 新增或修改命令 | 改 `runtime/`，在 `tests/cli/` 补测试，更新 `shared/commands.md` 并同步，改相关 Skill，在 `CHANGELOG.md` 记一条 |
| 改公共说明 | 只改 `shared/` 的三份文件，再执行 `.venv/bin/python scripts/sync_skill_references.py --write` |
| 改 Skill | `.agents/skills/` 是唯一源码。相对链接必须指向文件（布局测试会检查）；职责划分见[技能布局](skill-layout.md) |
| 新增模型或通道 | 更新 `runtime/notetofilm_cli/data/models.json` 与 `configs/` 样例；能力按供应商文档、网关接受的请求、适配器已实现的字段、实测结果四层记录，未测的组合写明未测；协议变化同步[通道配置说明](company-protocols.md) |
| 新增依赖 | 放进可选 extra，说明用途；基础命令保持只依赖标准库 |
| 复用第三方代码或文本 | 在根目录 `THIRD_PARTY_NOTICES.md` 登记来源、协议、位置并附原许可文本；只复用与 GPL-3.0-or-later 兼容的内容 |

真实连接地址和密钥只放仓库根目录 `.env`（已被 git 忽略，读取顺序见[通道配置说明](company-protocols.md#地址与凭据的来源)），生图连接读取 Codex 配置。过程记录放 `local/`，不提交。

## 端到端制作验证

改完 Skill 后，用一条真实素材从头到尾做一遍，看指导文字是否够用。验证做得好不好，取决于执行的 Agent 只依靠 Skill：

- 由新会话执行，只给材料和一句任务，例如“用 notetofilm-workflow 把这份材料做成横版视频”；不提供以前版本的分镜、成片或复盘，也不让它读取 `local/` 下同一材料的旧产物。
- 维护者事后对照复盘，把卡住、靠猜或做出默认选择的地方，记成对 Skill 或 CLI 的具体修改。
- 付费生成先确定预算；用 `ntf status PROJECT --usage` 核对各模型的提交状态、登记素材数和生成视频秒数，按通道的计费方式折算，实验结束后再用账号用量核对。
- 记录、产物和预算放在 `local/<日期>-<主题>/`，不提交；材料涉及业务时也只放在那里。

同一份材料多次验证时，后几轮已经看过前面的结果，只能证明改进有效，不能证明在新题材上同样适用；隔轮换用新材料。

## CI

推送、PR 和手动运行都会触发四个独立的 CLI 任务。各自使用临时工程，不调用生成通道。

| 任务 | 触发 | 内容 |
|---|---|---|
| `cli-regression` | 推送、PR、手动 | Ubuntu 24.04、Python 3.11；安装 FFmpeg 与 `.[audio,render,test]`，检查 `ntf --version` 与 `install-info`，运行 `check_cli.py`，打源码包 |
| `cli-chromium` | 推送、PR、手动 | 在 Chromium 中检查 Canvas 和镜头样例，渲染七秒骨架页，解码局部重渲的边界帧，核对区间内外的像素 |
| `cli-windows` | 推送、PR、手动 | Windows 原生运行工作流和路径测试，验证源码包安装、中文目录、`ntf.cmd`、升级与失败回退。无需 FFmpeg |
| `cli-project-history` | 推送、PR、手动 | 在 Ubuntu 用三个固定历史提交分别生成工程，移动目录，使用当前 CLI 追溯、预览清理范围、改镜头、重新合成和解码，检查旧版成片与缓存内容 |
| `offline-regression` | 只在手动运行工作流时 | Web 的回归、前端语法检查和 Docker 镜像构建 |

Chromium 任务需要 `.[web,render]`、FFmpeg、中文字体和当前 Playwright 配套的浏览器。首次准备浏览器可运行 `python -m playwright install chromium`。在仓库根用装好依赖的解释器执行以下命令。最后一项会检查浏览器身份，避免自动改用系统 Chrome 后漏测 Chromium。

```bash
python -B tests/cli/check_canvas_text.py
python -B tests/cli/check_shot_examples.py
python -B tests/cli/check_chromium.py
```

Windows 下从仓库根运行 `python -B tests/cli/check_native_install.py`。测试自行打包、解压并安装到临时目录。工作流与跨平台路径用例可按 `cli-windows` 的配置从 `tests/cli/` 运行，`PYTHONPATH` 指向仓库的 `runtime/`。该任务关闭 Python 默认 UTF-8 模式，检验程序如何处理中文和二进制输出。

历史工程在含完整 Git 历史的仓库中运行 `python -B tests/cli/check_project_history.py`，需要 Pillow、FFmpeg 和 ffprobe。脚本用 `git archive` 提取固定提交中的 CLI，不切换工作树。0.9.0 覆盖无交付摘要的快照，0.14.0 覆盖逐镜 MOV，0.16.0 覆盖共享 WAV。历史代码仅用于生成离线小样。源码发行包不带 Git 历史，不能单独复现这一项。

## 发版

1. 定版本号。按语义化版本：0.x 阶段新增功能升次版本号，只有修复时升修订号。
2. 同步修改版本号：`pyproject.toml`、`runtime/notetofilm_cli/__init__.py`、`plugin.json`（测试会核对三者一致），以及 README 开头的“CLI 版本为”。
3. 在 `CHANGELOG.md` 把"未发布"改成发布日期。
4. 运行严格回归。
5. 发布附件按 CLI 标签存放在 `dist/cli-v<版本>/`。用 `.venv/bin/python scripts/package.py --output "dist/cli-v<版本>/notetofilm-cli-<版本>.zip"` 生成源码 ZIP。将扩展名换成 `.tar.gz` 可生成另一种源码包。将本版的 wheel 和 `SHA256SUMS` 放在同一目录。
6. 开 PR，核对上述四个 CLI 任务的结果，处理失败后再合并。
7. 打标签。仓库已有的 `v0.2.0`、`v0.3.0` 是 Web 版本，CLI 版本使用 `cli-v<版本>`（如 `cli-v0.3.0`），避免重名。
8. 在合并提交上重新生成附件，与第 5 步的逐字节比对；一致后建 GitHub Release（标题 `NoteToFilm CLI <版本>`），上传两个源码包、wheel 和 `SHA256SUMS`，先存为草稿核对标签、说明和附件摘要，再公开为 Latest。公开后下载附件，执行 `shasum -a 256 -c SHA256SUMS`。
