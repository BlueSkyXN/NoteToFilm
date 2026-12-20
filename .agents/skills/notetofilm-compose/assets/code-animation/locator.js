// 虚构演示。两路共用点击时刻。使用实拍时，亮灯和编号以素材内部的真实状态为准。
import { ctx, stage, box, disk, text, font, fitLines, faded, measure } from './kit.js';
import { seg, ease, lerp, loadFonts } from './motion.js';
import { clipLibrary } from './clips.js';

const devices = ['K15', 'K16', 'K17', 'K18', 'K19'];
const cues = await (await fetch(new URL('./locator.json', import.meta.url))).json();
const { target, select, click } = cues;
// 3.2 + 0.6 会略大于 3.8，让按帧判断的亮灯迟一帧。
const light = Number((click + cues.response).toFixed(9)), focus = light + cues.hold;
const row = devices.indexOf(target);
const faceY = i => 116 + 122 * i;
const ink = '#112533', blue = '#035BCC', chalk = '#EFF4F6';
const move = (t, start, duration) => ease.inOutCubic(seg(t, start, start + duration));

function metal(x, y, w, h, top, bottom) {
  const g = ctx.createLinearGradient(x, y, x, y + h);
  g.addColorStop(0, top); g.addColorStop(1, bottom);
  ctx.fillStyle = g; ctx.fillRect(x, y, w, h);
}

// 同一盏灯的灯芯、反光和光晕共用一次亮灭。几何均按 640 × 720 的原片坐标画。
function rackFace(i, on) {
  const y = faceY(i);
  metal(27, y - 57, 586, 114, '#4E6170', '#273742');
  metal(30, y - 54, 580, 108, '#30404D', '#18242E');
  for (const x of [45, 595]) {
    for (const dy of [-36, 36]) {
      disk(x, y + dy, 6, '#0D151E'); disk(x, y + dy, 4, '#93A1A8');
      ctx.fillStyle = '#384855'; ctx.fillRect(x - 3, y + dy, 6, 1.5);
    }
  }
  for (let j = 0; j < 10; j++) {
    for (let k = -3; k <= 3; k++) {
      ctx.fillStyle = '#0B131D'; ctx.fillRect(67 + 5 * j, y + k * 10 - 3, 3, 7);
    }
  }
  box(133, y - 23, 90, 46, 3, { fill: '#DCE4E8' });
  text(devices[i], 178, y + 1, 30, { weight: 700, family: 'mono', align: 'center', baseline: 'middle', color: ink });
  for (let k = 0; k < 12; k++) {
    const x = 330 + k % 6 * 39, top = y - 35 + Math.floor(k / 6) * 40;
    metal(x, top, 36, 31, '#95A5AD', '#435561');
    ctx.fillStyle = '#0B131C'; ctx.fillRect(x + 2, top + 3, 32, 23);
    ctx.fillRect(x + 12, top + 24, 12, 5);
    ctx.fillStyle = '#997C4B';
    for (let p = 0; p < 8; p++) ctx.fillRect(x + 7 + p * 3, top + 4, 1, 6);
  }
  disk(570, y - 29, 3, '#8CD2AB');
  disk(275, y, 17, '#0A1017'); disk(275, y, 12, '#526578');
  if (on) {
    const glow = ctx.createRadialGradient(275, y, 5, 275, y, 69);
    glow.addColorStop(0, '#52EFFF'); glow.addColorStop(.28, '#029CFF99'); glow.addColorStop(1, '#0084FF00');
    disk(275, y, 69, glow); disk(275, y, 12, '#DDFFFF');
  }
}

function cabinet(t) {
  metal(0, 0, 640, 720, '#0D1825', '#050E16');
  for (const x of [11, 616]) metal(x, 0, 13, 720, '#647889', '#2B3945');
  const on = t >= light && (t - light) % .9 < .54;
  devices.forEach((_, i) => rackFace(i, i === row && on));
}

// 推近完成后把问句变成回答。共用的字和编号始终画在原来的位置。
function heading(t, title, guided) {
  const style = { color: ink, weight: 700 }, size = title.size;
  if (!guided) return text(title.lines[0], 64, 160, size, style);
  const fixed = '一台是 ' + target, x = 64 + measure('哪', size, 700);
  text(fixed, x, 160, size, style);
  const k = seg(t, focus + 1.1, focus + 1.42);
  const change = k < .5 ? k * 2 : (k - 1) * 2;
  const y = 160 - 15 * change;
  faded(1 - Math.abs(change), () => {
    text(k < .5 ? '哪' : '这', 64, y, size, { ...style, color: k < .5 ? ink : blue });
    text(k < .5 ? '？' : '。', x + measure(fixed, size, 700), y, size, style);
  });
}

function panel(t, title, time, guided) {
  ctx.fillStyle = chalk; ctx.fillRect(0, 0, 640, 720);
  text('设备定位  /  模拟演示', 66, 78, 24, { color: '#455D6E' });
  heading(t, title, guided);
  const chosen = time >= select;
  const pressed = time >= click && time < click + .15;
  const y = faceY(row);
  devices.slice(1, 4).forEach((name, i) => {
    const active = chosen && target === name, cy = faceY(i + 1);
    box(63, cy - 48, 507, 96, 7, { fill: active ? '#D8E9FF' : '#FFFFFF', stroke: active ? blue : '#D2DEE4', width: 2 });
    disk(103, cy, 12, active ? blue : '#ADC0CC'); disk(103, cy, active ? 5 : 9, 'white');
    text(name, 141, cy + 11, 32, { weight: 700, color: active ? blue : ink, family: 'mono' });
    text('在线', 533, cy + 9, 24, { align: 'right', color: '#425C67' });
  });
  box(63, 567, 507, 80, 9, { fill: !chosen ? '#D3DEE3' : pressed ? '#00347A' : blue });
  text(time >= click + .15 ? '定位指令已发送' : '开启定位灯', 316, 618, 30,
    { weight: 700, color: chosen ? 'white' : '#4D646E', align: 'center' });
  // 点击后停住再退场，别让指针和右侧的灯同时争夺视线。
  const travel = move(t, select - .75, .75), press = move(t, click - .85, .76);
  const x = lerp(lerp(470, 105, travel), 468, press);
  const cy = lerp(lerp(190, y, travel), 609, press);
  ctx.save(); ctx.translate(x, cy);
  ctx.globalAlpha = 1 - seg(t, click + .17, click + .42);
  if (pressed) ctx.scale(.84, .84);
  ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(6, 38); ctx.lineTo(15, 29); ctx.lineTo(23, 44);
  ctx.lineTo(31, 40); ctx.lineTo(23, 25); ctx.lineTo(36, 24); ctx.closePath();
  ctx.lineWidth = 5; ctx.lineJoin = 'round'; ctx.strokeStyle = 'white'; ctx.stroke();
  ctx.fillStyle = ink; ctx.fill(); ctx.restore();
}

// 从选中行的编号下方起笔。先等灯亮，再把线接到同一高度的铭牌下方。
function guide(t, time) {
  if (time < click || time >= focus) return;
  const y = faceY(row), lit = time >= light;
  const fade = 1 - move(t, focus - .38, focus);
  // 两侧用二次加速、减速，按路程分配时间，交接处的速度相同。
  const from = 141, seam = 620, to = 640 + 133 + 90;
  const arrive = light + cues.response * (to - seam) / (seam - from);
  const tip = lit ? lerp(seam, to, ease.outQuad(seg(t, light, arrive)))
                  : lerp(from, seam, ease.inQuad(seg(t, click, light)));
  faded(fade, () => {
    if (lit) {
      const shade = move(t, light, light + .2);
      for (const [top, bottom] of [[0, y - 60], [y + 60, 720]]) {
        box(640, top, 640, bottom - top, 0, { fill: '#061224', alpha: .63 * shade });
      }
    }
    const color = ctx.createLinearGradient(560, 0, 700, 0);
    color.addColorStop(0, blue); color.addColorStop(1, '#79EFFF');
    box(from, y + 27, tip - from, 6, 3, { fill: color });
    disk(tip, y + 30, 8, color);
  });
}

export async function start({ rack = null, rackOnly = false, guided = false } = {}) {
  if (row < 1 || row > 3) throw new Error('请选择列表里可见的中间三台设备之一。');
  const showGuide = guided && !rackOnly && !rack;
  await loadFonts([font(48, 700), font(30, 700, 'mono'), font(24)]);
  const title = fitLines(`哪一台是 ${target}？`, 510, { size: 50, weight: 700, rows: 1 });
  const media = rack && clipLibrary({ rack });
  window.DUR = focus + cues.tail;
  if (rack && (!Number.isInteger(rack.frames) || !Number.isFinite(rack.fps) || rack.fps <= 0 ||
      rack.frames < Math.ceil(window.DUR * rack.fps - 1e-8))) {
    throw new Error('请核对机柜原片的帧数和帧率，保留完整的亮灯与核对过程。');
  }
  window.render = async (t, frame) => {
    // 运动可以做子帧模糊，按钮状态、光源开关和原片帧固定在名义时刻。
    const time = frame?.time ?? t;
    const image = media && await media.frame('rack', time);
    stage(ink, rackOnly ? 640 : 1280);
    ctx.save();
    if (!rackOnly) { panel(t, title, time, showGuide); ctx.translate(640, 0); }
    ctx.beginPath(); ctx.rect(0, 0, 640, 720); ctx.clip();
    const push = rackOnly ? 0 : move(t, focus, 1);
    // 保留定位灯和铭牌，放大的仍是这一帧里的同一台。
    ctx.translate(320, 360); ctx.scale(1 + push, 1 + push);
    ctx.translate(-lerp(320, 265, push), -lerp(360, faceY(row), push));
    if (image) ctx.drawImage(image, 0, 0, 640, 720);
    else cabinet(time);
    ctx.restore();
    if (showGuide) guide(t, time);
  };
  await window.render(0);
}
