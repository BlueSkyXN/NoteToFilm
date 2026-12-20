// 同位对照。输入按展示精度给出，差值用同一精度的整数相减。
import { ease, seg } from './motion.js';
import { ctx, DW, DH, base, text, fitLines, faded, measure } from './kit.js';

const paper = '#F7F4EB', ink = '#113E3D', accent = '#C44425', muted = '#4D6562';

export function comparison({ title, source, unit, decimals = 0, a, b }, beats) {
  if (!Number.isInteger(decimals) || decimals < 0 || decimals > 100) {
    throw new Error('请把 decimals 设为可用于 toFixed 的小数位数（0 到 100）。');
  }
  const scale = 10 ** decimals;
  const read = ({ value, label }) => {
    if (value == null || (typeof value === 'string' && !value.trim())) return null;
    const n = Math.round(value * scale);
    if (!Number.isFinite(value) || !Number.isSafeInteger(n) || Math.abs(value * scale - n) > 1e-6) {
      throw new Error(`${label}请填与 decimals 精度一致的数字，缺测用 null。`);
    }
    return n;
  };
  const A = read(a), B = read(b);
  if (A != null && B != null && !Number.isSafeInteger(B - A)) {
    throw new Error('差值超过安全整数范围，请换算单位或降低展示精度。');
  }
  const number = n => (n / scale).toFixed(decimals);
  const pad = DW * .085, width = DW - 2 * pad;
  const lo = Math.min(0, A ?? 0, B ?? 0);
  const hi = Math.max(unit === '%' ? 100 * scale : 0, A ?? 0, B ?? 0);
  const x = n => pad + width * (n - lo) / (hi - lo || 1);
  const tall = DH > DW;
  const min = Math.ceil(DH * .025);
  const heading = fitLines(title, width, { size: tall ? 58 : 52, min, weight: 700 });
  const credit = fitLines(source, width, { size: tall ? 34 : 26, min, rows: 1, weight: 500 });
  const line = A == null || B == null ? '' : A === B ? '两者相同'
    : `相差 ${number(Math.abs(B - A))}${unit === '%' ? ' 个百分点' : unit}`;
  const note = fitLines(line, width, { size: 40, min, weight: 700, rows: 1 });
  const rows = [[a, A, ink, beats.first], [b, B, accent, beats.second]].map(([item, n, color, at]) => {
    const format = current => current == null ? (item.missing || '无数据') : number(Math.round(current)) + unit;
    const valueSize = fitLines(format(n), width * .57, { size: 42, min, weight: 700, rows: 1 }).size;
    const room = width - measure(format(n), valueSize, 700) - 36;
    const label = fitLines(item.label, room, { size: tall ? 36 : 32, min, weight: 500 });
    return { n, color, at, format, valueSize, label };
  });
  const barH = tall ? 70 : 52, rowY = i => DH * (.40 + i * .24);
  const gap = Math.max(beats.gap, Math.max(beats.first, beats.second) + .8);

  return t => {
    base(paper);
    text(source, pad, DH * .09, credit.size, { color: muted });
    heading.lines.forEach((s, i) => text(s, pad, DH * .19 + i * heading.size * 1.15,
      heading.size, { weight: 700, color: ink, alpha: ease.outCubic(seg(t, beats.title, beats.title + .4)) }));
    rows.forEach(({ n, color, at, format, valueSize, label }, i) => {
      const y = rowY(i), { lines, size } = label;
      faded(seg(t, beats.baseline, beats.baseline + .35), () => {
        lines.forEach((s, j) => text(s, pad, y - 20 - (lines.length - j - 1) * size * 1.15, size, { color: ink }));
        if (n == null) return; // 只有实测为零时才显示空刻度。
        ctx.fillStyle = '#E2E5DA';
        ctx.fillRect(pad, y, width, barH);
        ctx.fillStyle = muted;
        ctx.fillRect(x(0) - 1, y - 5, 2, barH + 10);
      });
      if (t < at) return;
      // 画面只做一次缓动。长度用未取整的值，读数按指定精度显示。
      const shown = n == null ? null : n * ease.inOutCubic(seg(t, at, at + .8));
      if (shown != null) {
        ctx.fillStyle = color;
        ctx.fillRect(x(0), y, x(shown) - x(0), barH);
      }
      text(format(shown), DW - pad, y - 18, valueSize,
        { weight: 700, color, align: 'right', alpha: seg(t, at, at + .18) });
    });
    if (!line) return;
    // 两柱都停稳再揭晓差距。无论哪边大，括线都落在两个终点之间。
    faded(seg(t, gap, Math.max(beats.hold, gap + .4)), () => {
      if (A !== B) {
        const y = rowY(1) + barH + 15;
        ctx.beginPath(); ctx.moveTo(x(A), y); ctx.lineTo(x(A), y + 10);
        ctx.lineTo(x(B), y + 10); ctx.lineTo(x(B), y);
        ctx.strokeStyle = accent; ctx.lineWidth = 3; ctx.stroke();
      }
      text(line, DW - pad, DH * .87, note.size, { color: ink, align: 'right', weight: 700 });
    });
  };
}
