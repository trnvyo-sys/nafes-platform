import { h } from './ui.js';
const NS = 'http://www.w3.org/2000/svg';
const s = (t, a, ...k) => { const e = document.createElementNS(NS, t); for (const [x, v] of Object.entries(a || {})) e.setAttribute(x, v); k.flat().forEach(c => e.append(typeof c === 'string' ? document.createTextNode(c) : c)); return e; };
const col = p => p >= 80 ? '#1b8a5a' : p >= 60 ? '#c28a12' : '#b8402f';
// أعمدة أفقية: items = [{label, value(0..100)}]
export function barChart(items, w = 560) {
  const rowH = 30, lw = 170, H = items.length * rowH + 10;
  const svg = s('svg', { direction: 'ltr', style: 'direction:ltr', viewBox: `0 0 ${w} ${H}`, width: '100%', role: 'img', 'aria-label': 'رسم بياني للمهارات' });
  items.forEach((it, i) => {
    const y = i * rowH + 4, bw = (w - lw - 60) * Math.max(0, Math.min(100, it.value)) / 100;
    svg.append(s('text', { x: w - 4, y: y + 17, 'text-anchor': 'end', 'font-size': 12.5, fill: '#17323d' }, it.label));
    svg.append(s('rect', { x: 50, y: y + 5, width: w - lw - 60, height: 14, rx: 7, fill: '#e3ecee' }));
    svg.append(s('rect', { x: 50 + (w - lw - 60) - bw, y: y + 5, width: bw, height: 14, rx: 7, fill: col(it.value) }));
    svg.append(s('text', { x: 44, y: y + 17, 'text-anchor': 'end', 'font-size': 12, fill: '#17323d' }, Math.round(it.value) + '٪'));
  });
  return h('div', {}, svg);
}
// خط تطور الأداء: points = [{label, value}]
export function lineChart(points, w = 560, H = 200) {
  const svg = s('svg', { direction: 'ltr', style: 'direction:ltr', viewBox: `0 0 ${w} ${H}`, width: '100%', role: 'img', 'aria-label': 'تطور الأداء' });
  const pl = 40, pr = 16, pt = 14, pb = 34, iw = w - pl - pr, ih = H - pt - pb;
  [0, 50, 100].forEach(v => { const y = pt + ih - ih * v / 100; svg.append(s('line', { x1: pl, x2: w - pr, y1: y, y2: y, stroke: '#d7e5e8' })); svg.append(s('text', { x: pl - 6, y: y + 4, 'text-anchor': 'end', 'font-size': 11, fill: '#5d7480' }, v + '')); });
  if (!points.length) return h('div', { class: 'empty' }, 'لا توجد نتائج');
  const xs = i => points.length === 1 ? pl + iw / 2 : w - pr - iw * i / (points.length - 1);
  const ys = v => pt + ih - ih * v / 100;
  svg.append(s('polyline', { points: points.map((p, i) => `${xs(i)},${ys(p.value)}`).join(' '), fill: 'none', stroke: '#0b4f6c', 'stroke-width': 2.5 }));
  points.forEach((p, i) => { svg.append(s('circle', { cx: xs(i), cy: ys(p.value), r: 5, fill: col(p.value) })); svg.append(s('text', { x: xs(i), y: ys(p.value) - 9, 'text-anchor': 'middle', 'font-size': 11, fill: '#17323d' }, Math.round(p.value) + '٪')); svg.append(s('text', { x: xs(i), y: H - 12, 'text-anchor': 'middle', 'font-size': 10.5, fill: '#5d7480' }, p.label.slice(0, 16))); });
  return h('div', {}, svg);
}
// مقارنة قبلي/بعدي/متابعة
export function impactChart(pre, post, follow) {
  return barChart([{ label: 'قبلي', value: pre }, ...(post != null ? [{ label: 'بعدي', value: post }] : []), ...(follow != null ? [{ label: 'متابعة', value: follow }] : [])], 420);
}
