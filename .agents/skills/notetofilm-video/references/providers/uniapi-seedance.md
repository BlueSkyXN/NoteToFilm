# UniAPI / New API 的 Seedance 通道

使用 New API 统一视频接口时配置 `newapi-video` 适配器。`ark-video` 是原生 content-generation 协议；仅更换地址不能将它变成统一视频协议。

模型、连接地址和认证引用由实际路由配置决定。

默认相对路径为 POST `videos`、GET `videos/{id}` 和 GET `videos/{id}/content`；与配置的基址组合，路径可由连接或路由覆盖。提交顶层为 model、prompt、seconds；分辨率、比例、声音开关、参考素材放在 metadata，图片在 metadata.content 中使用 image_url 和明确角色。进行中状态为 queued / in_progress，完成为 completed。

能力分四层核对：供应商参数范围、网关接受的请求、本地适配器已实现的字段、当前路由的实测结果。模型清单和配置声明不能替代后两层；更换网关版本、模型或账号后保留原证据范围。

时长、分辨率与参考图数量按实际服务和路由配置核对。当前统一适配器已实现：文生、首帧、首尾帧、多张参考图（`reference_image`），基础参数（时长、分辨率、比例、声音开关、水印），以及 `return_last_frame` 和 `seed`。参考视频、参考音频、2.5 的编辑与延长（`omni_reference_task_type`）、样片（`draft`）和 `content` 中的多段文本尚未接入；不能仅修改能力文件便宣称已实现。

2.0 与 2.5 的差异按路由声明处理：2.5 时长 4–30 秒或 -1、最多 30 张参考图、无 4k；2.5 的首帧与首尾帧任务要求 `aspect_ratio: "adaptive"`。首帧、首尾帧和全模态参考互斥，同一请求只用一种。路由样例的 2.0 使用 `doubao-seedance-2-0-fast-260128`（路由 `company-seedance-2-0-fast`，实测可用，含返回尾帧）；不带 fast 的 `doubao-seedance-2-0-260128` 对当前测试 key 返回 403。模型能否调用取决于所用 key，以 `ntf routes` 与实际结果为准。

`return_last_frame: true` 时，任务完成后适配器读取原厂任务记录中的尾帧地址，把尾帧登记为同一动作的图片素材（`role: last_frame`），视频仍为主输出；尾帧读取失败时视频照常登记，并记录原因。

先用 routes 阅读实际配置；protocol 或公司路径未确定时保留计划并说明缺项，不猜默认请求。已明确要求的通道未接通，不自动换成另一条。

单项文生视频请求采用扁平 JSON：

```json
{"kind":"video","route":"<视频路由ID>","mode":"text_to_video","prompt":"<镜头内容与动作要求>","parameters":{"duration_seconds":4,"resolution":"720p","aspect_ratio":"16:9","generate_audio":false},"selection_slot":"s02.video"}
```

其他输入形式见 [模式与输入](../modes.md)。请求示例说明结构，当前路由可用性按配置、实现和实测范围核对。

2026-11 在 Seedance 2.5 720p 上观察到：提示词明确禁止文字后，机房面板仍常出现端口编号和条码贴纸，选片时逐段查字；`generate_audio: true` 返回的“机房环境声”大部分时间是数字静音，只有零星声响，不能当连续底声，需要底声时另做（compose 工具箱“房间底噪”）；微距镜头难以拍清毫米级的配合关系，如“一个部件缩进、另一个部件顶住”只拍成一块模糊边缘，这类机理改用图解。在提示词里按秒写分段（如“0–4 秒……；4–10 秒……”），21 秒五段的实测基本按时切换，可以借此让镜头变化对上旁白的时点；取回后仍用联系表核对实际切换时刻。

Seedance 2.0 fast 曾拒收接近真人照片的人像首帧，返回 `InputImageSensitiveContentDetected.PrivacyInformation`。孔版印刷、移轴微缩两种插画各有首帧通过检查的案例。按每次请求的实际结果判断。输出审核拒绝（`OutputVideoSensitiveContentDetected`）发生在生成阶段，和首帧被拒分开记录。遇到拒绝时，按[恢复方法](../resume.md)处理。

每条新素材都须探测实际时长、尺寸和音轨。具体请求的失败不能外推整个模式不可用；当前路由的可用性以其配置和实际结果为准。

声音开关与文字要求分开处理。原生声音是否可用需单独核对；模型生成的画面字符、后期旁白字幕和后期关键词是不同来源。有可读性要求的文字优先保留准确排版版本。

对参考输入或输出的拒绝保留任务与错误记录。已指定图生模式时，调整到文生需要明确制作选择，不能把文生成功记作图生成功。
