# 现成写法

全部是**只依赖 t 的纯函数写法**，可以直接搬进 `render(t)`。示例按骨架 `kit.js` 的设计坐标写：短边按 720（16:9 是 1280×720），每帧先 `base()`，之后直接写设计像素，数值不乘缩放系数；`DW`、`DH` 是当前画幅的设计宽高，`ctx`、`DW`、`DH` 从 `kit.js` 引入，其余函数默认已经从 `motion.js` 引入。示例里的 `Display` 指页面自己的展示字体：用 `kit.js` 的 `font(size, weight)`，或在 `index.html` 里用 `@font-face` 声明后写它的名字。这些是手法的骨架，配色、尺寸和节奏按设计备稿重新设计。

示例里的 `b(n)` 是第 n 拍的秒数：`const b = beats(120)`（`motion.js`）。讲解片通常按 `timing.js` 里来自真实配音的 `BEATS` 时点安排，把 `b(n)` 换成对应时点即可。示例提到的音效（click、whoosh、tick、impact）可用 `ntf score` 按同一时点合成（见 [声音后期](sound-mix.md)），也可以导入已有的音效素材。

改编自 garden-skills motion-showreel 的 references/recipes.md（MIT License，见 NoteToFilm 仓库根目录 THIRD_PARTY_NOTICES.md）。

目录：1 遮罩逐字 · 2 前后沿拉伸 · 3 形状变形链 · 4 光标驱动 · 5 穿越转场 · 6 遮罩擦除 · 7 粒子组字 · 8 无状态发射器 · 9 计数器 · 10 SVG 描边 · 11 无缝循环 · 12 WebGL 后期 · 13 拖影 · 14 节拍驱动 · 15 Canvas 伪 3D 体块

---

## 1. 遮罩逐字（字从基线下面弹上来）

```js
function maskedWord(word, x, baseY, size, tIn, { gap = 0.045, tOut = null, color = '#111' } = {}) {   // tOut = null: never leaves
  ctx.font = `800 ${size}px Display`;
  const glyphs = [...word], w = glyphs.map(g => ctx.measureText(g).width);
  let cx = x;
  glyphs.forEach((g, i) => {
    const kIn = spring(t - tIn - i * gap, { freq: 2.6, damp: 0.72 });
    const kOut = tOut == null ? 0 : ease.inCubic(seg(t, tOut + i * gap * 0.6, tOut + i * gap * 0.6 + 0.25));
    ctx.save();
    ctx.beginPath(); ctx.rect(cx - 2, baseY - size * 0.9, w[i] + 4, size * 1.02); ctx.clip();   // 窗口：大写字母高度 + 一点余量
    ctx.fillStyle = color;
    ctx.fillText(g, cx, baseY + (1 - kIn) * size * 1.05 - kOut * size * 1.05);
    ctx.restore();
    cx += w[i];
  });
  return cx - x;   // 整词宽度，方便排后面的元素
}
```
中文按字拆就行；词组整体进场时把 `glyphs` 换成词数组。窗口的上下边界要按字体实际的字高调整，先渲一帧看有没有被裁掉。

## 2. 前后沿拉伸（指示条、进度条、点变线）

```js
// 指示条从 a 移到 b：前沿快、后沿慢，移动中被拉长，落定时恢复
const moves = [[0, 80], [2.0, 420], [3.0, 200]];              // [时间, 目标 x]
const fast = { freq: 3.6, damp: 0.8 }, slow = { freq: 2.2, damp: 0.85 };
const towardRight = (i) => i === 0 || moves[i][1] >= moves[i - 1][1];
// 向右移时右边是前沿；向左移时左边是前沿
const right = springTo(t, moves.map(([tt, x], i) => [tt, x + 56, towardRight(i) ? fast : slow]));
const left  = springTo(t, moves.map(([tt, x], i) => [tt, x,       towardRight(i) ? slow : fast]));
ctx.fillRect(left, y, right - left, 4);
```

## 3. 形状变形链（一个元素变成一串界面状态）

```js
// 每个状态：[x, y, w, h, radius]，颜色单独插值
const S = [
  [DW/2 - 108, DH/2 - 28, 216, 56, 28],   // 按钮
  [DW/2 - 28,  DH/2 - 28, 56,  56, 28],   // 加载圈
  [DW/2 - 200, DH/2 - 40, 400, 80, 40],   // 灵动岛
  [DW/2 - 240, DH/2 - 148, 480, 296, 24], // 卡片
];
const T = [0, b(2), b(4), b(6)];
const box = springTo(t, S.map((s, i) => [T[i], s]), { freq: 2.4, damp: 0.78 });
const k = T.findLastIndex(x => t >= x);                     // 当前状态序号
const col = mix(COLORS[Math.max(0, k - 1)], COLORS[k], spring(t - T[k]));
ctx.fillStyle = col; ctx.beginPath(); ctx.roundRect(...box.slice(0, 4), box[4]); ctx.fill();
// 容器里的内容：每个状态自己的进场（T[k] + 0.12s 之后淡入并上移）和出场（下一个 T 之前 0.1s 模糊淡出）
```
内容切换时在旧内容上加 `ctx.filter = 'blur(6px)'` 并淡出 0.1 秒，新内容延后 0.08 秒进场，这样新旧文字不会叠在一起。

## 4. 光标驱动

```js
// 光标路径：关键帧 + 每段的缓动；按下状态由区间决定
const cur = tween(t, [[0, [DW*0.7, DH*0.8]], [b(1.5), [DW/2, DH/2], glide], [b(3.5), [DW/2 + 160, DH/2], ease.inOutCubic]]);
const down = (t > b(1.8) && t < b(2.0)) || (t > b(2.5) && t < b(3.6));     // 点击 + 拖拽
const press = down ? 0.88 : 1;                                             // 按下时光标缩小
// 拖拽：拖动期间数值由光标位置算出来，松手后用弹簧回到吸附值
const raw = clamp((cur[0] - trackX) / trackW);
const value = t < b(3.6) ? raw : springTo(t, [[b(3.6), raw], [b(3.6) + 0.001, Math.round(raw * 4) / 4]]);
```
点击那一帧需要音效时，导入点击音效素材，在合成里放到同一时点。光标本身用简单的矢量箭头，按下时加一个扩散的圆环。

## 5. 穿越转场（镜头冲进一个点，里面是下一镜）

```js
// p: 0→1 的转场进度；target: 场景 A 里要冲进去的点（比如字母 O 的中心）；Z: 冲进去时的总放大倍数
function zoomThrough(p, target, drawA, drawB, Z = 60) {
  const e = ease.inOutExpo(p);
  if (e < 0.5) {                                   // 前半段：A 绕 target 指数放大
    const z = Math.pow(Z, e * 2);
    ctx.save(); camera(ctx, DW, DH, { x: target[0], y: target[1], zoom: z }); drawA(); ctx.restore();
  } else {                                         // 后半段：B 从很小放大到 1，B 的中心就是那个点
    const z = Math.pow(Z, (e - 0.5) * 2) / Z;
    ctx.save(); camera(ctx, DW, DH, { x: DW / 2, y: DH / 2, zoom: z }); drawB(); ctx.restore();
  }
}
```
要点：A 的「孔」里填上 B 的主色，这样中点交接时颜色是连续的；在 p ≈ 0.5 那一帧放一个 whoosh 的峰值，渲染时加 `ntf web-render --subframes 4`，效果会好很多。

## 6. 遮罩擦除（用场景里的形状露出下一镜）

```js
const p = snap(seg(t, t0, t0 + 0.6));
drawA();
ctx.save();
ctx.beginPath();
// 斜切擦除：一条平行四边形从左扫到右
const x = lerp(-DW * 0.4, DW * 1.2, p), slant = DH * 0.35;
ctx.moveTo(-DW, 0); ctx.lineTo(x + slant, 0); ctx.lineTo(x, DH); ctx.lineTo(-DW, DH); ctx.closePath();
ctx.clip(); drawB(); ctx.restore();
```
把路径换成一个巨大的字（`ctx.font` + `ctx.fillText` 配合 `globalCompositeOperation = 'destination-in'`），就是「文字即窗口」。`destination-in` 会作用到画布上已有的全部内容，文字窗口要先在离屏画布上画好 B 再用字裁，最后整张贴回主画布。

## 7. 粒子组字（无状态写法）

```js
// 初始化（READY 之前，只做一次，结果固定）：在离屏画布上写字，按网格采样得到目标点
function sampleText(text, font, w, h, step) {
  const c = new OffscreenCanvas(w, h), g = c.getContext('2d');
  g.font = font; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(text, w / 2, h / 2);
  const d = g.getImageData(0, 0, w, h).data, pts = [];
  for (let y = 0; y < h; y += step) for (let x = 0; x < w; x += step) if (d[(y * w + x) * 4 + 3] > 128) pts.push([x, y]);
  return pts;
}
const TARGETS = sampleText('MOTION', `900 200px Display`, DW, DH, 4);   // 字体加载完以后再调用

// render(t) 里：每个粒子 i 的位置只由 i 和 t 决定
TARGETS.forEach(([tx, ty], i) => {
  const r = rng(i + 1), sx = r() * DW, sy = r() * DH, delay = r() * 0.6;   // 起点和延迟由序号决定
  const k = spring(t - tForm - delay, { freq: 1.8, damp: 0.8 });        // 聚合
  const boom = ease.outExpo(seg(t, tBurst, tBurst + 0.8));              // 炸开
  const ang = r() * TAU, dist = 130 + r() * 400;
  const drift = (noise1(t * 0.7 + i * 0.13) - 0.5) * 20 * (1 - k);     // 聚合前的漂浮
  const x = lerp(sx, tx, k) + drift + Math.cos(ang) * dist * boom;
  const y = lerp(sy, ty, k) + drift + Math.sin(ang) * dist * boom;
  ctx.fillRect(x, y, 2, 2);
});
```
几千个粒子 Canvas 能撑住；上万个时改用 WebGL 的点精灵，或者 Three.js 的 `InstancedMesh`（同样把公式写在顶点着色器里，uniform 传 t）。

同一组粒子依次组成几个词或图形时，粒子数 N 固定，各目标的点数不同。第 w 个目标按比例取点，前一个目标的位置作为起点，按顺序叠加：

```js
const pick = (pts, i) => pts[pts.length > N ? Math.floor(i * pts.length / N) : i % pts.length];   // 点多于粒子时均匀抽样
let [x, y] = start(i);
TIMES.forEach((tw, w) => { const k = spring(t - tw - hash(i, w) * 0.4, { freq: 1.9, damp: 0.72 }); if (k > 0) { const [tx, ty] = pick(TARGETS[w], i); x = lerp(x, tx, k); y = lerp(y, ty, k); } });
```
只用 `i % pts.length` 而点比粒子多时，取到的是按行扫描的前 N 个点，字只会组出上半部分。

## 8. 无状态发射器（火花、尾迹、彩纸）

```js
// 粒子 i 在 born = i / rate 出生，寿命 life；位置是解析式，不需要上一帧
function emitter(t, { rate = 120, life = 1.2, origin, speed = 400, gravity = 600, seed = 3, tStart = 0, tEnd = Infinity }) {
  const first = Math.max(0, Math.floor((t - life - tStart) * rate)), last = Math.floor((Math.min(t, tEnd) - tStart) * rate);
  for (let i = first; i <= last; i++) {
    const born = tStart + i / rate, age = t - born; if (age < 0 || age > life) continue;
    const a = -Math.PI / 2 + (hash(i, seed) - 0.5) * 1.2, v = speed * (0.5 + hash(i, seed + 1));
    const x = origin[0] + Math.cos(a) * v * age, y = origin[1] + Math.sin(a) * v * age + 0.5 * gravity * age * age;
    ctx.globalAlpha = 1 - age / life; ctx.fillRect(x, y, 3, 3);
  }
  ctx.globalAlpha = 1;
}
```

## 9. 计数器

柱长和数字需要同步时，先从镜内时间算一次进度，再用同一读数画柱和排字。下例中的 `k` 已缓动，若把它传给 `countUp`，传入 `{ease: ease.linear}` 以免数字先跑到终值。

```js
const k = ease.inOutCubic(seg(t, start, end));
const shown = target * k;
ctx.fillRect(x(0), y, x(shown) - x(0), height);
text(shown.toFixed(1) + '%', right, y - 18, 36, { align: 'right' });
```

[同位对照示例](../assets/code-animation/index.html)中的 `82` 配 `unit: '%'` 表示 82%。`decimals` 取原数据需要的小数位，先核准来源再填。缺测用 `{label: '复检', value: null, missing: '未测'}`，不画柱和差值。把 100、82 换成 82、95 试一次，再换成 0、0。读数、括线位置和说明都要跟着变。只有一个数字、没有同步图形时，可以单独强调它落定的时刻。

```js
const v = Math.round(lerp(0, 12800, ease.outExpo(seg(t, t0, t0 + 2.0))));
const land = pulse(t, t0 + 2.0, 0.15);                         // 落定时砸一下
ctx.save(); ctx.translate(cx, cy); ctx.scale(1 + land * 0.08, 1 + land * 0.08);
ctx.font = `800 150px Display`; ctx.textAlign = 'center';
ctx.fillText(v.toLocaleString('en-US'), 0, 0); ctx.restore();
// 声音：滚动期间按数值变化放 tick（越来越稀），落定放 impact
```

## 10. SVG 描边（logo、手写标注）

```html
<svg viewBox="0 0 400 200"><path id="p" pathLength="1" d="..." fill="none" stroke="#111" stroke-width="6" stroke-dasharray="1"/></svg>
```
```js
const k = ease.inOutCubic(seg(t, t0, t0 + 1.2));
document.getElementById('p').style.strokeDashoffset = 1 - k;
```
多条路径错峰：每条路径的起点 `t0 + i * 0.08`。描完以后再用弹簧把填充色铺上去。

## 11. 无缝循环

```js
const th = TAU * (t % DUR) / DUR;                          // 所有运动都写成 th 的函数
const x = Math.cos(th * 2 + i * 0.3) * R;                  // 整数倍频率 → 首尾天然衔接
const n = noise2(Math.cos(th) * 1.5 + 10, Math.sin(th) * 1.5 + 10, i);   // 在圆上采样噪声 = 周期噪声
```
看接缝：用 `ntf sheet 素材 --start <末尾前 0.3 秒> --fps 24` 和 `--end 0.3` 的开头一段对照（`render(DUR) = render(0)`，最后一帧比第一帧早一帧，所以首尾两帧不必完全一样），再把素材连播两遍。

## 12. WebGL 后期（CRT / 色差 / 暗角 / 半调都在这一层）

```html
<canvas id="src" style="display:none"></canvas><canvas id="out"></canvas>
```
```js
const src = document.getElementById('src'), out = document.getElementById('out');
const ctx = setupCanvas(src, W, H);                                  // 内容照常画在 src 上
out.width = src.width; out.height = src.height; out.style.width = W + 'px'; out.style.height = H + 'px';
const gl = out.getContext('webgl2', { preserveDrawingBuffer: true, antialias: false });
const vs = `#version 300 es
in vec2 p; out vec2 uv; void main(){ uv = p * 0.5 + 0.5; uv.y = 1.0 - uv.y; gl_Position = vec4(p, 0, 1); }`;
const fs = `#version 300 es
precision highp float; in vec2 uv; out vec4 o; uniform sampler2D tex; uniform float t, hit; uniform vec2 res;
vec2 curve(vec2 u){ u = u * 2.0 - 1.0; u *= 1.0 + 0.06 * dot(u.yx, u.yx); return u * 0.5 + 0.5; }   // 显像管弧面
void main(){
  vec2 u = curve(uv);
  if (u.x < 0.0 || u.x > 1.0 || u.y < 0.0 || u.y > 1.0) { o = vec4(0, 0, 0, 1); return; }
  float ca = 0.0015 + hit * 0.008;                                   // 色差：撞击时加强
  vec3 c = vec3(texture(tex, u + vec2(ca, 0)).r, texture(tex, u).g, texture(tex, u - vec2(ca, 0)).b);
  c *= 0.82 + 0.18 * sin(u.y * res.y * 3.14159);                     // 扫描线
  c *= 1.0 - 0.35 * pow(length(uv - 0.5) * 1.3, 2.0);                // 暗角
  o = vec4(c, 1);
}`;
const prog = gl.createProgram();
for (const [type, s] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) {
  const sh = gl.createShader(type); gl.shaderSource(sh, s); gl.compileShader(sh);
  if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(sh));   // 编译失败要大声报错
  gl.attachShader(prog, sh);
}
gl.linkProgram(prog); gl.useProgram(prog);
gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
const loc = gl.getAttribLocation(prog, 'p'); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
const tex = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, tex);
gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);

function post(t, hit = 0) {                                          // 在 render(t) 末尾调用
  gl.viewport(0, 0, out.width, out.height);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, src);
  gl.uniform1f(gl.getUniformLocation(prog, 't'), t);
  gl.uniform1f(gl.getUniformLocation(prog, 'hit'), hit);
  gl.uniform2f(gl.getUniformLocation(prog, 'res'), H, H);            // 扫描线密度按画面高度
  gl.drawArrays(gl.TRIANGLES, 0, 3); gl.finish();
}
```
像素风：`src` 用低分辨率的逻辑画布，纹理过滤改成 `gl.NEAREST`。半调：在片元着色器里按亮度画网格圆点。颗粒不要在着色器里逐帧加；确需动态颗粒时用 `ntf web-render --grain`，先看 [motion-craft.md](motion-craft.md) 第 9 节的体积代价。

这个页面没有骨架的 `#c` 画布，不引入 `kit.js`：`W`、`H` 取自 `renderInfo()`，`src` 上按舞台像素画，前面各节的设计像素数值在这里要乘 `Math.min(W, H) / 720`。

## 13. 拖影（不开运动模糊时的快速运动）

```js
// 沿时间往回采样几次，透明度递减：得到方向正确的拖影
for (let k = 4; k >= 0; k--) {
  const tt = t - k * 0.012;                 // 往回 12ms 一份
  ctx.globalAlpha = k === 0 ? 1 : 0.18 * (1 - k / 5);
  drawMover(tt);                            // 只画快速运动的那个元素
}
ctx.globalAlpha = 1;
```

## 14. 节拍驱动

```js
import { beats } from './motion.js';
const BPM = 120, b = beats(BPM), BEAT = b(1);
const hits = [b(4), b(8), b(12)];                 // 重拍时点：有配乐时从乐曲量出，写进 timing.js
const kick = pulse(t, hits, 0.14);                // 每个重拍：缩放 / 亮度脉冲
const beatIndex = Math.floor(t / BEAT);           // 当前第几拍，可以用来轮换颜色、版式
const onBeat = (t % BEAT) / BEAT;                 // 拍内进度 0→1，可以驱动拍内的小动作
```
有配乐时，把乐曲的拍点、强拍和高潮时点量出来，作为数组写进 `timing.js`，画面从这里读，合成时同一首曲子作为背景轨。

**转场的揭开点对拍**：先量出新画面在转场进行到多少时第一次露出来（`reveal`，0–1），再倒推起点，拍点那一帧就是新画面露脸的那一帧。拍点上的冲击加在整个舞台上，新旧两层一起放大再弹回：

```js
import { beats, revealOn } from './motion.js';
const b = beats(120);
const HIT = b(16), TD = 0.5;                       // 第 16 拍要换镜；这个光圈转场 0.5 秒，进行到 30% 时新画面开始露出
const T0 = revealOn(HIT, TD, 0.3);                 // = HIT − 0.15 s
const p = seg(t, T0, T0 + TD);                     // 转场进度 0→1
const punch = 1 + 0.03 * pulse(t, [HIT], 0.2);     // 拍点那一帧放大 3%，约 0.3 秒回到 1
ctx.save(); camera(ctx, DW, DH, { zoom: punch });    // 冲击作用在两层上，不只是新层
drawOld(t); drawIris(p, () => drawNew(t));
ctx.restore();
```
渲完用 `ntf sheet 素材 --start <HIT − 0.2> --end <HIT + 0.2> --fps 24` 看连续帧：拍点那一帧应该已经看得到新画面，而且整屏有明显变化。

## 15. Canvas 伪 3D 体块（平面网格立成空间，不用 Three.js）

规则网格上的方块、柱子、楼群、柱状图，用 `motion.js` 的 `camera3d` + `drawBoxes` 就够了：透视投影 + 画家算法，几百个体块一帧几毫秒，和 2D 画面共用同一张画布，所以「平面 → 立体」可以是连续的一个镜头。

```js
import { camera3d, drawBoxes, glide, seg, spring, lerp, mix, TAU, beats } from './motion.js';
const BAR = beats(120)(4);                                          // 一小节
const S = 64, F = 930;                                               // 网格间距；焦距固定，推近靠缩短 dist
const INK = { top: '#F8F7F3', px: '#8E8B85', nx: '#D2CFC8', pz: '#111', nz: '#3A3936' };   // 每个朝向一个颜色 = 光照
const tilt = glide(seg(t, t0, t0 + 1.6));
const cam = camera3d({ W: DW, H: DH, focal: F, dist: F * lerp(1, 0.92, tilt),
  pitch: lerp(Math.PI / 2, 35 * Math.PI / 180, tilt),               // π/2 = 正俯视：和 2D 版式完全重合
  yaw: lerp(0, 0.5, tilt), cx: DW / 2 + DW * 0.16 * tilt, cy: DH / 2 + DH * 0.2 * tilt });   // 主体让出位置给大字
const boxes = [];
for (let i = -7; i <= 7; i++) for (let j = -7; j <= 7; j++) {
  const d = Math.hypot(i, j); if (d > 6.5) continue;                // 圆形岛：轮廓干净，留出天空放字
  const h = S * spring(t - t0, { freq: 1, damp: 0.95 }) * (0.4 + 2.4 * (0.5 + 0.5 * Math.cos(0.6 * d - TAU * (t - t0) / BAR)));
  const top = mix('#111', INK.top, Math.min(1, h / (S * 0.4)));    // 高度 0 时顶面是墨色方块，长高后变亮：没有颜色跳变
  boxes.push({ x: i * S, z: j * S, w: S * 0.5, h, color: { ...INK, top } });
}
drawBoxes(ctx, cam, boxes);
```

要点：
- **正俯视 = 平面**：`pitch = π/2`、高度为 0 时，体块就是 2D 网格上的方块（`focal = dist` 时比例 1:1）。从 2D 段切进来时，让 2D 的最后一帧和这一帧对齐，再开始俯仰，观众看到的是「平面立起来」，不是切镜头。
- 相机基向量直接由 pitch / yaw 构造，正俯视不会像 `lookAt(cross(forward, worldUp))` 那样退化。
- 画家算法按到相机的水平距离从远到近排序，适合互相分开的体块；体块互相穿插或者要真实光影、阴影时，换 Three.js。
- 世界坐标里 y 朝上、地面 y = 0；yaw = 0 时相机在 +z 一侧，`pz` 是正面。
- 大字和体块同屏时先定「文字禁入区」（见 [代码动画素材](code-animation.md)），用 `cx / cy` 和岛的半径把体块挡在外面，渲几张静帧确认。
