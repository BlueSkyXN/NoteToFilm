# 第三方参考与许可

NoteToFilm 自有内容以 GPL-3.0-or-later 发布，见 [LICENSE](LICENSE)。随项目分发的第三方代码、文本及其改编保留原作者许可，下表列出对应文件。仅用于设计对照的来源列在“只参考思路”一节。

## garden-skills

- 来源：<https://github.com/ConardLi/garden-skills>，提交 `9578a34edf3c359da23d8a632b72790834961d11`，`skills/motion-showreel`；表中标注“2b9a893”的条目来自提交 `2b9a89340b70f632d31c0f1c69fce94a7912423e`
- 协议：MIT License（原作者许可文本见本节末尾）

| 本仓库位置 | 复用或改编的内容 |
|---|---|
| `.agents/skills/notetofilm-compose/assets/code-animation/motion.js` | 时间驱动辅助函数（缓动、弹簧、噪声、混色、相机、2.5D 体块）；文件末尾的讲解图形函数为本项目编写 |
| `.agents/skills/notetofilm-compose/references/code-recipes.md` | references/recipes.md 的写法与代码，替换为本项目的命令与时间来源 |
| `.agents/skills/notetofilm-compose/references/motion-craft.md` | references/craft.md，以及 references/review.md 的审片项与常见问题 |
| `.agents/skills/notetofilm-direct/references/styles/` 中的 blueprint、copperplate-engraving、data-motion、editorial-collage、isometric-infographic、swiss-editorial、whiteboard-explainer 七个风格文件 | 风格库对应文件的主体；「在 NoteToFilm 中制作」与声音一节为本项目改写 |
| `.agents/skills/notetofilm-direct/references/styles/INDEX.md`、`.agents/skills/notetofilm-direct/assets/style-recipe.template.md` | references/styles/INDEX.md 的用法、三个方向与混搭规则，SKILL.md 第 3 步“已定风格先出三帧”，以及 styles/_template.md 的栏目结构 |
| `.agents/skills/notetofilm-direct/assets/design-brief.template.md` 的设计摘要 | references/brief-template.md 中 Reel Read 的字段结构（对标、候选结构、辨识信号、开头、记忆点、声音、禁止项） |
| `.agents/skills/notetofilm-direct/references/sound-design.md` | references/sound.md 的声音方向、戏剧曲线菜单与声音默认味，改写为讲解片的四层声音 |
| `.agents/skills/notetofilm-compose/references/sound-mix.md` 的时间规则 | references/sound.md 的时间规则（转场声最响处对准切点、声音先行与延续）；音效命令与预混脚本为本项目编写 |
| `.agents/skills/notetofilm-compose/references/delivery.md` 的审片记录与独立审片 | references/review.md 的审片记录格式与独立审片做法 |
| `.agents/skills/notetofilm-direct/references/formats.md` 的“数据爆点”“片头、落版与金句” | references/formats.md 中 D、E、G 三类用途的结构与坑 |
| `runtime/notetofilm_cli/data/text_hook.js` | scripts/lib/text-hook.mjs 的页面内文字位置记录 |
| `runtime/notetofilm_cli/web_render.py` | `render(t)` 页面约定、浏览器启动参数、确定性比对、子帧平均、超采样与颗粒的做法（以 Python 与 FFmpeg 重写） |
| `runtime/notetofilm_cli/synth.py`（2b9a893） | scripts/lib/synth.mjs 的乐器配方、和弦与音阶表、session 接口（节奏、总线、侧链、共享混响）与 Freeverb 调音，以 Python 标准库与 FFmpeg 重写 |
| `runtime/notetofilm_cli/inspection.py` 的倍频程平衡、重拍前凹陷与有意停留（2b9a893） | scripts/audio.mjs check 的倍频程能量、drop 呼吸量与提示阈值，scripts/inspect.mjs 的 HOLDS 判定（前后放宽 0.35 秒），以 FFmpeg 测量重写 |
| `.agents/skills/notetofilm-direct/references/styles/` 中的 minimal-ui、terminal-ascii、one-line、particle-field 四个风格文件（2b9a893） | 风格库对应文件的主体；声音一节改写为 `ntf score`，补充「在 NoteToFilm 中制作」与本项目实验中的做法 |
| `.agents/skills/notetofilm-direct/references/styles/` 中的 art-deco、cel-anime-80s、cinematic-title、comic-pop、concept-morph、crayon-storybook、crt-vhs、dark-keynote、flat-vector、generative-geometry、glass-material、glitch-digital、guochao、hologram-hud、illuminated-manuscript、ink-wash、kinetic-brutalist、liquid-shader、mixed-media-era、painterly、paper-cut、pixel-diorama、pixel-game、risograph-print、rubber-hose、shadow-puppet、soft-3d-toy、soft-organic、stained-glass、synthwave-neon、tilt-shift-miniature、ukiyo-e 三十二个风格文件（2b9a893） | 风格库对应文件的主体；删去上游的“技术路线”，声音一节改写为 `ntf score` 与授权曲目的写法，补充「人物造型与表演」、生图风格段和「在 NoteToFilm 中制作」，部分文件补充本项目的实测 |
| `.agents/skills/notetofilm-compose/references/sound-mix.md` 的“代码合成配乐”（2b9a893） | references/sound.md 第 1 档内置合成的接口说明、低频控制、侧链与混音建议、检查方法和声音默认味 |

## 只参考思路，未复用代码和文本

| 来源 | 上游协议 | 参考的思路及本项目的用法 |
|---|---|---|
| [script-ali · 拆镜与改稿](https://github.com/terese1993-lang/script-ali/tree/d7e3654cddaff57bb307eedbf2036bd10ab7d383/references) | 该提交未标明许可 | 参考按原话拆镜、区分当时所知与事后信息、按段合稿的思路。导演与工作流指引及[产品演示案例](.agents/skills/notetofilm-direct/references/commercial-example.md)由本项目独立编写。 |
| [OpenMotion · Motion.md 设计说明](https://github.com/nexu-io/openmotion/blob/19e492000238eaed6cc304156c5051e936369fc1/docs/motion-md.md) | Apache-2.0 | 把一段参考片看成一连串观看动作：观众先注意什么，什么时候发现变化，哪一声使结果落定。NoteToFilm 在[导演备稿](.agents/skills/notetofilm-direct/assets/design-brief.template.md)中用自己的材料重排这些时刻，再写入正式分镜。 |
| [HyperFrames · 可按时间定位的动画](https://github.com/heygen-com/hyperframes/blob/765883195eb0a40c1062715879270e55f9074a67/README.md#how-it-works) | Apache-2.0 | 把镜头定位到同一时刻，就能复查一个动作的前后状态。NoteToFilm 的[因果草图](.agents/skills/notetofilm-direct/references/shot-studies.md)用项目自己的 Pillow 脚本逐帧绘制。实际制片沿用镜号、素材和合成时间表。 |
| [garden-skills](https://github.com/ConardLi/garden-skills/tree/9578a34edf3c359da23d8a632b72790834961d11/skills) 的 web-video-presentation、web-design-engineer 等技能 | MIT | 口播与画面分工、信息逐步揭示、设计工作方法 |
| Z.ai 的 ZCode 官方插件 `video-agent-kit` 0.4.3，见随包 README 的 `video_watch_segment`、`qc_preview` | MIT | 按时间抽帧的联系表与局部复看、冻结/黑场/静音检测、中文分词断行、配音回听。NoteToFilm 用 `ntf sheet` 定位剪点，用 `ntf inspect --scan` 找到停留，再由剪辑者判断是否需要收短。 |

### 可修改镜头与审片

以下资料用于比较制作方法。新增的[五段镜头](.agents/skills/notetofilm-compose/references/shot-examples.md)使用 NoteToFilm 现有绘制工具和自行编写的场景、文案与素材。绘制工具中已有的改编见上方 garden-skills 条目。

| 参考 | 上游许可 | 在本项目中的用法 |
|---|---|---|
| [iart-ai/motion-skills](https://github.com/iart-ai/motion-skills/blob/eaa73411fc299ef205c89ada88f0d74f018378d1/skills/talking-head-b-roll/SKILL.md)、[数据动画](https://github.com/iart-ai/motion-skills/blob/eaa73411fc299ef205c89ada88f0d74f018378d1/skills/chart-animation/SKILL.md) | MIT | 分清可提前建立的结构、同步读数和应保留的悬念。用当帧数值计算柱长和标签。 |
| [taste-skill](https://github.com/Leonxlnx/taste-skill/blob/bada7b70eb0c0f0d59ebfeac5c3022d54646b0eb/skills/taste-skill/SKILL.md) | MIT | 从题材本身寻找画面构思；结合观看尺寸比较主体与细节。 |
| [Cinetic Studio 的动作对照](https://github.com/Leonxlnx/cinetic/blob/3f7836b6b7b49f09c4b9768d8930b1ca8004164b/skills/cinetic-studio/references/tools.md#compare-two-moments)和[动态文字](https://github.com/Leonxlnx/cinetic/blob/3f7836b6b7b49f09c4b9768d8930b1ca8004164b/skills/cinetic-studio/references/type-and-vfx.md) | MIT | 参考以同一事件对齐两版和换字时保留共同部分的思路。回放页基于 NoteToFilm 的原帧时间与声音截取实现。机柜定位示例使用本项目的图形、文字和合成声音。 |
| [OpenMontage 产品拍摄](https://github.com/OpenMontageInc/OpenMontage/blob/4daa0566053be270ee6109dee0b0c940bcce7301/skills/creative/commercial-product-video.md)、[录屏设计](https://github.com/OpenMontageInc/OpenMontage/blob/4daa0566053be270ee6109dee0b0c940bcce7301/skills/pipelines/screen-demo/scene-director.md) | AGPL-3.0 | 看清操作、反馈和遮挡前后的产品身份，按用途决定取景。 |
| [cpp-3d-styles](https://github.com/petergpt/cpp-3d-styles/blob/839fc738a85513fc7bd14fb36076029e3d6ac89f/skills/code-to-video-cpp/references/atlas.md) | MIT | 在同一处指出修改入口、关键画面与换题材的做法，用抽屉遮挡对照比较解释效果。 |
| [HyperFrames](https://github.com/heygen-com/hyperframes/blob/0d3311732fed7533ec5594e64daf9b20efc52fae/skills/hyperframes/references/review.md) | Apache-2.0 | 结合观看尺寸、剪点和具体事件定位问题，说明改哪里和保留什么。 |
| [Remotion](https://github.com/remotion-dev/remotion/blob/f7bf0e882db6f7b06e0069bb418c6792f1ec2473/packages/core/src/use-current-frame.ts)、[文字布局](https://github.com/remotion-dev/remotion/blob/f7bf0e882db6f7b06e0069bb418c6792f1ec2473/packages/layout-utils/src/layouts/fit-text-on-n-lines.ts) | [Remotion License](https://github.com/remotion-dev/remotion/blob/f7bf0e882db6f7b06e0069bb418c6792f1ec2473/LICENSE.md) | 镜内时间与全片时间分开换算。结合本项目的中文换行规则测量文字。 |
| [GSAP](https://github.com/greensock/GSAP/blob/5e6c35ff8eedea12d4f229129def635277d8b0f2/src/gsap-core.js#L390-L414) | [GSAP Standard License](https://gsap.com/community/standard-license/) | 用命名的事件时点安排相关动作，示例使用普通 JavaScript 计算相对时间。 |
| [blender-skills](https://github.com/arjun988/blender-skills/blob/7b6c2b12b00c9774d4e504f785db32ce9761f250/.claude/skills/references/reference-image-match.md) | MIT | 比较产品前先对齐视角，按轮廓、结构、表面细节的顺序查差异。 |

## garden-skills 许可文本

```text
MIT License

Copyright (c) 2026

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
