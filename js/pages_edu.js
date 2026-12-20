import { api, del, get, patch, post, state } from './api.js';
import { clear, copy, field, fmtDate, h, modal, pctBar, select, showErr, statusBadge, table, toast } from './ui.js';

const need_school = (c) => c.append(h('div', { class: 'note' }, 'اختر مدرسة من القائمة أعلى الصفحة أولًا.'));
const KINDS = [['textbook', 'كتاب مدرسي'], ['edu_file', 'ملف إدارة تعليم'], ['worksheet', 'ورقة عمل'], ['presentation', 'عرض تقديمي'], ['guide', 'دليل تعليمي'], ['resource', 'مورد معتمد']];
const DIFF = { easy: 'سهل', medium: 'متوسط', hard: 'صعب' };
const QT = { mcq: 'اختيار من متعدد', truefalse: 'صح/خطأ', blank: 'أكمل الفراغ', numeric: 'إجابة رقمية' };
const SRC_STATUS = { importing: ['جارٍ الاستيراد…', 'warn'], complete: ['مكتمل', 'ok'], partial: ['جزئي – توجد صفحات فاشلة', 'bad'], failed: ['فشل', 'bad'], superseded: ['نسخة قديمة محفوظة', ''] };

export function flatSkills(tax) {
  const out = [];
  tax.forEach(u => u.lessons.forEach(l => l.skills.forEach(s => out.push({ id: s.id, label: `${u.grade} · ${u.subject} › ${u.name} › ${l.name} › ${s.name}`, grade: u.grade, subject: u.subject, lesson: l, unit: u }))));
  return out;
}

// ------------------------------------------------------------------ المكتبة
export async function library(c, ctx) {
  if (ctx.user.role === 'naafes_admin' && !state.schoolId) return need_school(c);
  const [sources, matrix, tax] = await Promise.all([get('/api/sources'), get('/api/matrix'), get('/api/taxonomy')]);
  c.append(h('h1', {}, 'مكتبة المناهج والموارد المعتمدة'));
  c.append(h('div', { class: 'note' }, 'المكتبة فارغة عند التثبيت. الكتاب المدرسي والموارد الرسمية التي تضيفها هنا هي المصدر الحصري للأسئلة والشرح والخطط العلاجية؛ لا يُؤلَّف أي محتوى من خارجها.'));
  const grades = [...new Set(matrix.map(m => m.grade))];
  const f = { t: h('input'), k: select(KINDS, 'textbook'), g: select(grades, grades[0]), s: select([], ''), term: h('input', { placeholder: 'الفصل الدراسي' }), file: h('input', { type: 'file', accept: '.pdf,.docx,.pptx,.txt' }), sup: select([['', '— مصدر جديد —'], ...sources.filter(x => x.status !== 'superseded').map(x => [x.id, `تحديث: ${x.title} (نسخة ${x.source_version})`])], '') };
  const fillSubjects = () => { clear(f.s); matrix.filter(m => m.grade === f.g.value).forEach(m => f.s.append(h('option', { value: m.subject }, m.subject))); };
  f.g.addEventListener('change', fillSubjects); fillSubjects();
  const prog = h('div'), msg = h('div');
  c.append(msg, h('div', { class: 'card' }, h('h3', {}, 'إضافة مصدر'), h('form', { class: 'f', onsubmit: async ev => {
    ev.preventDefault();
    if (!f.file.files[0]) return toast('اختر ملفًا', true);
    const fd = new FormData(); fd.append('file', f.file.files[0]);
    Object.entries({ title: f.t.value, kind: f.k.value, grade: f.g.value, subject: f.s.value, term: f.term.value, supersedes: f.sup.value }).forEach(([k, v]) => fd.append(k, v));
    try {
      const r = await api('/api/sources', { method: 'POST', form: fd });
      toast(r.report.importing ? 'بدأ الاستيراد؛ تُستخرج كل الصفحات ويُتحقق منها…' : 'تم الاستيراد');
      pollSource(r.id, prog, ctx);
    } catch (e) { showErr(msg, e); }
  } }, field('العنوان', f.t), field('النوع', f.k), field('الصف', f.g), field('المادة', f.s), field('الفصل الدراسي', f.term), field('الملف (PDF/DOCX/PPTX/TXT)', f.file), field('تحديث نسخة سابقة؟', f.sup), h('button', { class: 'btn' }, 'استيراد وفهرسة')), prog));
  c.append(h('h2', {}, 'المصادر'), table(['المصدر', 'الصف/المادة', 'النسخة', 'الصفحات', 'الحالة', ''], sources.map(s => {
    const [lbl, cls] = SRC_STATUS[s.status] || [s.status, ''];
    return [h('b', {}, s.title), `${s.grade} · ${s.subject}`, s.source_version, `${s.pages_extracted} / ${s.pages_total}`, h('span', { class: 'badge ' + cls }, lbl),
      h('div', { class: 'row' }, h('button', { class: 'btn sm', onclick: () => sourceReport(s, ctx) }, 'تقرير الاستيراد'), h('button', { class: 'btn ghost sm', onclick: () => pageViewer(s) }, 'الصفحات'), h('a', { class: 'btn ghost sm', href: `/api/sources/${s.id}/file` }, 'الأصل'))];
  }), 'لا توجد مصادر بعد. أضف الكتاب المعتمد أولًا.'));
  // البحث
  const q = h('input', { placeholder: 'ابحث في نصوص كل الصفحات المفهرسة' }), out = h('div');
  c.append(h('h2', {}, 'بحث في المحتوى'), h('div', { class: 'row' }, q, h('button', { class: 'btn', onclick: async () => { const r = await get('/api/library/search?q=' + encodeURIComponent(q.value)); clear(out); out.append(table(['المصدر', 'صفحة', 'مقتطف'], r.map(x => [(sources.find(s => s.id === x.source_id) || {}).title, x.page_no, x.snippet]), 'لا نتائج')); } }, 'بحث')), out);
  taxonomyBlock(c, tax, matrix, ctx, sources);
}

async function pollSource(id, box, ctx) {
  clear(box);
  for (let i = 0; i < 600; i++) {
    const r = await get(`/api/sources/${id}/report`);
    clear(box);
    box.append(h('div', { class: 'note' }, `معالجة الصفحات: ${r.pages_processed} / ${r.pages_total}`), pctBar(100 * r.pages_processed / Math.max(1, r.pages_total)));
    if (!r.importing) { toast(r.complete ? 'اكتمل الاستيراد: كل الصفحات مستخرجة' : 'انتهى الاستيراد مع صفحات تحتاج مراجعة', !r.complete); ctx.reload(); return; }
    await new Promise(res => setTimeout(res, 2500));
  }
}

async function sourceReport(s, ctx) {
  const r = await get(`/api/sources/${s.id}/report`);
  const body = h('div', {}, h('div', { class: 'grid g4' }, [['إجمالي الصفحات', r.pages_total], ['مستخرجة بنجاح', r.pages_ok], ['فاشلة/فارغة', r.failed_pages.length]].map(([l, n]) => h('div', { class: 'card stat' }, h('div', { class: 'n' }, n), h('div', { class: 'l' }, l)))),
    h('p', {}, r.complete ? h('span', { class: 'badge ok' }, 'الاستيراد مكتمل: جميع الصفحات مستخرجة ومفهرسة') : h('span', { class: 'badge bad' }, 'الاستيراد غير مكتمل')),
    h('p', {}, 'طرق الاستخراج: ' + Object.entries(r.methods).map(([k, v]) => `${k}: ${v}`).join('، ')),
    r.visual_review_note ? h('div', { class: 'note' }, r.visual_review_note, ` (الصفحات: ${r.ocr_pages.slice(0, 40).join('، ')}${r.ocr_pages.length > 40 ? '…' : ''})`) : null,
    r.failed_pages.length ? [h('h3', {}, 'صفحات لم يُستخرج نصها'), table(['الصفحة', 'الحالة', 'السبب'], r.failed_pages.map(p => [p.page_no, p.status, p.error]))] : null);
  modal('تقرير الاستيراد: ' + s.title, body, close => [r.failed_pages.length ? h('button', { class: 'btn gold', onclick: async () => { try { const x = await post(`/api/sources/${s.id}/reextract`); toast(`أُعيدت المعالجة: ${x.fixed} صفحة`); close(); ctx.reload(); } catch (e) { toast(e.message, true); } } }, 'إعادة محاولة الصفحات الفاشلة (OCR)') : null]);
}

async function pageViewer(s) {
  const pages = await get(`/api/sources/${s.id}/pages`);
  const sel = select(pages.map(p => [p.page_no, `صفحة ${p.page_no}${p.status !== 'ok' ? ' ⚠' : ''}`]), pages[0] && pages[0].page_no);
  const box = h('div');
  const show = async () => {
    clear(box);
    const p = await get(`/api/sources/${s.id}/pages/${sel.value}`);
    box.append(h('div', { class: 'row' }, h('span', { class: 'badge tq' }, p.method || '—'), p.confidence != null ? h('span', { class: 'badge ok' }, 'تطابق ' + Math.round(p.confidence * 100) + '٪') : null, p.status !== 'ok' ? h('span', { class: 'badge bad' }, p.error) : null),
      h('div', { class: 'grid g2' }, h('div', {}, h('h3', {}, 'النص المفهرس'), h('pre', { style: 'white-space:pre-wrap;font:inherit;background:#f7fbfb;padding:10px;border-radius:10px;max-height:60vh;overflow:auto' }, p.text || '(لا نص)')),
        s.file_path_pdf !== false ? h('div', {}, h('h3', {}, 'صورة الصفحة للمطابقة البصرية'), h('img', { src: `/api/sources/${s.id}/pages/${sel.value}/image`, style: 'max-width:100%;border:1px solid #d7e5e8;border-radius:8px', alt: 'صورة الصفحة', onerror: ev => ev.target.replaceWith(h('div', { class: 'empty' }, 'الصورة متاحة لملفات PDF فقط')) })) : null));
  };
  sel.addEventListener('change', show);
  modal('صفحات: ' + s.title, h('div', {}, h('div', { class: 'row' }, h('label', {}, 'الصفحة'), sel), box));
  if (pages.length) show();
}

function taxonomyBlock(c, tax, matrix, ctx, sources) {
  const grades = [...new Set(matrix.map(m => m.grade))];
  c.append(h('h2', {}, 'الوحدات والدروس والمهارات'));
  const g = select(grades, grades[0]), s = select([], ''), t = h('input', { placeholder: 'الفصل' }), n = h('input', { placeholder: 'اسم الوحدة' });
  const fill = () => { clear(s); matrix.filter(m => m.grade === g.value).forEach(m => s.append(h('option', { value: m.subject }, m.subject))); }; g.addEventListener('change', fill); fill();
  c.append(h('div', { class: 'card' }, h('form', { class: 'f', onsubmit: async ev => { ev.preventDefault(); try { await post('/api/units', { grade: g.value, subject: s.value, term: t.value || null, name: n.value }); ctx.reload(); } catch (e) { toast(e.message, true); } } }, field('الصف', g), field('المادة', s), field('الفصل الدراسي', t), field('الوحدة', n), h('button', { class: 'btn' }, 'إضافة وحدة'))));
  tax.forEach(u => {
    const lsrc = select([['', '— المصدر —'], ...sources.filter(x => x.status !== 'superseded' && x.grade === u.grade && x.subject === u.subject).map(x => [x.id, x.title])], '');
    const ln = h('input', { placeholder: 'اسم الدرس' }), pf = h('input', { type: 'number', min: 1, placeholder: 'من صفحة', style: 'width:100px' }), pt = h('input', { type: 'number', min: 1, placeholder: 'إلى صفحة', style: 'width:100px' });
    const card = h('div', { class: 'card pet', style: 'margin:10px 0' }, h('h3', {}, `${u.grade} · ${u.subject} — ${u.name}`),
      u.lessons.map(l => h('div', { style: 'margin:6px 0 6px 0;padding-right:10px;border-right:3px solid #14a3a1' }, h('b', {}, l.name), l.page_from ? h('small', {}, ` (صفحات ${l.page_from}–${l.page_to})`) : null, ' ',
        l.skills.map(k => h('span', { class: 'badge tq', style: 'margin:0 3px' }, k.name)), ' ',
        h('button', { class: 'btn ghost sm', onclick: () => { const nm = h('input'); modal('مهارة جديدة في: ' + l.name, field('اسم المهارة', nm), close => [h('button', { class: 'btn', onclick: async () => { try { await post('/api/skills', { lesson_id: l.id, name: nm.value }); close(); ctx.reload(); } catch (e) { toast(e.message, true); } } }, 'إضافة')]); } }, '+ مهارة'))),
      h('div', { class: 'row', style: 'margin-top:8px' }, ln, pf, pt, lsrc, h('button', { class: 'btn sm', onclick: async () => { try { await post('/api/lessons', { unit_id: u.id, name: ln.value, page_from: pf.value ? Number(pf.value) : null, page_to: pt.value ? Number(pt.value) : null, source_id: lsrc.value || null }); ctx.reload(); } catch (e) { toast(e.message, true); } } }, '+ درس')));
    c.append(card);
  });
}

// ------------------------------------------------------------------ بنك الأسئلة
export async function questions(c, ctx) {
  if (ctx.user.role === 'naafes_admin' && !state.schoolId) return need_school(c);
  const [tax, sources] = await Promise.all([get('/api/taxonomy'), get('/api/sources')]);
  const skills = flatSkills(tax), cur = sources.filter(s => s.status === 'complete' || s.status === 'partial');
  c.append(h('h1', {}, 'بنك الأسئلة المرتبط بالمصادر'));
  c.append(h('div', { class: 'note' }, 'كل سؤال يحمل: الصف والمادة والوحدة والدرس والمهارة واسم المصدر ورقم الصفحة والمقتطف الأصلي ومستوى الصعوبة. لا يُستخدم سؤال في اختبار قبل مراجعته واعتماده.'));
  if (!skills.length) { c.append(h('div', { class: 'empty' }, 'أضف وحدات ودروسًا ومهارات في «مكتبة المناهج» أولًا.')); return; }
  const sk = select(skills.map(x => [x.id, x.label]), skills[0].id), src = select([], ''), pf = h('input', { type: 'number', min: 1 }), pt = h('input', { type: 'number', min: 1 }), cnt = h('input', { placeholder: 'عدد، أو اتركه فارغًا لكل ما يتيحه المحتوى' });
  const types = { mcq: h('input', { type: 'checkbox', checked: true }), truefalse: h('input', { type: 'checkbox' }), blank: h('input', { type: 'checkbox' }) };
  const mix = { easy: h('input', { type: 'number', min: 0, max: 100, style: 'width:80px' }), medium: h('input', { type: 'number', min: 0, max: 100, style: 'width:80px' }), hard: h('input', { type: 'number', min: 0, max: 100, style: 'width:80px' }) };
  const onSkill = () => { const x = skills.find(k => k.id === sk.value); clear(src); cur.filter(s => s.grade === x.grade && s.subject === x.subject).forEach(s => src.append(h('option', { value: s.id, selected: s.id === x.lesson.source_id }, `${s.title} (نسخة ${s.source_version})`))); pf.value = x.lesson.page_from || ''; pt.value = x.lesson.page_to || ''; };
  sk.addEventListener('change', onSkill); onSkill();
  const msg = h('div');
  c.append(msg, h('div', { class: 'card' }, h('h3', {}, 'توليد مسودات أسئلة من نص المصدر (محرك محلي)'),
    h('form', { class: 'f', onsubmit: async ev => {
      ev.preventDefault();
      const m = {}; Object.entries(mix).forEach(([k, i]) => { if (i.value !== '') m[k] = Number(i.value); });
      const body = { skill_id: sk.value, source_id: src.value, page_from: Number(pf.value) || undefined, page_to: Number(pt.value) || undefined, count: cnt.value ? Number(cnt.value) : null, types: Object.keys(types).filter(k => types[k].checked) };
      if (Object.keys(m).length) body.mix = m;
      try { const r = await post('/api/questions/generate', body); toast(`أُنشئت ${r.created} مسودة`); if (r.message) clear(msg).append(h('div', { class: 'note' }, r.message)); ctx.reload(); } catch (e) { showErr(clear(msg), e); }
    } }, field('المهارة', sk), field('المصدر', src), field('من صفحة', pf), field('إلى صفحة', pt), field('العدد', cnt),
      h('div', {}, h('label', {}, 'الأنواع'), h('div', { class: 'row' }, h('label', {}, types.mcq, ' اختيار'), h('label', {}, types.truefalse, ' صح/خطأ'), h('label', {}, types.blank, ' فراغ'))),
      h('div', {}, h('label', {}, 'نسب الصعوبة % (يجب أن يكون مجموعها 100 عند استخدامها)'), h('div', { class: 'row' }, h('span', {}, 'سهل', mix.easy), h('span', {}, 'متوسط', mix.medium), h('span', {}, 'صعب', mix.hard))),
      h('button', { class: 'btn' }, 'توليد'))));
  manualForm(c, skills, cur, ctx);
  // القائمة
  const list = await get('/api/questions');
  const flt = select([['', 'كل الحالات'], ['draft', 'مسودة'], ['approved', 'معتمد'], ['rejected', 'مرفوض']], '', { onchange: () => render() });
  const fsk = select([['', 'كل المهارات'], ...skills.map(x => [x.id, x.label])], '', { onchange: () => render() });
  const box = h('div');
  const srcName = Object.fromEntries(sources.map(s => [s.id, s]));
  function render() {
    clear(box);
    const rows = list.filter(q => (!flt.value || q.status === flt.value) && (!fsk.value || q.skill_id === fsk.value));
    const drafts = rows.filter(q => q.status === 'draft');
    box.append(h('div', { class: 'row' }, h('b', {}, `${rows.length} سؤال`), h('span', { class: 'sp' }), drafts.length ? h('button', { class: 'btn tq sm', onclick: async () => { if (!confirm(`اعتماد ${drafts.length} مسودة؟ تأكد من مراجعتها مع صفحات المصدر.`)) return; for (const q of drafts) await post(`/api/questions/${q.id}/review`, { decision: 'approve' }); ctx.reload(); } }, `اعتماد كل المسودات المعروضة (${drafts.length})`) : null));
    rows.slice(0, 200).forEach(q => box.append(h('div', { class: 'q' },
      h('div', { class: 'row' }, statusBadge(q.status === 'approved' ? 'complete' : q.status === 'rejected' ? 'returned' : 'review', { draft: 'مسودة', approved: 'معتمد', rejected: 'مرفوض' }[q.status]), h('span', { class: 'badge' }, DIFF[q.difficulty]), h('span', { class: 'badge' }, QT[q.qtype]), h('span', { class: 'badge' }, q.origin === 'auto' ? 'مولَّد آليًا' : 'يدوي')),
      h('pre', {}, q.stem), q.options ? h('ol', { style: 'margin:4px 0;padding-right:20px' }, q.options.map(o => h('li', { style: o === q.answer ? 'font-weight:700;color:#1b8a5a' : '' }, o))) : h('div', {}, 'الإجابة: ', h('b', {}, q.answer)),
      h('div', { class: 'ref' }, `${q.grade} · ${q.subject} — المصدر: ${(srcName[q.source_id] || {}).title || '—'} (نسخة ${(srcName[q.source_id] || {}).source_version || '?'}) — صفحة ${q.page_no} — «${q.excerpt.slice(0, 140)}${q.excerpt.length > 140 ? '…' : ''}»`),
      h('div', { class: 'row', style: 'margin-top:6px' }, h('button', { class: 'btn ghost sm', onclick: () => pageViewer({ id: q.source_id, title: (srcName[q.source_id] || {}).title || '', file_path_pdf: true }) }, 'عرض صفحات المصدر'),
        q.status !== 'approved' ? h('button', { class: 'btn tq sm', onclick: async () => { await post(`/api/questions/${q.id}/review`, { decision: 'approve' }); ctx.reload(); } }, 'اعتماد') : null,
        q.status !== 'rejected' ? h('button', { class: 'btn ghost sm', onclick: async () => { try { await post(`/api/questions/${q.id}/review`, { decision: 'reject' }); ctx.reload(); } catch (e) { toast(e.message, true); } } }, 'رفض') : null,
        h('button', { class: 'btn bad sm', onclick: async () => { if (confirm('حذف السؤال؟')) { try { await del('/api/questions/' + q.id); ctx.reload(); } catch (e) { toast(e.message, true); } } } }, 'حذف')))));
    if (rows.length > 200) box.append(h('div', { class: 'note' }, 'عُرض أول 200 سؤال؛ استخدم المرشحات.'));
    if (!rows.length) box.append(h('div', { class: 'empty' }, 'لا توجد أسئلة'));
  }
  c.append(h('h2', {}, 'الأسئلة'), h('div', { class: 'row' }, flt, fsk), box); render();
}

function manualForm(c, skills, sources, ctx) {
  const f = { sk: select(skills.map(x => [x.id, x.label]), skills[0].id), src: select([], ''), page: h('input', { type: 'number', min: 1 }), ex: h('textarea', { rows: 2, placeholder: 'انسخ الجملة/الفقرة من صفحة الكتاب كما هي' }), qt: select(Object.entries(QT), 'mcq'), stem: h('textarea', { rows: 2 }), opts: h('textarea', { rows: 3, placeholder: 'اختيار في كل سطر' }), ans: h('input'), diff: select(Object.entries(DIFF), 'medium') };
  const on = () => { const x = skills.find(k => k.id === f.sk.value); clear(f.src); sources.filter(s => s.grade === x.grade && s.subject === x.subject).forEach(s => f.src.append(h('option', { value: s.id }, s.title))); }; f.sk.addEventListener('change', on); on();
  const det = h('details', { class: 'card gold', style: 'margin-top:14px' }, h('summary', { style: 'cursor:pointer;font-weight:700' }, 'إضافة سؤال يدويًا (يجب أن يرتبط بمقتطف من صفحة في المصدر)'),
    h('form', { class: 'f', style: 'margin-top:10px', onsubmit: async ev => { ev.preventDefault(); try { await post('/api/questions', { skill_id: f.sk.value, source_id: f.src.value, page_no: Number(f.page.value), excerpt: f.ex.value, qtype: f.qt.value, stem: f.stem.value, options: f.opts.value.split('\n').map(x => x.trim()).filter(Boolean), answer: f.ans.value, difficulty: f.diff.value }); toast('أُضيف كمسودة'); ctx.reload(); } catch (e) { toast(e.message, true); } } },
      field('المهارة', f.sk), field('المصدر', f.src), field('رقم الصفحة', f.page), field('المقتطف المرجعي', f.ex), field('نوع السؤال', f.qt), field('نص السؤال', f.stem), field('الاختيارات (للاختيار من متعدد)', f.opts), field('الإجابة الصحيحة', f.ans), field('الصعوبة', f.diff), h('button', { class: 'btn' }, 'حفظ كمسودة')));
  c.append(det);
}

// ------------------------------------------------------------------ الاختبارات
export async function exams(c, ctx) {
  if (ctx.user.role === 'naafes_admin' && !state.schoolId) return need_school(c);
  const [list, tax, classes, matrix] = await Promise.all([get('/api/exams'), get('/api/taxonomy'), get('/api/classes'), get('/api/matrix')]);
  const skills = flatSkills(tax);
  const perms = ctx.user.perms;
  c.append(h('h1', {}, 'الاختبارات'));
  const msg = h('div');
  c.append(msg);
  if (perms.includes('exams.subject') || perms.includes('exams.general')) {
    const kinds = [...(perms.includes('exams.subject') ? [['subject', 'اختبار مادة']] : []), ...(perms.includes('exams.general') ? [['general', 'اختبار عام (عدة مواد)']] : [])];
    const f = { k: select(kinds, kinds[0][0]), t: h('input'), g: select([...new Set(matrix.map(m => m.grade))], ''), s: select([], ''), cl: select([], ''), term: h('input'), dur: h('input', { type: 'number', min: 1, placeholder: 'دقائق (اختياري)' }) };
    const partsBox = h('div'), parts = [];
    const refresh = () => {
      clear(f.s); matrix.filter(m => m.grade === f.g.value).forEach(m => f.s.append(h('option', { value: m.subject }, m.subject)));
      clear(f.cl); f.cl.append(h('option', { value: '' }, 'كل فصول الصف')); classes.filter(x => x.grade === f.g.value).forEach(x => f.cl.append(h('option', { value: x.id }, x.name)));
      parts.length = 0; clear(partsBox); addPart();
    };
    function addPart() {
      const subs = f.k.value === 'subject' ? [f.s.value] : matrix.filter(m => m.grade === f.g.value).map(m => m.subject);
      const p = { sub: select(subs, subs[0]), cnt: h('input', { placeholder: 'العدد (فارغ = الكل)', style: 'width:150px' }), mode: select([['', 'بلا ترتيب خاص'], ['graded', 'متدرج'], ['easy', 'سهل فقط'], ['medium', 'متوسط فقط'], ['hard', 'صعب فقط']], ''), sk: h('div', { class: 'row' }) };
      const list_ = () => { clear(p.sk); skills.filter(x => x.grade === f.g.value && x.subject === p.sub.value).forEach(x => { const cb = h('input', { type: 'checkbox', value: x.id }); p.sk.append(h('label', { style: 'font-size:13px' }, cb, ' ' + x.lesson.name + ' › ' + x.label.split(' › ').pop())); }); };
      p.sub.addEventListener('change', list_); list_();
      parts.push(p); partsBox.append(h('div', { class: 'card', style: 'margin:8px 0' }, h('div', { class: 'row' }, field('المادة', p.sub), field('العدد', p.cnt), field('الصعوبة', p.mode)), h('div', {}, h('label', {}, 'المهارات (اترك الكل غير محدد لاستخدام كل المهارات)'), p.sk)));
    }
    f.g.addEventListener('change', refresh); f.k.addEventListener('change', refresh); f.s.addEventListener('change', refresh); refresh();
    const build = (allow) => ({ title: f.t.value, kind: f.k.value, grade: f.g.value, subject: f.k.value === 'subject' ? f.s.value : null, class_id: f.cl.value || null, term: f.term.value || null, duration_min: f.dur.value ? Number(f.dur.value) : null, allow_shortage: allow || undefined,
      parts: parts.map(p => ({ subject: p.sub.value, count: p.cnt.value ? Number(p.cnt.value) : null, mode: p.mode.value || null, skill_ids: [...p.sk.querySelectorAll('input:checked')].map(i => i.value) })) });
    const submit = async (allow) => {
      try { const r = await post('/api/exams', build(allow)); toast(`أُنشئ الاختبار (${r.questions} سؤالًا)`); ctx.reload(); }
      catch (e) {
        if (e.status === 409 && e.data && e.data.needs_confirmation) modal('المحتوى المعتمد أقل من المطلوب', h('div', {}, h('div', { class: 'note' }, e.message), table(['المادة', 'المتاح', 'المطلوب'], e.data.reports.map(r => [r.subject, r.available, r.requested ?? 'الكل']))), close => [h('button', { class: 'btn gold', onclick: () => { close(); submit(true); } }, 'متابعة بالمتاح فقط')]);
        else showErr(clear(msg), e);
      }
    };
    c.append(h('div', { class: 'card' }, h('h3', {}, 'إنشاء اختبار'), h('form', { class: 'f', onsubmit: ev => { ev.preventDefault(); submit(false); } }, field('النوع', f.k), field('العنوان', f.t), field('الصف', f.g), field('المادة (لاختبار المادة)', f.s), field('الفصل', f.cl), field('الفصل الدراسي', f.term), field('المدة', f.dur)),
      h('h3', {}, 'محتوى الاختبار'), partsBox, h('div', { class: 'row' }, f.k.value === 'general' || kinds.length > 1 ? h('button', { class: 'btn ghost sm', type: 'button', onclick: addPart }, '+ مادة/جزء آخر') : null, h('button', { class: 'btn', onclick: () => submit(false) }, 'إنشاء الاختبار')),
      h('div', { class: 'note' }, 'لا يتجاوز العدد ما يسمح به المحتوى المعتمد. تبقى نتائج كل مادة منفصلة في التقارير حتى في الاختبار العام.')));
  }
  c.append(h('h2', {}, 'اختباراتي'), table(['الاختبار', 'النوع', 'الصف/المادة', 'الأسئلة', 'الحالة', ''], list.map(e => [h('b', {}, e.title), e.kind === 'general' ? 'عام' : 'مادة', `${e.grade}${e.subject ? ' · ' + e.subject : ''}`, e.questions,
    h('span', { class: 'badge ' + ({ published: 'ok', draft: 'warn', pending_publish: 'tq', closed: '' }[e.status] || '') }, { published: 'منشور', draft: 'مسودة', pending_publish: 'بانتظار المزامنة للنشر', closed: 'مغلق' }[e.status]),
    h('div', { class: 'row' }, h('button', { class: 'btn ghost sm', onclick: () => previewExam(e) }, 'معاينة'),
      ['draft', 'closed'].includes(e.status) ? h('button', { class: 'btn tq sm', onclick: async () => { try { const r = await post(`/api/exams/${e.id}/publish`); showLink(r); ctx.reload(); } catch (er) { toast(er.message, true); } } }, 'نشر') : null,
      e.share_token ? h('button', { class: 'btn ghost sm', onclick: () => showLink({ token: e.share_token, status: e.status }) }, 'رابط الطلاب') : null,
      e.status === 'published' ? h('button', { class: 'btn ghost sm', onclick: async () => { await post(`/api/exams/${e.id}/close`); ctx.reload(); } }, 'إغلاق') : null)]), 'لا توجد اختبارات بعد'));
}

function showLink(r) {
  const url = location.origin + '/exam/' + r.token;
  modal('رابط الطلاب', h('div', {}, h('p', {}, 'يدخل الطالب الرابط ثم رمزه الشخصي (من صفحة الطلاب).'), h('h3', { style: 'direction:ltr;word-break:break-all' }, url), h('button', { class: 'btn', onclick: () => copy(url) }, 'نسخ الرابط'), h('div', { style: 'margin-top:10px' }, h('img', { src: '/api/qr?data=' + encodeURIComponent(url), alt: 'QR', width: 150, height: 150 })), r.note ? h('div', { class: 'note' }, r.note) : null));
}

async function previewExam(e) {
  const r = await get('/api/exams/' + e.id);
  modal('معاينة: ' + e.title, h('div', {}, h('div', { class: 'row' }, Object.entries(r.by_subject).map(([k, v]) => h('span', { class: 'badge tq' }, `${k}: ${v}`))), r.questions.map((q, i) => h('div', { class: 'q' }, h('pre', {}, `${i + 1}. ${q.stem}`), q.options ? h('ol', { style: 'padding-right:20px;margin:2px 0' }, q.options.map(o => h('li', { style: o === q.answer ? 'font-weight:700;color:#1b8a5a' : '' }, o))) : h('div', {}, 'الإجابة: ', h('b', {}, q.answer)), h('div', { class: 'ref' }, `${q.subject} — ${q.source_title} (نسخة ${q.source_version}) — صفحة ${q.page_no} — ${DIFF[q.difficulty]}`)))));
}
