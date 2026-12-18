# 看哪里变了，核对哪里应该变

- **找未知变化**。用 `ntf inspect FILM --changes --start 12 --end 16` 定位，或用 `ntf sheet FILM --changes --start 12 --end 16 --fps 8 --output DIR`。按实际问题打开 `detail_sheets` 中对应的局部图。先找全景中的黄框，再比较主体、字幕、背景或运镜。自动选帧间隔不均，按图下的时间判断。
- **核对已知意图**。按[命令说明](../commands.md)中 `sheet --events` 的示例，从分镜、脚本或备稿取容易漏看的动作，换算到最终 MP4 的时间。`ntf sheet FILM --events work/review-events.json --output DIR` 也可加 `--adaptive`。即使没有变化也按编号核对预期，例如绿灯是否亮起、旧红灯是否熄灭。给定 `crop` 时看全景和前、当时、后三帧。`expected` 供审片者对照，工具只负责取图。
- **查短暂状态**。题签可选淡入结束、淡出开始之间的时点，核对文字是否完整、是否留足阅读时间。若两个镜头意外同刻起跳或文字尚未出现就切走，先查时间表和锚点。密集复查可以缩短区间并提高帧率，`sheet` 最高 30 fps。也可用 `ntf compare FILM@秒数 --crop x,y,宽,高 --output DIR` 在原帧上查小字。使用宿主视频工具时核实实际时间和分辨率，必要时在宿主支持的情况下关闭帧间压缩。

## 怎样解释结果

`verification.passed` 只涉及实际执行的技术检查。检查命令失败、缺少预期字段或未检查时，保留具体缺口。网页动画的 `--text-scan` 成功时 `status` 为 `text_scanned`。确认 `samples` 大于零，再看顶层 `counts` 和 `spans`。两者分别为空对象和空数组时，说明本次采样未报提示。不能给缺失字段补空值后汇报为零。单次重叠可能来自转场，结合标注图、相邻画面和最终字幕判断。

抽帧只能证明采到的状态。记录版本、实际看过的区间和取样方法。需要追查时从 `sheet.json` 引用帧时间、事件编号、`selected_frames` 和有返回的 `changes.omitted_pairs`。生成了图但没打开、抽帧查看、连续播放、实际听音分开说明。
