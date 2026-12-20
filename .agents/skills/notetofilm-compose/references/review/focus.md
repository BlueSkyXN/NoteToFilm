# 看哪里变了，核对哪里应该变

- **找未知变化**。用 `ntf inspect FILM --changes --start 12 --end 16` 定位，或用 `ntf sheet FILM --changes --start 12 --end 16 --fps 8 --output DIR`。按实际问题打开 `detail_sheets` 中对应的局部图。先找全景中的黄框，再比较主体、字幕、背景或运镜。自动选帧间隔不均，按图下的时间判断。
- **核对已知意图**。按[命令说明](../commands.md)从分镜、脚本或备稿取容易漏看的动作。已知成片秒数时用 `ntf sheet FILM --events work/review-events.json --output DIR`。即使没有变化也按编号核对预期，例如绿灯是否亮起、旧红灯是否熄灭。给定 `crop` 时看全景和三个局部时点（目标时刻与前后各 0.25 秒，超出范围取边界）。`expected` 供审片者对照，工具只负责取图。
- **查短暂状态**。题签可选淡入结束、淡出开始之间的时点，核对文字是否完整、是否留足阅读时间。若两个镜头意外同刻起跳或文字尚未出现就切走，先查时间表和锚点。

数字在变时，把标签和数字当成一句话读一遍。例如读数从原始值走向目标值，半途仍标“原始值”就可能把插值误认成实测值。可以改成“调整中”，或让两端的真实读数固定，只动示意图形。回看变化开始前、中途和停稳后，确认旁白、单位和画面说的是同一件事。

## 按镜号复查同一动作

前面加了片头，要核对的动作在本镜内没有移动，可以让每版时间表分别定位。例如把下面的事件存入 `work/review-events.json`，从镜头 `confirm` 的成片起点算起 0.6 秒。转场重叠也算在镜内。

```json
{"events":[{"time":{"scene":"confirm","offset":0.6},"expected":"退回标记出现，仍能读到原件编号"}]}
```

用 `ntf sheet FILM --timeline TIMELINE --events work/review-events.json --output DIR`，每版配自己的成片、时间表和新输出目录。用返回的 `events[].time` 查该版 `trace --at`，用 `frame_times` 看实际取到的帧。邻帧可能在另一镜。若换过素材、裁过开头、调过速度或改过镜内动作，先按[剪入与变速](../timeline.md)重新确定镜内秒数。原片时间不能直接当作 `offset`。

只查硬切后的第一帧时，用新镜头的 `offset: 0`。按镜头分段复查时，从时间表复制完整的起止秒数给 `--start` 和 `--end`，剪点上的事件归入后一段。转场重叠时，同一帧可以同时标注两镜。

## 从提示回到原片

已知要核对一次接触动作时，可直接看相应区间。只知道“好像闪了一下”时，可用 `ntf inspect FILM --anomalies --start 12 --end 16` 在原片上按实际显示帧查找。查看 `anomalies.items` 的 `kind`、起止秒数和 `regions`。缩图可能看不清小字。剪到亮场、图形弹回或原声停顿都可能符合设计。

按 `review_start_seconds` 和 `review_end_seconds` 截取带上下文的短片。例如 `ntf clip FILM --start 12.5 --end 13.6 --output review/action.mp4`。短片里第 0.5 秒的问题，对应原片第 13 秒。偏移量取自 `review/action.mp4.json` 的 `source_start_seconds`。换算后再用原片和对应时间表追溯。

多音轨时，`--anomalies --all-streams` 可逐轨查短暂断音。复听指定轨用 `ntf clip FILM --start 12.5 --end 13.6 --audio-only --audio-stream 2 --output review/sound.wav`，把 2 换成提示里的 `stream_index`。截片会按画面时钟补足缺音区间，确认原片音轨的实际边界要查原片。

## 取样不足时怎样补查

- **没采到那一瞬**　`sheet --adaptive` 和 `inspect --changes` 默认每秒扫描 6 次。缩短到可疑时段，提高 `--fps`，例如 `ntf inspect FILM --changes --start 12 --end 13 --fps 30`。`sheet` 和变化扫描最高 30 fps。要排除单帧问题，核对目标区间的每一帧。对高帧率或可变帧率素材，可在本地按原始显示顺序逐帧解码。
- **对照图里没有**　看报告中的 `changes.omitted_pairs` 和 `sheet.json` 的实际选帧时刻。自动选帧的 `--budget` 限制选出的不同源帧数，提高预算不能找回扫描间隔内错过的画面。已知时点就直接取对应帧。
- **看不清目标**　按返回的实际时点与分辨率判断。用 `ntf compare FILM@秒数 --crop x,y,宽,高 --output DIR` 从原帧裁切。怀疑帧间压缩抹掉细节时，可在工具支持的情况下关闭压缩，或单独读该时刻的高清原帧。

## 怎样解释结果

`verification.passed` 只涉及实际执行的技术检查。`inspect --scan` 的结果要读 `scan` 下的相应项。检查命令失败、缺少预期字段或未检查时，保留具体缺口。网页动画的 `--text-scan` 成功时 `status` 为 `text_scanned`。确认 `samples` 大于零，再看顶层 `counts` 和 `spans`。两者分别为空对象和空数组时，说明本次采样未报提示。不能给缺失字段补空值后汇报为零。单次重叠可能来自转场，结合标注图、相邻画面和最终字幕判断。

抽帧只能证明采到的状态。记录版本、实际看过的区间和取样方法。需要追查时从 `sheet.json` 引用帧时间、事件编号、`selected_frames` 和有返回的 `changes.omitted_pairs`。生成了图但没打开、抽帧查看、连续播放、实际听音分开说明。
