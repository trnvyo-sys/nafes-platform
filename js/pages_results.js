import { get, post, state } from './api.js';
import { clear, copy, fmtDate, h, levelBadge, modal, pctBar, statusBadge, table, toast, ltr } from './ui.js';
import { barChart, impactChart, lineChart } from './charts.js';

const ACTION = { teacher_approve: 'اعتماد المعلم', counselor_confirm: 'تأكيد الموجه', counselor_return: 'إعادة للتصحيح' };
const links = (base, fmts = [['pdf', 'PDF'], ['xlsx', 'Excel'], ['png', 'صورة'], ['html', 'طباعة']]) =>
  h('div', { class: 'row' }, fmts.map(([f, l]) => h('a', { class: 'btn ghost sm', href: `${base}.${f}`, target: '_blank', rel: 'noopener' }, l)));

export async function results(c, ctx) {
  const role = ctx.user.role;
  if (role === 'naafes_admin' && !state.schoolId) {
    c.append(h('h1', {}, 'النتائج المعتمدة في المنصة الأم'), h('div', { class: 'note' }, 'تُعرض هنا النتائج مكتملة الاعتماد فقط (اعتماد المعلم ثم تأكيد الموجه) عبر كل المدارس. اختر مدرسة لرؤية تفاصيل دفعاتها.'));
    const r = await get('/api/central/results');
    c.append(table(['المدرسة', 'الاختبار', 'الصف', 'المادة', 'عدد المسلّمين', 'المتوسط', 'تاريخ التأكيد'], r.map(x => [x.school, x.exam, x.grade, x.subject, x.submitted, x.average == null ? '—' : x.average + '٪', fmtDate(x.confirmed_at)]), 'لا توجد نتائج مكتملة الاعتماد بعد'));
    return;
  }
  c.append(h('h1', {}, 'النتائج ودورة الاعتماد'));
  c.append(h('div', { class: 'note' }, 'المسار: المعلم يراجع ويعتمد ← الموجه الطلابي يؤكد ← تصبح النتائج معتمدة في منصة نافس الأم. الإعادة للتصحيح تُسقط الاعتماد. المدير وولي الأمر لا يرون الدرجات إلا بعد اكتمال الاعتماد.'));
  if (role === 'principal') {
    const url = location.origin + '/#/results';
    c.append(h('div', { class: 'card gold row', style: 'align-items:center' }, h('img', { src: '/api/qr?data=' + encodeURIComponent(url), alt: 'رمز QR', width: 120, height: 120, style: 'border-radius:10px;border:1px solid #d7e5e8' }),
      h('div', { class: 'sp' }, h('h3', { style: 'margin:0' }, 'بوابة المدير — رابط ورمز QR'), h('div', { style: 'direction:ltr;text-align:right;word-break:break-all' }, url),
        h('small', {}, 'الرمز والرابط يفتحان صفحة الدخول فقط؛ لا يمنحان صلاحية دون تسجيل دخول المدير والتحقق من هويته.'), h('div', {}, h('button', { class: 'btn ghost sm', onclick: () => copy(url) }, 'نسخ الرابط')))));
  }
  const list = await get('/api/batches');
  c.append(h('div', { class: 'row' }, ['review', 'teacher_approved', 'complete', 'returned'].map(s => { const n = list.filter(b => b.status === s).length; return h('div', { class: 'card stat', style: 'min-width:150px' }, h('div', { class: 'n' }, n), statusBadge(s, { review: 'قيد المراجعة', teacher_approved: 'بانتظار تأكيد الموجه', complete: 'مكتمل الاعتماد', returned: 'أُعيد للتصحيح' }[s])); })));
  c.append(table(['الاختبار', 'المادة', 'الفصل', 'المعلم', 'الحالة', ''], list.map(b => [h('b', {}, b.exam), b.subject, b.class || '—', b.teacher || '—', statusBadge(b.status, b.status_label), h('button', { class: 'btn sm', onclick: () => batchDetail(b, ctx) }, 'فتح')]), 'لا توجد نتائج بعد. تظهر بعد تسليم الطلاب لاختباراتهم.'));
}

async function batchDetail(b, ctx) {
  const role = ctx.user.role;
  const d = await get('/api/batches/' + b.id);
  const s = d.summary;
  const box = h('div');
  box.append(h('div', { class: 'row' }, statusBadge(d.status, d.status_label), d.returned_note ? h('span', { class: 'badge bad' }, 'سبب الإعادة: ' + d.returned_note) : null));
  if (!s) box.append(h('div', { class: 'note' }, 'الدرجات تظهر للمدير بعد اكتمال الاعتماد فقط.'));
  else {
    box.append(h('div', { class: 'grid g4' }, [['المسلّمون', `${s.submitted} / ${s.total_students}`], ['المتوسط', s.average == null ? '—' : s.average + '٪']].map(([l, n]) => h('div', { class: 'card stat' }, h('div', { class: 'n' }, n), h('div', { class: 'l' }, l)))));
    if (s.skills.length) box.append(h('h3', {}, 'مستوى الإتقان لكل مهارة'), barChart(s.skills.map(k => ({ label: k.skill, value: k.pct }))));
    box.append(h('h3', {}, 'ترتيب الطلاب'), table(['الترتيب', 'الطالب', 'الدرجة', 'التقدير', ''], s.students.map(r => r.submitted
      ? [r.rank, r.name, ltr(`${r.correct}/${r.total} (${r.pct}٪)`), h('b', {}, r.grade), role === 'principal' || role.startsWith('counselor') ? '' : h('button', { class: 'btn ghost sm', onclick: () => studentProfile(r.student_id, r.name, ctx) }, 'ملف الطالب')]
      : ['—', r.name, 'لم يسلّم', '—', ''])));
    box.append(h('h3', {}, 'التقارير'), links(`/api/reports/batch/${b.id}`));
  }
  const audit = await get(`/api/batches/${b.id}/audit`);
  box.append(h('h3', {}, 'سجل الاعتماد'), table(['الإجراء', 'بواسطة', 'الوقت'], audit.map(a => [ACTION[a.action] || a.action, a.by || '—', fmtDate(a.at)]), 'لا إجراءات بعد'));
  modal(`${b.exam} — ${b.subject}${b.class ? ' — ' + b.class : ''}`, box, close => {
    const act = (path, body, msg) => async () => { try { await post(`/api/batches/${b.id}/${path}`, body); toast(msg); close(); ctx.reload(); } catch (e) { toast(e.message, true); } };
    const out = [];
    if (role === 'teacher' && ['review', 'returned'].includes(d.status)) out.push(h('button', { class: 'btn tq', onclick: act('approve', {}, 'اعتُمدت النتائج وأُحيلت للموجه') }, 'اعتماد النتائج وإحالتها للموجه'));
    if (role.startsWith('counselor') && d.status === 'teacher_approved') out.push(h('button', { class: 'btn tq', onclick: act('confirm', {}, 'تم التأكيد وأصبحت النتائج معتمدة') }, 'تأكيد النتائج'));
    if (role.startsWith('counselor') && ['teacher_approved', 'complete'].includes(d.status)) out.push(h('button', { class: 'btn bad', onclick: () => { const n = prompt('سبب الإعادة للتصحيح:'); if (n) act('return', { note: n }, 'أُعيدت للمعلم')(); } }, 'إعادة للتصحيح'));
    return out;
  });
}

export async function studentProfile(sid, name, ctx) {
  const p = await get(`/api/students/${sid}/profile`);
  const box = h('div');
  const tl = p.timeline;
  box.append(h('h3', {}, 'تطور الأداء'), lineChart(tl.map(t => ({ label: t.subject + ' ' + (t.exam || ''), value: t.pct }))));
  box.append(table(['الاختبار', 'المادة', 'الدرجة', 'التقدير', 'الاعتماد'], tl.map(t => [t.exam, t.subject, t.pct + '٪', t.grade, t.approval]), 'لا نتائج'));
  Object.entries(p.subjects).forEach(([sub, d]) => {
    box.append(h('h3', {}, 'المهارات — ' + sub), barChart(d.skills.map(k => ({ label: k.skill, value: k.pct }))));
    box.append(h('div', {}, h('b', {}, 'متقنة: '), d.mastered.join('، ') || '—'), h('div', {}, h('b', {}, 'تحتاج دعمًا: '), d.needs_support.join('، ') || '—'));
    const pats = p.error_patterns[sub]; if (pats) box.append(h('div', { class: 'row' }, h('b', {}, 'أنماط الأخطاء:'), Object.entries(pats).map(([k, v]) => h('span', { class: 'badge warn' }, `${k}: ${v}`))));
  });
  if (p.wrong_questions.length) box.append(h('h3', {}, 'الأسئلة الخاطئة'), p.wrong_questions.map(w => h('div', { class: 'q' }, h('pre', {}, w.question), h('div', {}, `إجابته: ${w.given || '—'} | الصحيحة: `, h('b', {}, w.correct), ` — ${w.pattern_label}`), h('div', { class: 'ref' }, `${w.subject} — ${w.skill || ''} — صفحة ${w.page_no}`))));
  if (p.plans.length) {
    box.append(h('h3', {}, 'الخطط العلاجية وقياس الأثر'));
    p.plans.forEach(pl => box.append(h('div', { class: 'card' }, h('b', {}, pl.skill), ' ', h('span', { class: 'badge tq' }, pl.status), impactChart(pl.pre_pct, pl.post_pct, pl.followup_pct),
      pl.improvement_points != null ? h('div', {}, `التحسن: ${pl.improvement_points} نقطة مئوية`) : h('div', { class: 'note' }, 'بانتظار الاختبار البعدي'), pl.recommendation ? h('div', { class: 'note' }, pl.recommendation) : null,
      ctx && ctx.user.role !== 'parent' ? h('div', {}, links(`/api/reports/plan/${pl.id}`, [['pdf', 'PDF'], ['html', 'طباعة']]), h('button', { class: 'btn ghost sm', style: 'margin-top:6px', onclick: () => copy(`${location.origin}/exam/plan?plan=${pl.id}`) }, 'نسخ رابط الخطة للطالب (يدخل برمزه)')) : null)));
  }
  box.append(h('h3', {}, 'التقرير'), links(`/api/reports/student/${sid}`, [['pdf', 'PDF'], ['png', 'صورة'], ['html', 'طباعة']]));
  modal('ملف الطالب: ' + name, box);
}

// ---------------------------------------------------------------- ولي الأمر
export async function parent(c, ctx) {
  c.append(h('h1', {}, 'أبنائي'), h('div', { class: 'note' }, 'تعرض هذه البوابة نتائج أبنائك المرتبطين بحسابك فقط، وبعد اكتمال اعتماد النتائج. لا يمكن تعديل الدرجات من هنا.'));
  const [kids, notes] = await Promise.all([get('/api/students'), get('/api/notifications')]);
  if (!kids.length) c.append(h('div', { class: 'empty' }, 'لا يوجد أبناء مرتبطون بحسابك. تواصل مع المدرسة.'));
  for (const k of kids) {
    const p = await get(`/api/students/${k.id}/profile`);
    const card = h('div', { class: 'card pet' }, h('h2', {}, k.full_name));
    if (!p.timeline.length) card.append(h('div', { class: 'empty' }, 'لم تصدر نتائج معتمدة بعد.'));
    Object.entries(p.subjects).forEach(([sub, d]) => card.append(h('h3', {}, sub), barChart(d.skills.map(x => ({ label: x.skill, value: x.pct }))),
      h('div', {}, h('b', {}, 'نقاط القوة: '), d.mastered.join('، ') || '—'), h('div', {}, h('b', {}, 'مهارات تحتاج دعمًا: '), d.needs_support.join('، ') || '—')));
    if (p.timeline.length) card.append(table(['الاختبار', 'المادة', 'الدرجة', 'التقدير'], p.timeline.map(t => [t.exam, t.subject, t.pct + '٪', h('b', {}, t.grade)])));
    const plans = await get('/api/plans?student_id=' + k.id);
    if (plans.length) card.append(h('h3', {}, 'الخطط العلاجية وتقدم التدريب'), table(['المهارة', 'الحالة', 'قبلي', 'بعدي', 'متابعة', 'التحسن'], plans.map(x => [x.skill, x.status, x.impact.pre_pct + '٪', x.impact.post_pct == null ? '—' : x.impact.post_pct + '٪', x.impact.followup_pct == null ? '—' : x.impact.followup_pct + '٪', x.impact.improvement_points == null ? '—' : x.impact.improvement_points + ' نقطة'])),
      h('div', { class: 'note' }, 'نشاط منزلي مقترح: راجع مع ابنك الشرح والأمثلة في الخطة العلاجية ثم شجّعه على إكمال التدريب عبر الرابط الذي تزوده به المدرسة.'));
    card.append(links(`/api/reports/student/${k.id}`, [['pdf', 'تقرير PDF'], ['html', 'طباعة']]));
    c.append(card);
  }
  c.append(h('h2', {}, 'الإشعارات'), notes.length ? notes.map(n => h('div', { class: 'q' }, n.text, h('div', { class: 'ref' }, fmtDate(n.updated_at)))) : h('div', { class: 'empty' }, 'لا إشعارات'));
}
