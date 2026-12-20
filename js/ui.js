// أدوات بناء الواجهة. كل نص يُدرج عبر textContent (لا innerHTML) لمنع XSS.
export function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === false || v == null) continue;
    if (k === 'class') el.className = v;
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
    else if (k === 'value') el.value = v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const c of kids.flat(Infinity)) { if (c == null || c === false) continue; el.append(c.nodeType ? c : document.createTextNode(String(c))); }
  return el;
}
export const $ = (s, r = document) => r.querySelector(s);
export function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); return el; }
export function toast(msg, bad) { const t = h('div', { class: 'toast' + (bad ? ' bad' : '') }, msg); document.body.append(t); setTimeout(() => t.remove(), 4200); }
export function showErr(container, e) { container.prepend(h('div', { class: 'err' }, e.message || String(e))); }
export function modal(title, content, actions) {
  const onKey = ev => { if (ev.key === 'Escape') close(); };
  const close = () => { document.removeEventListener('keydown', onKey); window.removeEventListener('hashchange', close); bg.remove(); };
  const bg = h('div', { class: 'modal-bg', onclick: ev => { if (ev.target === bg) close(); } },
    h('div', { class: 'modal' }, h('div', { class: 'row' }, h('h2', { style: 'margin:0' }, title), h('span', { class: 'sp' }), h('button', { class: 'btn ghost sm', onclick: close }, 'إغلاق')),
      h('div', { style: 'margin-top:12px' }, content), actions ? h('div', { class: 'row', style: 'margin-top:14px' }, actions(close)) : null));
  document.addEventListener('keydown', onKey); window.addEventListener('hashchange', close); document.body.append(bg); return close;
}
export function table(headers, rows, empty) {
  if (!rows.length) return h('div', { class: 'empty' }, empty || 'لا توجد بيانات');
  return h('div', { class: 'tw' }, h('table', {}, h('thead', {}, h('tr', {}, headers.map(x => h('th', {}, x)))),
    h('tbody', {}, rows.map(r => h('tr', {}, r.map(c => h('td', {}, c)))))));
}
export function field(label, input) { return h('div', {}, h('label', {}, label), input); }
export function select(options, value, attrs) {
  return h('select', attrs || {}, options.map(o => { const [v, t] = Array.isArray(o) ? o : [o, o]; return h('option', { value: v, selected: v === value }, t); }));
}
export function pctBar(p) { const c = p >= 80 ? '#1b8a5a' : p >= 60 ? '#c28a12' : '#b8402f'; return h('div', { class: 'bar' }, h('i', { style: `width:${Math.max(0, Math.min(100, p))}%;background:${c}` })); }
export function levelBadge(l) { return h('span', { class: 'badge ' + (l === 'متقن' ? 'ok' : l === 'قريب من الإتقان' ? 'warn' : 'bad') }, l); }
export function statusBadge(s, label) { return h('span', { class: 'badge ' + ({ complete: 'ok', teacher_approved: 'tq', review: 'warn', returned: 'bad' }[s] || '') }, label || s); }
export const ltr = t => h('bdi', { dir: 'ltr' }, t);
export function fmtDate(iso) { if (!iso) return '—'; try { return new Date(iso).toLocaleString('ar-SA-u-nu-latn', { dateStyle: 'medium', timeStyle: 'short' }); } catch { return iso; } }
export async function busy(btn, fn) { btn.disabled = true; try { return await fn(); } finally { btn.disabled = false; } }
export function copy(text) { navigator.clipboard && navigator.clipboard.writeText(text).then(() => toast('تم النسخ')); }
