---
name: notetofilm-video
description: "按动作要求或参考图制作视频片段，支持选片、局部补拍、查询和恢复已有生成任务。"
---

# 视频片段制作

已有任务先按[恢复方法](references/resume.md)查原动作。只做选片时直接看[选片与动作验收](references/footage-review.md)。首次使用核对[本机入口](references/runtime.md)，按需查[命令](references/commands.md)和[项目格式](references/project-format.md)。

## 选择制作方法

按用户意图保留必需事实、人物外观、关键动作与结果。机位、动作分解和剪点可自行设计。需要控制复杂动作时可参考[动作镜头与运镜写法](references/action-prompts.md)，例如写清接触前后状态和镜头终点。要准确呈现的文字或编号应有可核对的依据，容易生成伪字的区域可留给后期。

口播决定动作节奏时，先取得实际声音时长。独立场景也可以先生成，选出有效动作后再安排旁白和剪辑窗口。请求片长、实际取得的片长、最终采用的区间分别记录。

## 提交与恢复

- 独立片段可直接使用项目中的 `ntf generate PROJECT --request FILE --config FILE`，无需先写完整分镜。计划内的动作使用 `ntf run`。
- 用 `ntf routes --config FILE` 核对当前通道，按[输入模式](references/modes.md)传实际素材。用 UniAPI / New API 时再查[通道说明](references/providers/uniapi-seedance.md)。区分协议声明、网关接受、适配器实现和本次实测。先登记用到的外部文件，首尾帧按位置分别传入，多张外观参考不能替代首尾帧。
- 只在已有授权内提交。保留原动作和任务 ID，结果不明时先核实，不用重发模拟查询。同一项目内写状态的命令串行执行。不擅自换通道、删参考图或改关键动作绕过限制。

有任务 ID 时报告已提交，取得实际文件后再核对时长、画幅、音轨和可用范围。返回片段、素材 ID、生成模式、采用区间和缺口。只需要片段时到此结束。
