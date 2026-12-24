---
name: notetofilm-image
description: "制作、替换、复用或比较视频图片和关键帧，处理多参考图、候选选择与实际素材登记。"
---

# 图像制作

先分清这次要比较已有图片、准备参考图，还是生成新图。按用户指定的用途和范围处理。需要调用 CLI 时再核对[本机入口](references/runtime.md)，只查本次需要的[命令](references/commands.md)与[项目字段](references/project-format.md)。

## 看图与比较

保留原件。现有图片看得清就直接比较。只看整体构图时，大图可缩成 JPEG，多张候选可用 `ntf compare a.png b.png c.png --output DIR` 排成 `compare.jpg`。核对小字、手部或精细结构时直接看原图，按需用 `--crop` 局部放大。只做比较无需建项目、调用生成通道或先转存整套缩略图。细节见[画面与参考](references/image-design.md)。

## 生成与采用

同一张图用作表彰片人物参照，先看身份特征能否跨镜认出。用作操作图，先看触点、朝向和遮挡。扩充候选前说明还缺哪种可供选择的构图或信息，重复相同视点很难发现其他解法。

- 明确成片画面、外观、构图、风格或指定首帧各由哪张图承担。构思动作、延续人物或比较风格时可参考[生图提示词与关键帧](references/prompts.md)。准确文字可另做排版，保留可核对的来源。
- 使用 NTF 生成时沿用或初始化项目。用 `ntf routes --config FILE` 核对已授权的通道与模式。采用 CPA 时查[图像通道](references/providers/cpa-images.md)。在授权范围内提交，失败或结果不明时先查原动作，不擅自更换服务或重复提交。
- 用 `ntf import` 登记外部素材。多参考图按实际顺序和用途传入，审阅宫格不能替代多张独立参考。用户明确选用客户端图像工具时，取得实际文件再导入。
- 已有计划按 `ntf ready`、`ntf run` 执行。单项生成用 `ntf generate PROJECT --request FILE --config FILE`，请求按项目格式填写。下载中断时用 `ntf run PROJECT --action ID --poll-only` 续取，即使已重新规划也可查原动作。取得文件后核对尺寸、画面和参考一致性，按需用 `ntf select PROJECT SLOT ASSET_ID` 采用，保留其他候选。

交付实际图片、尺寸、用途和已有素材 ID。变更正式文案或数字时同步正文来源，单改画风时保留原意。
