# 定位 NoteToFilm CLI

文档中的 `ntf` 指 NoteToFilm 的命令行形态（NoteToFilm CLI）。Skill 通过它管理项目、调用模型通道、处理媒体和交付；`ntf --version` 显示 `NoteToFilm CLI <版本>`。

## 选择与当前任务匹配的入口

只在要运行命令时定位。首次使用、切换工作树或更换环境后，用所选入口运行 `install-info`。核对 `version`、`package` 和 `python`。不同工作树可能显示同一版本，按 `package` 的实际目录辨认。

| 当前任务 | 用哪个入口 |
|---|---|
| 在指定源码仓库或工作树开发、验证 | 优先用该工作树的 `.venv/bin/ntf`，或让对应解释器运行 `scripts/ntf.py`。核对 `package` 指向该树的 `runtime/notetofilm_cli/`。离开仓库时使用绝对路径 |
| 使用安装器交付的 Skill | 本文件开头有定位信息时，优先用配套的 `ntf_command`。宿主只允许 Python 时，按 `python_module_argv` 的顺序追加子命令与参数。其他同套件技能按 `skill_locations` 查找 |
| 日常制作，未指定安装位置 | 直接使用 `ntf`。若命令不在 `PATH` 中，使用已知安装位置的命令，或用装有该包的解释器执行 `python -m notetofilm_cli` |

当前工作目录决定相对项目路径和配置读取位置。要调用另一个目录下的 CLI，传入入口绝对路径，保留制作目录。仓库里的 `dist/ntf` 是单独构建的版本，不能用它判断未构建的源码修改。

复用已经核实的入口。缺少所需命令时先查 `--help` 和版本，避免把另一个工作树的 CLI 当作当前版本。找不到可用入口时说明缺口，继续不依赖 CLI 的部分。只在任务需要且用户授权后安装。素材处理依赖 FFmpeg 和 ffprobe，配音、图像处理和网页动画按需用 `install-info --require-audio --require-render --require-web` 中的相应选项检查。

## 配置与制作项目

`ntf config-init FILE` 生成七条未配置路由。通用样例在仓库 `configs/`；图像与视频使用独立连接时，分别引用地址和凭据。使用前读取通道说明并用 `ntf routes --config FILE` 核对；模板中的 evidence 区分服务实测与运行代码联通，模型 ID 不决定接口协议。

连接地址与凭据不写入 Skill、路由配置或制作项目。`.env` 文件每行 `NAME=value`，命令启动时读取，读入的值不覆盖已有的环境变量。读取顺序：设置了 `NTF_ENV_FILE` 时只读它指定的文件；否则先读当前工作目录的 `.env`，再读源码根目录的 `.env`（已被 git 忽略；只有从源码、可编辑安装或仓库内构建的 `dist/ntf` 运行时才有，安装器装出的入口只读当前目录）。先读到的文件优先。

地址依次取：路由配置里直接写的 `base_url`；`base_url_env` 指向的环境变量；路由连接声明 `codex_provider` 时，每次请求读取 Codex 配置（`$CODEX_HOME/config.toml` 或 `~/.codex/config.toml`）中该 provider 的 `base_url`，`selected` 表示 Codex 当前选用的 provider。密钥取认证所引用的环境变量；声明了 `codex_provider` 的连接也可以用 Codex 配置里的令牌。

用 `ntf routes --config FILE` 查看每条路由的 `connection_source` 与 `credential` 来源，`env_files` 列出实际读取的 `.env`，不输出具体值。真实素材和具体业务案例保存在用户指定的制作项目。

## 安装与更新

需要把整套技能交付给其他客户端时，从仓库运行 `python3 scripts/install.py --skills-dir /path/to/client/skills --runtime-dir /path/to/tool --with-audio --with-render --with-web`。`--with-web` 只装 Playwright，浏览器用本机 Chrome，没有时用安装目录里的 Python 执行 `-m playwright install chromium`。两个目标目录与源码分开，技能目录由用户指定。

只交付 CLI 时使用 `--runtime-only` 并省略 `--skills-dir`。工具拥有独立 Python 环境，主机仍需 Python 3.11+。要直接输入 `ntf`，可用 `--bin-dir DIR` 指定已在 `PATH` 中的命令目录。安装器输出 `ntf_command` 和 `python_module_argv`，指定快捷入口时还返回 `bin_command`。

完整升级沿用原目录和安装方式，加 `--upgrade`。当前安装器按安装记录保留未明确更改的功能，增加用 `--with-audio`、`--with-render`、`--with-web`，取消用对应的 `--without-*`。改过的 Skill 会先备份到运行目录旁，旧版没有摘要时备份全部七个。查看 `skills_backup` 和 `backed_up_skills`，再让客户端重新加载。使用 0.20.0 或更早的安装器时，升级前自行备份并带齐要保留的 `--with-*`。

已有本安装器管理的 runtime-only 工具时，从新版本源码运行 `python3 scripts/install.py --runtime-only --upgrade --code-only --runtime-dir /path/to/tool`。该模式复用解释器、启动器和依赖，只替换代码及版本记录；成功保留 `code-backups/`，启动检查失败恢复原包。不要同时传入 `--with-audio`、`--with-render`、`--with-web` 或 `--skills-dir`。完成后用原命令检查 `--version` 与 `install-info`；已注册技能的安装使用普通 `--upgrade` 流程。
