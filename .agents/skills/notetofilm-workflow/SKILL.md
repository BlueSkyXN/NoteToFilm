---
name: notetofilm-workflow
description: "把文档、数据、故事或现有素材做成完整视频。按用途选择做法，制作首版、审片、修正并交付，也可接续已有项目或按反馈局部返修。"
---

# NoteToFilm CLI 视频制作工作流

用户要成片时，由你选做法、试剪、修正，交出可播放的版本。若约定先看方案、先确认或只试一段，按约定停在那一步。已有工程或单项任务从[对应阶段](references/routing.md)接手，同一 Agent 可以连续处理。

只要创意、视频脚本、审稿意见或分镜，按 direct 的方法交付即可，无需启动制片流程。几版交叉采用时，按用户指定的片段和手改内容核对[各部分采用的版本](references/revision.md)。

## 从一句委托做到首版

- **从用途定讲法。** 用 prepare 核对来源和使用范围，用 direct 判断观众看完要能做什么或感受到什么。保留指定原稿、人物、风格和规格。未指定的片长、画幅和表现手法由你结合材料决定。
- **按需要选素材。** 有合用的画面就直接剪。讲差异可以同尺度并排，讲动作要让人看清过程。按需用 image、video、audio 和 compose。最难的一段拿不准时，先自己试剪再继续。除非用户要求多版或先选方案，自行择优完成一版。
- **有缺口时先找可行做法。** 非必要的说法缺少依据就收窄或省去。工具受限时，按[现有条件](references/routing.md)换做法。只在授权的通道、次数和预算内提交，安装和上传也需相应授权。关键事实、用途或授权仍不清且影响交付时，说明影响，集中询问，继续能独立完成的部分。
- **看成片再交付。** 按 compose 的方法复查最容易误解的地方。发现影响本次目标的问题，在委托范围内修正后复看。只要审片意见时给出发现，保留原件。

## 从当前进度接手

只审看或比较已有媒体时，现有画面、声音或测量结果足够就直接判断，缺什么再补查什么。涉及上传时先核对素材授权，只限本机时用本地工具。

需要运行 CLI 时，首次使用或切换环境后核对[本机入口](references/runtime.md)。同一环境、版本已确认的公共说明可复用，操作时只查[命令](references/commands.md)和[项目格式](references/project-format.md)里的相关部分。按客户端或安装器提供的位置找技能。

接手工程需要先核对文件和引用时，用 `ntf check PROJECT` 只读检查。先看 `issues` 中的缺失文件、摘要变化和失效引用。`pending` 列出还在等素材的采用位。

接着跑任务用 `ntf status PROJECT` 看当前依赖。按成片返修用 `ntf trace PROJECT` 查历史版本，再按[版本与修改入口](references/revision.md)找到当时的时间表、素材与可编辑源。需要新项目时用 `ntf init PROJECT --title TITLE`。

- **分镜驱动**。用 `ntf storyboard` 保存正式分镜，再 `ntf plan PROJECT`，按 `ntf ready PROJECT` 和 `ntf run` 执行动作。由旁白定片长时可先 `ntf run PROJECT --kind audio`，再 `ntf timing PROJECT --apply` 并重新计划。
- **独立素材或自写工程**。沿用已有媒体和脚本，缺少的候选可在授权内用 `ntf generate` 取得。按实际配音与选片窗口更新清单，用 `ntf compose PROJECT --manifest FILE` 合成。沿用项目已有的正文和时间线来源，避免重复维护。需要自定义动作依赖时可用 `ntf plan PROJECT --file FILE`。

## 执行、修改与交付

同一项目内写状态的命令串行执行。可分批提交让远端任务并行，再轮询原任务。已有任务 ID 时续查，提交结果不明时先核实，避免重复付费。具体见[依赖、恢复与修改](references/dependencies.md)。

只改一镜时，按工程实际来源定位。正式计划用 `ntf impact PROJECT` 看动作和采用位，改了标准分镜可加 `--storyboard` 推演新计划。显式清单用 `ntf diff PROJECT --from OLD --manifest FILE` 预看改动，已有可用片段时合成可加 `--reuse-from OLD`。

返修时保留原版，找到实际控制这处内容的原稿、素材或时间表再改。用新版复查原问题、相邻衔接和用户要求保留的内容。移交工程前可用 `ntf check PROJECT --portable` 查缺失的原件和编辑入口。需要审阅页时，用 `ntf preview PROJECT --video FINAL_FILE --timeline TIMELINE --output DIR` 指向最终版本。

工程占用较大时，用 `ntf storage PROJECT` 分清素材、尝试、交付和缓存。需要整理某版时先用 `ntf clean PROJECT --render ID` 预览，核对后期脚本和跨项目引用。要看 FLAC 和 WAV 各占多少，查 `shared_cache.audio_formats`。共享缓存用 `ntf cache PROJECT` 查看涉及哪些版本，用 `--max-bytes N` 另行预览容量回收。用户确认删除范围后才加 `--apply`，再检查剩余文件和交付入口。

交片时先给可播放的文件和可修改的工程入口，多版说明区别。交代影响使用的假设、实际检查范围和未完成项。只有任务 ID 时报告已提交。用过付费通道时用 `ntf status PROJECT --usage` 核对提交状态、生成量和直接引用量。跨项目导入或动画间接使用另查采用关系。估算注明依据和账单核对情况。
