# 可以改的镜头

先看想解决的那一段。动图是无声缩略预览，用于选做法。检查时间、声音和细字要回到实际输出。下表的时间从各段开头算起，题材和数据均为虚构。

| 画面问题 | 看动图 | 从哪里改 |
|---|---|---|
| 数字和图形怎样一起到达终值 | [首检通过率，7 秒](../assets/shot-previews/chart.gif) | [数据](../assets/code-animation/index.html)、[量程和排版](../assets/code-animation/comparison.js)、[出场时点](../assets/code-animation/timing.js) |
| 观众怎样认出屏幕里选中的那台设备 | [机柜定位，8 秒](../assets/shot-previews/locator.gif) | [分屏入口](../assets/code-animation/locator.html)、[选中、点击和亮灯](../assets/code-animation/locator.js) |
| 怎样看清被挡住的原因 | [卡住的抽屉，8 秒](../assets/shot-previews/drawer.gif) | [俯视剖面](../assets/code-animation/drawer.html) |
| 换个角度，怎样看出模块有没有锁住 | [锁舌与卡槽，6 秒](../assets/shot-previews/latch.gif) | [三维和剖面共用的零件](../assets/code-animation/latch.html)、[行程和时点](../assets/code-animation/latch.json) |
| 一个决定改变了谁的行动 | [增开窗口，9 秒](../assets/shot-previews/windows.gif) | [手势、卷帘和队伍](../assets/code-animation/windows.html) |
| 换了环境，怎样还能认出同一件东西 | [一封信的旅程，8.5 秒](../assets/shot-previews/letter.gif) | [分拣、路线图和投递](../assets/code-animation/letter.html) |

## 试改一处

已有项目可以直接用。把本 Skill 的 `assets/code-animation/` 复制到项目内的一个新目录，例如 `animation/study/`。用本机已装的中文字体和[网页渲染环境](code-animation.md)即可，无需下载素材。选一个入口，预览关键时点，再去掉预览参数渲成素材。各版用不同的镜号或采用位。

```bash
ntf web-render PROJECT --page animation/study/locator.html --scene locate --preview-time 2.8 --preview-time 3.4 --preview-time 6.3 --text-check
ntf web-render PROJECT --page animation/study/locator.html --scene locate
```

返回的 `path` 相对项目根目录。查看 `web.locate` 对应的 MP4，或在[合成清单](manifest.md)中将它与原声、旁白和其他镜头剪在一起。横版示例按 1280×720 设计，图表会按宽高重排。固定构图的几段在别的画幅居中等比显示，做竖版时可把左右两路改成上下排列。

## 对照时看哪一拍

**图表。** 3.2 秒先看还在增长的第二根柱，再看 3.4 秒的终值和之后的差距。把 `DATA` 换成两次抽检的通过率，标题、分母、单位和统计期一起核对。用两项工时比较时换成“分钟”，差值不再用百分点。缺测和真实的零分别试一次，做法见[计数器](code-recipes.md#9-计数器)。

**定位。** 1.2 秒选中，2.8 秒点击，3.4 秒第一次亮灯，4.6 秒才开始推近铭牌。在[动作时点](../assets/code-animation/locator.json)里先把 `target` 改成 K16，检查位置、选中行和铭牌是否一起换了。再只移动 `click`，检查指针、按钮、指令和亮灯。两次操作分开试，便于判断改错了什么。换成打印任务时，保留任务号和出纸结果，按实际画面确定哪个操作触发了打印。

**抽屉。** 先看 1.1 秒推到哪里停，再看 2.6 秒的笔尖和背板。把 `showInside` 改成 `false`，推拉时点完全相同，还能猜出障碍物是什么吗？恢复剖面，改变 `length`，接触位置跟着变。讲插头受阻时也可保持外壳朝向，沿原位揭开遮挡。精确的接触位置需要原图或结构资料。

**窗口。** 分别停在 2.2、3.8、7.5 秒。能认出谁示意、谁响应、哪两个人改变了去向吗？把 `open` 延后半秒，复查卷帘打开后旅客才走、两人都到达再切走。讲工单改派时也能用同一关系。需要看到新的承办人怎样接手，只有指派人的截图就还缺后半段。

**信封。** 对照 2.6、5.9 秒两个切点的前后帧。保留邮戳、颜色、位置和大小，背景接管叙事。改 `route` 中间的折点只改变路线，改终点则要对齐门上的投信口。信落地后再看猫睁眼，过早切走会丢掉反应。把信换成批次标签，从实物切到流向图时也可用同一标记接住视线。

## 从外观看到落锁

沿用上面的 `animation/study/`。先看护板移开后，橙色锁舌和卡槽怎样对齐。默认用浏览器内置的 WebGL。只想看接触关系，或浏览器没有 WebGL 时，在 `latch.json` 里设 `"sectionOnly": true`，用 Canvas 看同一动作的固定剖面。

```bash
ntf web-render PROJECT --page animation/study/latch.html --scene latch --width 1280 --height 720 --fps 30
ntf score PROJECT --file animation/study/latch-sfx.py --select latch.fx
ntf compose PROJECT --manifest PROJECT/animation/study/latch-mix.json
```

另存一份页面目录，只把 `depth` 从 180 改成 120，三条命令的 `study` 一起换成新目录名。保留两版的 `video_path`。对齐推入起点 0.5 秒，看 3.4 秒停下时槽口在哪里。推到底的一版在 3.6 秒落锁、亮灯并发出一声轻响。行程不足的一版，槽口偏左，锁舌仍压在模块上，只有滑动声。可从[音效脚本](../assets/code-animation/latch-sfx.py)和[合成清单](../assets/code-animation/latch-mix.json)改声音。

比较接触细节时，用 `ntf compare A.mp4@3.4 B.mp4@3.4 --crop 0.425,0.315,0.45,0.37 --window 1 1.2 --with-audio --output review/latch`。按默认 30 fps 从零计帧，逐步看第 107、108、109 帧的锁舌下沿和灯芯，再原速听声。改过时点后按新时间取帧。

## 比较视线引导和声音

看[左右对照动图](../assets/shot-previews/locator-compare.gif)。左边是原版，右边的线从选中行起笔，灯亮后接到铭牌。推近结束才把“哪”换成“这”。试着在两边分别找灯，哪边更容易找对？线是否挡住了要读的字？

沿用上面的 `animation/study/` 和原版 `web.locate`。[引导版](../assets/code-animation/locator-guide.html)与[配乐](../assets/code-animation/locator-score.py)读取同一份动作时点。[合成清单](../assets/code-animation/locator-mix.json)直接采用引导版画面，加入按键声和亮灯提示音。声音用于模拟演示。

```bash
ntf web-render PROJECT --page animation/study/locator-guide.html --scene guide
ntf score PROJECT --file animation/study/locator-score.py --select locator.score
ntf compose PROJECT --manifest PROJECT/animation/study/locator-mix.json
```

将下面的 A、B、C 分别换成两次 `web-render` 的 `path` 和 `compose` 的 `video_path`，相对路径前加项目目录。先比原版和引导版，再固定引导版画面，切换静音和配乐。打开每个目录里的 `index.html`。改过时点后按各自的首次亮灯时间[重新对齐](review/rhythm.md)。

```bash
ntf compare A.mp4@3.4 B.mp4@3.4 --window 1.2 3.2 --label 原版 --label 编号引导 --output review/guide
ntf compare B.mp4@3.4 C.mp4@3.4 --window 1.2 3.2 --with-audio --output review/sound
```

## 将定位示例中的机柜换成视频

先用[模拟机柜](../assets/code-animation/cabinet.html)单独生成一段没有推镜的素材，再从采用位抽帧。这里只用 8:9 的机柜画面，分屏后恰好占横版右半边。

```bash
ntf web-render PROJECT --page animation/study/cabinet.html --scene rack --width 1280 --height 1440 --fps 30
ntf frames PROJECT --select web.rack --output animation/study/media/rack --width 1280 --height 1440 --fps 30
```

在 `locator.html` 把 `await start();` 改为 `await start({ rack: { frames: 240, fps: 30 } });`，帧数和帧率按上一步返回值填写。用新镜号重渲 `locator.html`。右侧现在放大的是视频里的原像素。若再改模拟设备或时点，需要重新制作对应原片并在空目录抽帧。

换成授权实拍时，用 `ntf import` 登记并选择原片。先按原画幅核实取景，裁出需要的窗口再抽帧，避免强行拉伸。按实际编号、位置和反馈时刻修改推镜，检查放大的仍是同一台。左侧是演示界面，若要证明实际操作，换成同一次操作的录屏并按[原片时间](timeline.md)校准，保留现场声和可核对的响应间隔。
