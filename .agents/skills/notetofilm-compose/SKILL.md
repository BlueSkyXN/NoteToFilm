---
name: notetofilm-compose
description: "剪辑和合成已有媒体，安排字幕、画面与声音，审看成片、定位局部问题、核对改版或导出审阅页。"
---

# 剪辑、合成与交付

从用户要检查或交付的版本开始。首次使用或环境变化时核对[本机入口](references/runtime.md)，只查所需的[命令](references/commands.md)与[项目格式](references/project-format.md)。单独检查已有文件可以直接运行 `inspect`、`sheet` 或 `compare`。

## 用证据审片

用[交付检查](references/delivery.md)选检查方法。按目标尺寸和原速判断观众能否完成观看任务。例如教学停在操作反馈上有助于跟做，若要表现反应却切在反应前，才需要改剪点。分清可查的错误、本片目标落空和可选的改法。只改局部时关注该处、邻近剪点和受影响的后续时段。

- 概览可用 `sheet --adaptive`，必要时再查[局部变化与事件](references/review/focus.md)。已知应该发生什么时，可用 `sheet --events` 按最终时间核对出现、消失和保留的状态。静止、黑屏、静默或文字重叠可能有设计用途，结合上下文判断。
- `inspect --scan` 读取 `scan` 下的各项，`web-render --text-scan` 读取 `counts` 和 `spans`。缺字段或命令失败时标为未取得对应结果。只记录实际发现的问题，说明检查过的版本、范围以及未看或未听的部分。

## 需要制作或返修时

先用 `ntf trace PROJECT` 找到对应合成版，再用 `--render ID --at 秒数` 或 `--render ID --scene 镜头ID` 查当时的输入。最终版另剪过时先按其时间表找对应动作。依据[时间与音轨](references/timeline.md)和实际媒体选择有效窗口。沿用已有分镜或自写工程的正文、画面源和时间表。显式合成使用[合成清单](references/manifest.md)，只有现成图音和顺序时不用补写虚构旁白或分镜。

- 图层、遮罩或路径可用[参数化动效](references/motion.md)，连续对象运动或复杂排版可用[代码动画](references/code-animation.md)。选定网页动画时核对逐词时间、事件先后和有效展示窗口。分屏、局部修复等处理见[本机工具箱](references/toolbox.md)。
- 按作品选择原声、旁白、配乐、音效或静默。混音、旁白让位与原创配乐见[声音后期](references/sound-mix.md)。使用字幕或配字时核对字体、实际文字和可读时间。
- 用 `ntf import` 登记外部媒体，保留自写页面、混音和剪辑的可编辑源及引用区间。按计划执行合成动作，或用 `ntf compose PROJECT --manifest FILE` 编码。`--plan-only` 只做预排。素材不足时定位缺口，可重组、补画面或有意停留，不能直接截掉旁白。

## 交付

保留原输出，核对最终文件和对应时间表。用户要求 MP4 时交真实可播放的文件。做过额外后处理时指明最终采用版和修改入口。需要[审阅页](references/review/finish.md)时明确指定该版 `--video` 和 `--timeline`，用 `ntf serve` 检查播放和拖动。按约定返回文件、字幕或审阅入口及待确认事项。
