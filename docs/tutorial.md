# 入门：从安装到一支能看的片子

这份说明给第一次用 NoteToFilm 的人和 Agent：先不花钱做出一支完整的短片，再加入视频生成，最后用工具看出片子哪里慢、哪里乱。命令细节见[命令说明](../shared/commands.md)，制作方法在各 Skill 里。

## 1. 安装并检查

按[安装说明](../README.md#开始使用-ntf)选择独立安装或可编辑安装。本例会用到配音、图文和网页动画，三组可选依赖都要装：

- **安装器**：加 `--with-audio --with-render --with-web`。
- **源码环境**：激活虚拟环境后，在仓库根目录执行 `python -m pip install -e '.[audio,render,web]'`。

另需 FFmpeg 和 ffprobe。网页动画需要 Playwright 的 Chromium 或本机 Google Chrome，两者都没有时用装好依赖的 Python 执行 `python -m playwright install chromium`。装好后检查：

```bash
ntf install-info --require-audio --require-render --require-web
```

`verification.passed` 为 `true` 即可继续；为 `false` 时，按 `checks` 里未通过的项补装。这项检查不启动浏览器，缺少浏览器会在渲染时报 `web_browser_missing`。下文的 `ntf` 可换成安装器返回的 `ntf_command`，也可在装有该包的环境中换成 `python -m notetofilm_cli`。

## 2. 先做一支不花钱的片子

配音用 Edge TTS（联网、免费），画面用代码动画，不调用付费的图像和视频接口。整支片子写成 `demo/animation/film/` 里的一个页面，渲染后登记为采用位 `web.film`，分镜的每一镜从这段视频里取自己的一段。下面的命令在存放 `demo/` 的目录里执行。

1. 建项目，保存分镜，生成计划，再配音。画面由代码动画提供的镜头用 `visuals` 指向 `web.film`，`ntf plan` 就不会给它排生图、生视频的动作；不写 `visuals` 的镜头会按 `visual_prompt` 排生图，要走付费通道。

   ```bash
   ntf init demo --title 示例
   ntf storyboard demo --file storyboard.json
   ntf plan demo
   ntf run demo --kind audio
   ```

   分镜示例，旁白换成自己的材料（`trim_start` 下一步再填）：

   ```json
   {"schema_version": 1, "scenes": [
     {"id": "s01", "narration": "通知已到，包裹还在推车上。", "visuals": [{"selection": "web.film", "trim_start": 0}]},
     {"id": "s02", "narration": "先上架，再发通知，顾客到店就能取走。", "visuals": [{"selection": "web.film", "trim_start": 0}]}
   ]}
   ```

   `storyboard` 只保存分镜，`plan` 才生成动作；跳过 `plan` 直接 `run` 会返回 `plan_missing`。

2. 按实际配音定片长，并导出页面用的镜头窗口和逐词时间。先把 compose Skill 的[代码动画骨架](../.agents/skills/notetofilm-compose/assets/code-animation/index.html)（`assets/code-animation/`）复制到 `demo/animation/film/`，再导出：骨架自带一份示例 `film-timing.js`，复制晚了会盖掉导出的真实时间表。

   ```bash
   mkdir -p demo/animation && cp -R <compose Skill 目录>/assets/code-animation demo/animation/film
   ntf timing demo --apply --js animation/film/film-timing.js
   ```

   然后把每镜的 `trim_start` 填成它在整片里的开始秒数，即 `timing --apply` 写进分镜的 `planned_window.start`（例如两镜各 4 秒时，s02 填 4）。在项目里当前的 `demo/storyboard.json` 上改，改好再用 `ntf storyboard demo --file FILE` 保存；拿定片长之前的旧文件保存会丢掉片长和窗口，需要重新 `timing --apply`。

3. 写页面。只有图形时从骨架的 `index.html` 改起（另存为 `film.html`，时间从 `film-timing.js` 取）；要和视频片段同屏时用 `hybrid.html`（第 3 节）。用 `SC` 判断当前镜头，字和动作写在 `W('镜头', '词')`（单个词）或 `P('镜头', '短语')` 上，落在说到它的那一刻。写法见 [代码动画素材](../.agents/skills/notetofilm-compose/references/code-animation.md)。

4. 渲染、合成、检查：

   ```bash
   ntf web-render demo --page animation/film/film.html --scene film --text-scan 0.25   # 先扫一遍出界、重叠和过小的字
   ntf web-render demo --page animation/film/film.html --scene film --subframes 4
   ntf plan demo && ntf run demo --kind compose
   ntf inspect demo/renders/<版本>/video.mp4 --scan --timeline demo/renders/<版本>/timeline.json
   ntf sheet demo/renders/<版本>/video.mp4 --output review/sheet --timeline demo/renders/<版本>/timeline.json
   ```

   渲染结果自动登记并采用到 `web.film`。合成返回的 `video_path`、`timeline_path` 相对项目目录（如 `renders/r_…/video.mp4`），在 `demo/` 外面执行 `inspect`、`sheet` 时加上 `demo/`；`sheet` 的输出目录须为空。之后只改了某几秒，用 `--range 开始-结束` 只重渲那一段，拼回已采用的整片。

## 3. 加入视频生成（会产生费用）

如果一段动作的连续变化决定观众能否看懂，先看现有实拍能不能用。缺少这段画面、允许演绎且已有费用授权时，下面演示图生视频的做法。精确的操作位置、数字和标签仍以可核对的来源为准。

1. 配置图像、视频通道：`ntf config-init routes.json`，按[通道配置说明](company-protocols.md)填好后 `ntf routes --config routes.json` 检查。
2. 估算关键帧、视频时长和候选重试所需费用，核对授权范围。优先验证最难的一段，给选片和复查留时间。
3. 生成关键帧和片段（image、video Skill），选片时检查动作是否看得见、人物有没有在片段后段变样。
4. 把采用的片段抽成帧，用 `hybrid.html` 的写法把片段、叠字和整屏转场放进一个页面：

   ```bash
   ntf frames demo --select s05.video --output animation/film/media/s05
   ntf web-render demo --page animation/film/hybrid.html --scene film --subframes 4
   ```

   不花钱也能先演练一遍：compose Skill 的 `code-animation.md`“视频片段加代码动画”一节有用 FFmpeg 占位片段跑通模板的命令。

## 4. 看出片子哪里不对

问整片节奏时，连同声音看前后段落。已知某处可能闪了一帧，就查那个时段。能用客户端直接查看的素材，按授权和实际需要读取。下面的命令按问题选用。把下文的 `FILM`、`TIMELINE` 换成同一版的成片和时间表，联系表每次用新目录。

- `ntf inspect FILM --scan`：`freeze` 是完全不动，`low_motion` 是几乎不动的区间（字和标签在变、人和镜头没动也算），`pace` 给中位镜长、剪点和低运动占比（`low_motion_share`，含有意的停留）。对照 direct Skill 片型配方里的“节奏起点”。
- `ntf sheet FILM --cuts --fps 8 --timeline TIMELINE --output review/cuts` 在每个剪点和转场附近加密抽帧，找空白帧、混帧、接错的物件。
- 判断配乐是否盖住人声，复听最密集的一句和前后停顿。要找哪一层在抢词，可按 compose Skill 的 `sound-mix.md`「检查」分轨测量。只看电平时，发音和实际听感仍待核实。

### 从异常时段截取复查片段

整片太大，只需要看动作和节奏时，可以先导出一份代理。若要定位转瞬即逝的变化，直接检查原片。下面假设第 12 至 16 秒是可疑区间，按实片替换。

```bash
ntf proxy FILM --width 960 --output review/proxy.mp4
ntf inspect FILM --anomalies --start 12 --end 16 --all-streams
```

例如 `anomalies.items` 中一项的 `review_start_seconds` 为 13.2，`review_end_seconds` 为 14.4。用这两个数保留上下文，若问题在第二条音轨，按报告中的 `stream_index` 选择。下面假设它的文件流索引为 2。

```bash
ntf clip FILM --start 13.2 --end 14.4 --output review/cut.mp4
ntf clip FILM --start 13.2 --end 14.4 --audio-only --audio-stream 2 --output review/sound.wav
```

短片的 0.5 秒对应原片的 13.7 秒。以 `review/cut.mp4.json` 里的 `source_start_seconds` 为准。需要查这一刻的画面来源时，再对原片使用 `ntf trace PROJECT --render ID --at 13.7`。原片不在工程中时，按原片时间直接复看即可。

### 检查指示灯是否按时变色

不知道指示灯在哪段出现时，第一条命令用最多 48 个源帧找位置。已知只需核对第 2 到 4 秒，可直接使用第二条。没有时间表时省略 `--timeline TIMELINE`。

```bash
ntf sheet FILM --adaptive --budget 48 --timeline TIMELINE --output review/overview
ntf sheet FILM --changes --start 2 --end 4 --fps 8 --output review/detail
```

打开 `review/detail/sheet.json` 中 `detail_sheets` 列出的图片。每行左边标出位置，右侧两格或三格是同一区域在不同时刻的样子。只需坐标时用 `ntf inspect FILM --changes --start 2 --end 4 --fps 8`。

如果指示灯一直没变，自动选帧可能只选中别处。已知指示灯应在第 2.4 秒变绿，可以把下面的内容存为 `review/events.json`。坐标以左上角为原点，用画面宽高的比例表示，依次为横坐标、纵坐标、宽、高。

```json
{"events":[{"time":2.4,"subject":"指示灯","expected":"绿灯亮，旧红灯熄灭","crop":[0.6,0.2,0.25,0.2]}]}
```

运行 `ntf sheet FILM --events review/events.json --output review/light`。打开 `events_001.jpg` 看黄框、前一状态、指定时刻和后一状态。把 `crop` 省去就只看全景。若闪烁出现在取样间隔里，提高 `--budget` 也找不回来。可另用 `ntf sheet FILM --start 2 --end 4 --fps 30 --output review/frames` 加密取帧。单独使用 `--events` 时不加 `--fps`。要排除单帧异常，还需确认覆盖了目标区间的每一帧。取样范围和限制见[命令说明](../shared/commands.md)。

如果前面的片头还会改，指示灯仍在 `locate` 镜头开始后 0.6 秒变绿，可将上例的 `"time":2.4` 换成 `"time":{"scene":"locate","offset":0.6}`。给 `sheet` 加上 `--timeline TIMELINE`。假如该镜头起点从 1.8 秒提前到 1 秒，沿用同一份事件文件，新版检查点就从 2.4 秒移到 1.6 秒。若重剪了镜头内部，按实际动作更新偏移。

改的时候先判断问题在哪一层（direct Skill 的常见做法有诊断表），只改那一层。旁白、时间轴不动时，前后两版可以直接并排比较。

### 按反馈找回要改的文件

运行 `ntf trace demo`，把要改的成片对上 `video.path`，选出对应的合成 ID。随后用 `ntf trace demo --render ID` 看这一版的镜头表。如果反馈是“指示灯亮时，旧字还在”，可用 `ntf trace demo --render ID --at 2.4` 找实际出现的画面、叠字和镜头字幕文件。把示例秒数换成反馈时点。若文字画在页面里，继续查看 `source.page` 指向的源。改完另出一版，回到同一事件复看。

## 5. 把制作交给 Agent

把材料和观看用途放在同一条委托里。

> 用 notetofilm-workflow 把这份操作记录做成新人能跟着做的短片。只用本机素材，做好后给我看成片。

已有硬性要求时一起写，例如必须保留的原话、时长、画幅、人物授权或允许使用的付费通道与上限。其余的取材、讲法、工具选择、成片检查和返修交给 Agent。只想先看方案时写明“先给方案”。改片可直接说“开头缩短两秒，操作示范和原声保持原样”，有多版时指明要改的文件。
