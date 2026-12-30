# 校准响度与导出审阅页

只需要分享本地审阅入口时，直接看下面的“可拖动的审阅入口”。

## 双遍响度校准

使用 `ntf normalize`。它复用现有 FFmpeg/ffprobe，复制视频码流，只重编码第一条音轨为 AAC，生成新的 MP4。输入应是已合成的单视频、单音轨成片。其他轨道不会自动保留。

下面示例里的响度目标换成实际交付要求。

```bash
ntf normalize FILM.mp4 --output FILM-final.mp4 \
  --lufs -17 --true-peak -2 --lra 11 --report loudness.json
```

命令先测量，再带测量参数执行 `loudnorm`，最后复测编码后的文件。报告区分目标值和实测值，AAC 编码后仍可能存在小偏差；按实际交付容差判断。静音或缺少音轨时明确报错。源文件和已有输出不覆盖。已满足响度要求时无需重复处理。

## 可拖动的审阅入口

定制动画和独立混音合成后，用 `ntf trace PROJECT` 对照实际文件找到采用的版本。该版的 `renders/<id>/inputs.json` 保存了当次分镜、采用关系和已解析的清单，`timeline.json` 给出镜头的实际时间。交付可续改项目时，让接手人能由镜号找到对应的页面、绘制函数或素材文件。共享一段连续动画的镜头同时写明各自的起止位置。

审阅已登记的版本，用 `ntf preview PROJECT --render ID --output REVIEW_DIR`。脚本传入的 ID 为空或全是空白时，先用 `ntf trace PROJECT` 核对版本再重试。不要同时传入 `--video`。

卡片顺序和时点按选定版时间表核对。若旧版没有输入快照摘要或快照无法核对，卡片只显示镜头 ID，旁白留空。若快照中的分镜有重复镜号，只有重复的镜头这样显示，其余镜头仍按 ID 匹配文案。需要核对原文时，请对照该版原稿和成片，避免用当前分镜补写旧版文案。

最终成片如果经过响度或其他后处理，明确指定该文件，避免自动选到较早的版本。

```bash
ntf preview PROJECT --video FILM-final.mp4 --timeline TIMELINE.json --output REVIEW_DIR
ntf serve --directory REVIEW_DIR --port 0
```

`TIMELINE.json` 使用本次合成返回的时间表。响度处理保留画面时间，若另行改变剪辑则使用对应的新时间表。命令检查总时长、镜头 ID 和窗口。卡片按时间表排列，标题和旁白取自当前分镜，分享前与最终稿核对。

使用 `ntf serve` 返回的本地地址。服务支持 GET/HEAD 和单段 HTTP byte range，只监听 `127.0.0.1`，不列目录，不跟随越过根目录的符号链接。停止时向进程发送 Ctrl-C。`preview` 返回的 `serve_argv` 也可直接执行。

只服务 `preview` 导出的独立目录，原始项目的 state、work、连接配置和任务快照不进入审阅交付。打开页面后检查视频能播放、能拖到中段和结尾；审阅页序号、镜头总数和章节按本次交付的时间表核对。分镜驱动时再检查正式分镜的顺序。

按用户约定返回 MP4、审阅入口或字幕，注明仍需确认的事项。`normalize` 产生的新文件通过 `preview --video --timeline` 明确采用，保留原成片记录。
