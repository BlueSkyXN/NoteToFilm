---
name: notetofilm-workflow
description: "从材料制作完整视频，或跨阶段修改、继续已有视频项目。按用户目标组织取材、导演、媒体制作和交付，处理依赖、恢复与局部返修。"
---

# NoteToFilm CLI 视频制作工作流

先确定这次交什么、改哪一版、哪些内容要保留。已有素材和方案直接沿用。只做单项就进入相应阶段。按[阶段路由](references/routing.md)查需要的 Skill，同一 Agent 可以连续处理。

只要创意、视频脚本、审稿意见或分镜，按 direct 的方法交付即可，无需启动制片流程。几版交叉采用时，按用户指定的片段和手改内容核对[各部分采用的版本](references/revision.md)。

## 用户决定什么

- 遵守本次指定的事实、原稿、人物形象、风格、规格、预算和交付范围。只有影响主角、必讲内容或对外用途等实质取舍还不清楚时才追问。已委托自行设计的部分直接判断。
- 用户要求做几版就交几版。只要成片时通常先交一支完整首版。若只要某段试样，按指定范围试做。需要对齐方向时，可简述观众、内容、画面和预计投入。
- 只在已授权的次数、费用和通道内提交。超出范围或需要新增安装时先确认。通道不可用时保留已有成果，说明缺口，继续不依赖该通道的部分。

## 从当前进度接手

只审看或比较已有媒体时，现有画面、声音或测量结果足够就直接判断，缺什么再补查什么。涉及上传时先核对素材授权，只限本机时用本地工具。

需要运行 CLI 时，首次使用或切换环境后核对[本机入口](references/runtime.md)。同一环境、版本已确认的公共说明可复用，操作时只查[命令](references/commands.md)和[项目格式](references/project-format.md)里的相关部分。按客户端或安装器提供的位置找技能。

接手工程需要先核对文件和引用时，用 `ntf check PROJECT` 只读检查。先看 `issues` 中的缺失文件、摘要变化和失效引用。`pending` 列出还在等素材的采用位。

接着跑任务用 `ntf status PROJECT` 看当前依赖。按成片返修用 `ntf trace PROJECT` 查历史版本，再按[版本与修改入口](references/revision.md)找到当时的时间表、素材与可编辑源。需要新项目时用 `ntf init PROJECT --title TITLE`。

- **分镜驱动**。用 `ntf storyboard` 保存正式分镜，再 `ntf plan PROJECT`，按 `ntf ready PROJECT` 和 `ntf run` 执行动作。由旁白定片长时可先 `ntf run PROJECT --kind audio`，再 `ntf timing PROJECT --apply` 并重新计划。
- **独立素材或自写工程**。可先用 `ntf generate` 取得候选，或复用现有媒体和脚本。按实际配音与选片窗口更新清单，用 `ntf compose PROJECT --manifest FILE` 合成。沿用项目已有的正文和时间线来源，避免重复维护。需要自定义动作依赖时可用 `ntf plan PROJECT --file FILE`。

材料缺口交给 prepare。创作交给 direct，从本次用途推出不能丢的结果，再决定沿用、改编或重新构思。按需使用 image、video、audio、compose。声音取自原片、配音还是混音，文字由哪一层负责，落实到实际请求和合成清单。创作方法可以组合、替换或自行设计。

## 执行、修改与交付

同一项目内写状态的命令串行执行。可分批提交让远端任务并行，再轮询原任务。已有任务 ID 时续查，提交结果不明时先核实，避免重复付费。具体见[依赖、恢复与修改](references/dependencies.md)。

只改一镜时，先用 `ntf impact PROJECT` 看现有动作的输入、采用位和依赖。改了标准分镜可加 `--storyboard` 推演新计划。先处理需要重做或待确认的上游，再核对成片差异。移交工程前可用 `ntf check PROJECT --portable` 查缺失的原件和编辑入口。

返修时按用户反馈定位原版本和受影响的部分，保留未改内容。更新对应的主记录、素材引用和时间表，复查改动及相邻衔接。按 compose 的交付方法核对实际文件。需要审阅页时，用 `ntf preview PROJECT --video FINAL_FILE --timeline TIMELINE --output DIR` 指向最终版本。

工程占用较大时，用 `ntf storage PROJECT` 分清素材、尝试、交付和缓存。需要整理某版时先用 `ntf clean PROJECT --render ID` 预览，核对后期脚本和跨项目引用。要看 FLAC 和 WAV 各占多少，查 `shared_cache.audio_formats`。共享缓存用 `ntf cache PROJECT` 查看涉及哪些版本，用 `--max-bytes N` 另行预览容量回收。用户确认删除范围后才加 `--apply`，再检查剩余文件和交付入口。

返回实际交付位置、候选版区别、检查范围和未完成项。只有任务 ID 时报告已提交。用过付费通道时用 `ntf status PROJECT --usage` 核对提交状态、生成量和直接引用量。跨项目导入或动画间接使用另查采用关系。估算注明依据和账单核对情况。
