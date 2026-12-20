import { h, clear } from './ui.js';
const token = document.body.dataset.token;
const root = document.getElementById('root');
const params = new URLSearchParams(location.search);
const J = async (path, opts = {}) => {
  let r;
  try { r = await fetch(path, { credentials: 'same-origin', ...opts, headers: { 'Content-Type': 'application/json' } }); }
  catch { throw new Error('تعذر الاتصال بالخادم. تأكد من الإنترنت وحاول مرة أخرى.'); }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) { const e = new Error(d.error || 'خطأ ' + r.status); e.status = r.status; throw e; }
  return d;
};
const card = (...k) => h('div', { class: 'login', style: 'max-width:760px;margin:24px auto' }, h('div', { class: 'ksa' }, 'المملكة العربية السعودية'), h('div', { class: 'plat' }, 'منصة نافس الذكية المدرسية'), ...k);

async function main() {
  clear(root);
  let info;
  try { info = await J('/api/public/exam/' + token); } catch (e) { return root.append(card(h('div', { class: 'err' }, e.message))); }
  const code = h('input', { autocomplete: 'off', style: 'direction:ltr;text-align:center;font-size:20px;letter-spacing:2px', required: true });
  const msg = h('div');
  root.append(card(
    info.school && info.school.name ? h('div', { style: 'font-weight:700' }, info.school.name) : null,
    h('h2', {}, info.title), h('p', {}, `${info.grade}${info.subject ? ' · ' + info.subject : ''} — ${info.questions} سؤالًا${info.duration_min ? ' — المدة ' + info.duration_min + ' دقيقة' : ''}`),
    info.status !== 'published' ? h('div', { class: 'err' }, 'هذا الاختبار غير متاح حاليًا.') :
      h('form', { onsubmit: async ev => { ev.preventDefault(); clear(msg); try { start(await J(`/api/public/exam/${token}/start`, { method: 'POST', body: JSON.stringify({ code: code.value }) })); } catch (e) { msg.append(h('div', { class: 'err' }, e.message)); } } },
        h('label', {}, 'رمز الطالب الشخصي'), code, msg, h('button', { class: 'btn', style: 'width:100%;margin-top:12px' }, 'ابدأ الاختبار'))));
}

function start(d) {
  clear(root);
  const answers = {};
  const key = 'nafes_att_' + d.attempt_id;
  try { Object.assign(answers, JSON.parse(sessionStorage.getItem(key) || '{}')); } catch { /* ignore */ }
  const save = () => { try { sessionStorage.setItem(key, JSON.stringify(answers)); } catch { /* ignore */ } };
  const timer = h('div', { class: 'badge warn' });
  const msg = h('div');
  const qs = d.questions.map((q, i) => {
    const body = q.options
      ? h('div', {}, q.options.map(o => h('label', { style: 'display:block;padding:6px 8px;margin:4px 0;border:1px solid #d7e5e8;border-radius:8px;cursor:pointer' },
        h('input', { type: 'radio', name: 'q' + q.id, checked: answers[q.id] === o, onchange: () => { answers[q.id] = o; save(); } }), ' ' + o)))
      : h('input', { value: answers[q.id] || '', placeholder: 'اكتب إجابتك', oninput: ev => { answers[q.id] = ev.target.value; save(); } });
    return h('div', { class: 'q' }, h('b', {}, `${i + 1}. `), h('span', { style: 'white-space:pre-wrap' }, q.stem), h('div', { style: 'margin-top:6px' }, body));
  });
  let done = false;
  const submit = async (auto) => {
    if (done) return;
    if (!auto) { const un = d.questions.filter(q => !answers[q.id]).length; if (un && !confirm(`لم تجب عن ${un} سؤالًا. هل تريد التسليم؟`)) return; }
    done = true;
    try { finish(await J(`/api/public/attempt/${d.attempt_id}/submit`, { method: 'POST', body: JSON.stringify({ answers }) })); try { sessionStorage.removeItem(key); } catch { /* ignore */ } }
    catch (e) { done = false; clear(msg).append(h('div', { class: 'err' }, e.message + ' — إجاباتك محفوظة على هذا الجهاز؛ أعد المحاولة.')); }
  };
  root.append(card(h('div', { class: 'row' }, h('b', {}, d.student_name), h('span', { class: 'sp' }), timer), h('h2', {}, d.title), ...qs, msg, h('button', { class: 'btn', style: 'width:100%', onclick: () => submit(false) }, 'تسليم الإجابات')));
  if (d.duration_min) {
    const end = new Date(d.started_at).getTime() + d.duration_min * 60000;
    const tick = () => { const left = Math.max(0, Math.round((end - Date.now()) / 1000)); timer.textContent = `المتبقي ${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`; if (left <= 0) { clearInterval(iv); submit(true); } };
    const iv = setInterval(tick, 1000); tick();
  }
}

function finish(r) {
  clear(root);
  const parts = [h('h2', {}, 'تم تسليم إجاباتك بنجاح'), h('p', {}, 'ستظهر النتيجة لمعلمك بعد المراجعة والاعتماد.')];
  if (r.feedback) {
    parts.push(h('div', { class: 'note' }, `أجبت إجابة صحيحة عن ${r.correct} من ${r.total}. ${r.advice}`));
    r.feedback.forEach(f => parts.push(h('div', { class: 'q' }, h('span', { class: 'badge ' + (f.correct ? 'ok' : 'bad') }, f.correct ? 'صحيحة' : 'تحتاج مراجعة'),
      !f.correct ? h('div', {}, `إجابتك: ${f.your_answer || '—'} — الصحيحة: `, h('b', {}, f.correct_answer), ` (${f.error})`) : null,
      h('div', { class: 'ref' }, `من الكتاب، صفحة ${f.page_no}: ${f.excerpt}`))));
  }
  root.append(card(...parts));
}

async function planView() {
  clear(root);
  const code = h('input', { style: 'direction:ltr;text-align:center', required: true }), msg = h('div');
  root.append(card(h('h2', {}, 'خطتي العلاجية'), h('form', { onsubmit: async ev => {
    ev.preventDefault(); clear(msg);
    try { renderPlan(await J(`/api/public/plan/${params.get('plan')}?code=${encodeURIComponent(code.value)}`)); } catch (e) { msg.append(h('div', { class: 'err' }, e.message)); }
  } }, h('label', {}, 'رمز الطالب'), code, msg, h('button', { class: 'btn', style: 'margin-top:10px;width:100%' }, 'عرض الخطة'))));
}
function renderPlan(p) {
  clear(root);
  const ex = p.explanation || {};
  root.append(card(h('h2', {}, `مهارة: ${p.skill}`), h('div', { class: 'ref' }, `${p.grade} · ${p.subject} — ${p.unit} › ${p.lesson}`),
    h('h3', {}, 'الشرح من الكتاب'), ex.passages && ex.passages.length ? ex.passages.map(x => h('div', { class: 'q' }, h('div', { style: 'white-space:pre-wrap' }, x.text), h('div', { class: 'ref' }, `صفحة ${x.page_no}`))) : h('div', { class: 'note' }, ex.note || 'لا يوجد شرح مقتبس متاح.'),
    h('h3', {}, 'أمثلة محلولة'), p.examples.length ? p.examples.map(q => h('div', { class: 'q' }, h('pre', {}, q.stem), h('div', {}, 'الحل: ', h('b', {}, q.answer)), h('div', { class: 'ref' }, `صفحة ${q.page_no}`))) : h('div', { class: 'note' }, 'لا توجد أمثلة كافية في المحتوى المعتمد.'),
    p.links && p.links.training ? h('a', { class: 'btn', href: '/exam/' + p.links.training }, 'ابدأ التدريب التفاعلي') : null,
    p.links && p.links.post ? h('a', { class: 'btn gold', style: 'margin-inline-start:8px', href: '/exam/' + p.links.post }, 'الاختبار البعدي') : null));
}

if (params.get('plan')) planView(); else main();
