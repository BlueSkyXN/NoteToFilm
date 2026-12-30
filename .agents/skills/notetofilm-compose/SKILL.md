---
name: notetofilm-compose
description: "剪辑和合成已有媒体，安排字幕、画面与声音，审看成片、定位局部问题、核对改版或导出审阅页。"
---

# 剪辑、合成与交付

从用户要检查或交付的版本开始。单独审看已有媒体无需建项目。需要调用 CLI 时再核对[本机入口](references/runtime.md)，按需查[命令](references/commands.md)与[项目格式](references/project-format.md)。

## 用证据审片

**如果这里真有问题，用现在的方法能发现吗？** 比构图可把画面并排看，判断动作要看到过程，评价配乐是否抢词要听到相应片段。按[检查目的](references/delivery.md)和工具实际提供的信息，选择直接读音视频、查看原图或联系表、在本机测量。涉及上传先核对授权，限本机处理的素材只用本地工具。

能用同一版的已有证据回答，就不重复取图或重读全片。看不清小字、可能漏掉闪帧或某个动作时，针对相关时段和区域[补查细节](references/review/focus.md)。区分抽看、连续播放、实际听音和技术检查，说明影响结论的缺口。

只需一段时用 `ntf clip`，整片过大时可用 `ntf proxy` 制作小样。排查闪帧或短暂断音时，可从 `ntf inspect FILE --anomalies` 的建议区间开始复看。按[原片时间](references/review/focus.md)记录返修位置。

先看实际输出，再对照材料和原稿。按目标尺寸和原速检查关键动作与阅读窗口。例如教学片停在操作反馈上有助于跟做，切在反馈出现之前才影响理解。只要审片意见就报告发现。受托制片时，在授权范围内修正错字、遮挡或剪点，保留旧版，用新输出复查同一处。单纯的审美偏好无需反复重做。

## 需要制作或返修时

想先看一种做法能否讲清楚，可从[可修改的镜头](references/shot-examples.md)选一段试改。图表看数值和柱长，操作看何时给反馈，装配看换到剖面后能否认出接触点，人物看谁响应了决定，跨镜看同一物件能否认回。

要从成片追溯修改入口时，用 `ntf trace PROJECT` 找到对应合成版，再用 `--render ID --at 秒数` 或 `--render ID --scene 镜头ID` 查当时的输入。最终版另剪过时先按其时间表找对应动作。依据[时间与音轨](references/timeline.md)和实际媒体选择有效窗口。沿用已有分镜或自写工程的正文、画面源和时间表。显式合成使用[合成清单](references/manifest.md)，只有现成图音和顺序时不用补写虚构旁白或分镜。

- 图层、遮罩或路径可用[参数化动效](references/motion.md)，连续对象运动或复杂排版可用[代码动画](references/code-animation.md)。选定网页动画时核对逐词时间、事件先后和有效展示窗口。分屏、局部修复等处理见[本机工具箱](references/toolbox.md)。
- 按作品选择原声、旁白、配乐、音效或静默。混音、旁白让位与原创配乐见[声音后期](references/sound-mix.md)。使用字幕或配字时核对字体、实际文字和可读时间。
- 用 `ntf import` 登记外部媒体，保留自写页面、混音和剪辑的可编辑源及引用区间。按计划执行合成动作，或用 `ntf compose PROJECT --manifest FILE` 编码。只想检查清单和时间安排时用 `ntf check PROJECT --manifest FILE`，需要保存预排记录时用 `ntf compose PROJECT --manifest FILE --plan-only`。素材不足时定位缺口，可重组、补画面或有意停留，不能直接截掉旁白。

局部返修可用 `ntf diff PROJECT --from OLD --manifest FILE` 预看改动，合成时加 `--reuse-from OLD` 沿用可核验的片段。看 `reuse.picture` 和 `reuse.audio` 区分单独沿用的画面或声音。只调原声音量时，复查混音轨和独立原声轨。出片后用 `ntf diff PROJECT --from OLD --to NEW --expect-scene s03` 核对目标镜头以外的变化。把 ID 换成实际值。

改完直接看新版的相应片段，按影响复查相邻转场、后续镜头或混音。可用 `sheet --events` [按镜号取前后帧](references/review/focus.md)。想看动作怎样变了，用 `compare --window` [对齐两版连续回放](references/review/rhythm.md)。

排查编码、混音或烧字时，可在 `compose` 或 `run` 中加 `--keep-intermediates`。正常合成在成功登记后移除当次临时文件，保留返修片段和交付分轨。旧 WAV 缓存可以直接和新 FLAC 混用。需要给剪辑师分轨时，用 `--stems` 导出 WAV。用 `ntf storage PROJECT --files` 查看占用，整理旧版先用 `ntf clean PROJECT --render ID` 预览。

## 交付

保留原输出，核对最终文件和对应时间表。用户要求 MP4 时交真实可播放的文件。做过额外后处理时指明最终采用版和修改入口。导出[审阅页](references/review/finish.md)时，已登记版本用 `--render ID`，另行后处理的成片用 `--video` 和 `--timeline`。用 `ntf serve` 检查播放和拖动。按约定返回文件、字幕或审阅入口及待确认事项。
