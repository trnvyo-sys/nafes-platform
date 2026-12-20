import { api, del, get, patch, post, setSchool, state } from './api.js';
import { clear, copy, field, fmtDate, h, modal, select, showErr, table, toast, busy } from './ui.js';

const need_school = (c) => c.append(h('div', { class: 'note' }, 'اختر مدرسة من القائمة أعلى الصفحة لعرض بياناتها وإدارتها.'));

const ACT_STYLE = { exam: ['+', 'blue'], results: ['✔', 'green'], students: ['☺', 'purple'], library: ['▤', 'green'], team: ['★', 'gold'] };

export async function home(c, ctx) {
  const u = ctx.user;
  if (u.role === 'parent') return ctx.go('parent');
  const d = await get('/api/dashboard');
  const can = p => u.perms.includes(p);
  // لافتة الترحيب
  c.append(h('div', { class: 'hero' }, h('div', { class: 'hero-txt' }, h('h2', {}, 'معًا .. نحقق التميز في التعليم'), h('p', {}, 'بمنصة ذكية .. لمدرسة متميزة'),
    h('small', {}, `مرحبًا، ${u.full_name} — ${u.role_label}${state.school && state.school.name ? ' — ' + state.school.name : ''}`)), h('div', { class: 'hero-art' })));
  if (d.scope === 'platform') {
    c.append(h('div', { class: 'tiles' }, [['المدارس', d.schools, 'schools', '▦', 't-cyan', 'مساحات معزولة لكل مدرسة'], ['المستخدمون', d.users, 'users', '☺', 't-orange', 'حسابات وصلاحيات'], ['الطلاب', d.students, '', '☰', 't-blue', 'عبر كل المدارس'], ['الاختبارات', d.exams, 'exams', '✎', 't-green', 'مادة وعامة'], ['مصادر المكتبة', d.sources, 'library', '▤', 't-purple', 'كتب وموارد معتمدة']]
      .map(([l, n, r, ic, k, sub]) => tile(l, sub, ic, k, r, n))));
    c.append(h('div', { class: 'note' }, 'أنت في المنصة المركزية. اختر مدرسة من القائمة الجانبية للدخول إلى بياناتها.'));
    return;
  }
  // بطاقات الوحدات (تُعرض حسب الصلاحية)
  const T = [['إنشاء الاختبارات', 'بذكاء واحترافية', '◎', 't-cyan', 'exams', u.perms.includes('exams.subject') || can('exams.general')],
    ['إدارة الطلاب', 'بيانات دقيقة وتنظيم مثالي', '☺', 't-orange', 'people', can('students.manage') || can('students.view')],
    ['المواد التعليمية', 'مصادر موثوقة ومعتمدة', '▤', 't-blue', 'library', can('library.manage')],
    ['بنك الأسئلة', 'أسئلة موثّقة بمراجعها', '✔', 't-green', 'questions', can('questions.author')],
    ['التحليلات والتقارير', 'رؤية أعمق لنتائج أفضل', '▲', 't-purple', 'results', can('results.approve_own') || can('results.confirm') || can('results.view_all') || can('results.view_status')]];
  c.append(h('div', { class: 'tiles' }, T.filter(t => t[5]).map(t => tile(t[0], t[1], t[2], t[3], t[4]))));
  // الأقسام الثلاثة
  const acts = h('section', { class: 'panel' }, panelHead('أحدث الأنشطة', '◔'), h('div', { class: 'pbody' }));
  const ab = acts.querySelector('.pbody');
  if (d.activities.length) {
    d.activities.slice(0, 5).forEach(a => { const [ic, k] = ACT_STYLE[a.kind] || ['•', 'blue']; ab.append(h('div', { class: 'act' }, h('i', { class: 'aic ' + k }, ic), h('div', {}, h('b', {}, a.text), h('small', {}, fmtDate(a.at))))); });
    if (can('audit.view')) ab.append(h('a', { class: 'more', href: '#/audit' }, 'عرض الكل ‹'));
  } else ab.append(h('div', { class: 'empty' }, 'لا توجد أنشطة بعد'));
  const val = (x, suf = '') => x == null ? '—' : x + suf;
  const stats = h('section', { class: 'panel' }, panelHead('إحصائيات سريعة', '▥'), h('div', { class: 'pbody qs' },
    qstat('عدد الطلاب', d.students, 'q-teal', '☺'), qstat('عدد الاختبارات', d.exams, 'q-purple', '✎'),
    qstat('معدل النجاح', val(d.pass_rate, '٪'), 'q-blue', '▲', d.pass_rate == null ? 'يظهر بعد اعتماد النتائج' : null), qstat('متوسط الأداء', val(d.avg_pct, '٪'), 'q-orange', '✔', d.avg_pct == null ? 'يظهر بعد اعتماد النتائج' : null)));
  const team = h('section', { class: 'panel' }, panelHead('لوحة فريق نافس المدرسي', '★'), h('div', { class: 'pbody' }));
  const tb = team.querySelector('.pbody');
  const colors = ['green', 'blue', 'purple', 'teal', 'orange', 'orange'];
  if (can('team.view')) {
    try {
      const t = await get('/api/team');
      t.slice(0, 6).forEach((m, i) => tb.append(h('div', { class: 'tm' }, h('i', { class: 'pic ' + colors[i % colors.length] }, '☺'), h('div', {}, h('b', {}, m.title), h('small', {}, m.member_name || 'لم يُحدَّد الاسم بعد')))));
      tb.append(h('a', { class: 'more', href: '#/team' }, 'عرض جميع أعضاء الفريق ›'));
    } catch { /* ignore */ }
  }
  c.append(h('div', { class: 'panels' }, acts, stats, team));
  if (d.batches) c.append(h('h2', {}, 'حالة اعتماد النتائج'), h('div', { class: 'grid g4' }, [['قيد المراجعة', d.batches.review], ['بانتظار تأكيد الموجه', d.batches.teacher_approved], ['مكتمل الاعتماد', d.batches.complete], ['أُعيد للتصحيح', d.batches.returned]]
    .map(([l, n]) => h('div', { class: 'card stat gold' }, h('div', { class: 'n' }, n), h('div', { class: 'l' }, l)))));
}
const tile = (t, sub, ic, k, route, n) => h('a', { class: 'tile ' + k, href: route ? '#/' + route : '#/home' }, h('i', { class: 'tic' }, ic), h('div', { class: 'tt' }, h('b', {}, t), h('small', {}, sub), n != null ? h('span', { class: 'tn' }, String(n)) : null), h('span', { class: 'chev' }, '‹'));
const panelHead = (t, ic) => h('div', { class: 'phead' }, h('span', { class: 'pico' }, ic), h('b', {}, t));
const qstat = (l, v, k, ic, hint) => h('div', { class: 'qs-i ' + k }, h('i', {}, ic), h('small', {}, l), h('b', {}, String(v)), hint ? h('em', {}, hint) : null);

// ------------------------------------------------------------------ المدارس
export function schoolEditor(sc, isAdmin, onSaved) {
  const f = {
    name: h('input', { value: sc.name || '' }), edu: h('input', { value: sc.edu_admin || '' }), contact: h('input', { value: sc.contact || '' }),
    officials: h('textarea', { rows: 3 }, (sc.officials || []).join('\n')),
    plan: h('input', { value: sc.plan || '' }), max: h('input', { type: 'number', value: sc.max_users }), exp: h('input', { type: 'date', value: sc.license_expires || '' }),
    status: select([['active', 'مفعّلة'], ['suspended', 'معلّقة']], sc.status),
  };
  const logo = h('input', { type: 'file', accept: 'image/*' });
  const body = h('div', {}, h('div', { class: 'note' }, 'اسم المدرسة وإدارة التعليم والشعار وبيانات التواصل والمسؤولون اختيارية وقابلة للتعديل والحذف، وتنعكس تلقائيًا على الواجهة والتقارير وملفات PDF والمطبوعات.'),
    h('form', { class: 'f', onsubmit: e => e.preventDefault() }, field('اسم المدرسة', f.name), field('إدارة التعليم', f.edu), field('بيانات التواصل', f.contact), field('بيانات المسؤولين (سطر لكل مسؤول)', f.officials),
      isAdmin ? [field('الباقة', f.plan), field('الحد الأقصى للمستخدمين', f.max), field('انتهاء الترخيص', f.exp), field('الحالة', f.status)] : null),
    h('div', { class: 'row', style: 'margin-top:10px' }, field('شعار المدرسة', logo), h('button', { class: 'btn ghost sm', onclick: async () => { if (logo.files[0]) { const fd = new FormData(); fd.append('logo', logo.files[0]); try { await api(`/api/schools/${sc.id}/logo`, { method: 'POST', form: fd }); toast('تم رفع الشعار'); onSaved && onSaved(); } catch (e) { toast(e.message, true); } } } }, 'رفع الشعار'),
      sc.logo_path ? h('button', { class: 'btn ghost sm', onclick: async () => { await del(`/api/schools/${sc.id}/logo`); toast('حُذف الشعار'); onSaved && onSaved(); } }, 'حذف الشعار') : null));
  const save = async () => {
    const b = { name: f.name.value, edu_admin: f.edu.value, contact: f.contact.value, officials: f.officials.value.split('\n').map(x => x.trim()).filter(Boolean) };
    if (isAdmin) Object.assign(b, { plan: f.plan.value, max_users: Number(f.max.value), license_expires: f.exp.value || null, status: f.status.value });
    await patch('/api/schools/' + sc.id, b);
  };
  return { body, save };
}

export async function schools(c, ctx) {
  const list = await get('/api/schools');
  const f = Object.fromEntries(['name', 'edu', 'contact', 'pu', 'pp', 'pn', 'max'].map(k => [k, h('input', { type: k === 'pp' ? 'password' : k === 'max' ? 'number' : 'text', value: k === 'max' ? 50 : '' })]));
  const msg = h('div');
  c.append(h('h1', {}, 'المدارس والتراخيص'), msg, h('div', { class: 'card' }, h('h3', {}, 'إنشاء مدرسة جديدة (مساحة مستقلة معزولة)'),
    h('form', { class: 'f', onsubmit: async ev => { ev.preventDefault(); try { await post('/api/schools', { name: f.name.value, edu_admin: f.edu.value || null, contact: f.contact.value || null, max_users: Number(f.max.value), principal: f.pu.value ? { username: f.pu.value, password: f.pp.value, full_name: f.pn.value } : null }); toast('تم إنشاء المدرسة'); ctx.reload(); ctx.refreshIdentity(); } catch (e) { showErr(msg, e); } } },
      field('اسم المدرسة *', f.name), field('إدارة التعليم', f.edu), field('بيانات التواصل', f.contact), field('الحد الأقصى للمستخدمين', f.max),
      field('حساب المدير: اسم المستخدم', f.pu), field('كلمة مرور مؤقتة (8+ حروف وأرقام)', f.pp), field('اسم المدير', f.pn), h('button', { class: 'btn' }, 'إنشاء'))));
  c.append(h('h2', {}, 'المدارس المسجلة'), table(['المدرسة', 'الباقة', 'الحالة', 'المستخدمون', 'الطلاب', 'انتهاء الترخيص', ''], list.map(s => [s.name, s.plan, h('span', { class: 'badge ' + (s.status === 'active' ? 'ok' : 'bad') }, s.status === 'active' ? 'مفعّلة' : 'معلّقة'), `${s.users} / ${s.max_users}`, s.students, s.license_expires || '—',
    h('div', { class: 'row' }, h('button', { class: 'btn sm', onclick: () => { setSchool(s.id); ctx.refreshIdentity().then(() => ctx.go('home')); } }, 'دخول'),
      h('button', { class: 'btn ghost sm', onclick: () => { const ed = schoolEditor(s, true, () => ctx.reload()); modal('بيانات المدرسة والترخيص', ed.body, close => [h('button', { class: 'btn', onclick: async () => { try { await ed.save(); toast('تم الحفظ'); close(); ctx.reload(); ctx.refreshIdentity(); } catch (e) { toast(e.message, true); } } }, 'حفظ')]); } }, 'تعديل'))]), 'لم تُسجَّل مدارس بعد'));
}

// ------------------------------------------------------------------ المستخدمون
export async function users(c, ctx) {
  const admin = ctx.user.role === 'naafes_admin';
  const hasSchool = admin ? !!state.schoolId : true;
  const list = await get('/api/users');
  const roles = admin && !hasSchool ? [['naafes_admin', 'مسؤول نافس والتدريب']] :
    [...(admin ? [['principal', 'مدير المدرسة']] : []), ['teacher', 'المعلم'], ['counselor_primary', 'الموجه الطلابي – ابتدائي'], ['counselor_middle', 'الموجه الطلابي – متوسط'], ['parent', 'ولي الأمر']];
  const f = { u: h('input'), n: h('input'), p: h('input', { type: 'password' }), ph: h('input'), r: select(roles, roles[0][0]) };
  const msg = h('div');
  c.append(h('h1', {}, 'المستخدمون'), msg, h('div', { class: 'card' }, h('h3', {}, 'إضافة مستخدم'),
    h('form', { class: 'f', onsubmit: async ev => { ev.preventDefault(); try { const r = await post('/api/users', { username: f.u.value.trim(), full_name: f.n.value.trim(), role: f.r.value, password: f.p.value || undefined, phone: f.ph.value || undefined }); if (r.temp_password) modal('كلمة المرور المؤقتة', h('div', {}, h('p', {}, 'سلّمها للمستخدم؛ سيُطلب منه تغييرها عند أول دخول، ولن تُعرض ثانية.'), h('h2', { style: 'direction:ltr;text-align:center' }, r.temp_password))); toast('تمت الإضافة'); ctx.reload(); } catch (e) { showErr(msg, e); } } },
      field('اسم المستخدم', f.u), field('الاسم الكامل', f.n), field('الدور', f.r), field('كلمة المرور (اتركها فارغة لتوليد مؤقتة)', f.p), field('الجوال (يُخزَّن مشفّرًا)', f.ph), h('button', { class: 'btn' }, 'إضافة'))));
  c.append(h('h2', {}, 'قائمة المستخدمين'), table(['الاسم', 'اسم المستخدم', 'الدور', 'الحالة', ''], list.map(u => [u.full_name, h('bdi', { dir: 'ltr' }, u.username), u.role_label, h('span', { class: 'badge ' + (u.active ? 'ok' : 'bad') }, u.active ? 'نشط' : 'معطّل'),
    h('div', { class: 'row' }, h('button', { class: 'btn ghost sm', onclick: async () => { await patch('/api/users/' + u.id, { active: u.active ? 0 : 1 }); ctx.reload(); } }, u.active ? 'تعطيل' : 'تفعيل'),
      h('button', { class: 'btn ghost sm', onclick: async () => { try { const r = await post(`/api/users/${u.id}/reset-token`); modal('رمز استعادة الحساب', h('div', {}, h('p', {}, `صالح ${r.valid_minutes} دقيقة ولمرة واحدة. أرسله للمستخدم بوسيلة آمنة.`), h('h2', { style: 'direction:ltr;text-align:center' }, r.token), h('button', { class: 'btn', onclick: () => copy(r.token) }, 'نسخ'))); } catch (e) { toast(e.message, true); } } }, 'رمز استعادة'))])));
}

// ------------------------------------------------------------------ الفصول والطلاب
export async function people(c, ctx) {
  if (ctx.user.role === 'naafes_admin' && !state.schoolId) return need_school(c);
  const manage = ctx.user.perms.includes('students.manage');
  const [classes, students, matrix] = await Promise.all([get('/api/classes'), get('/api/students'), get('/api/matrix')]);
  const cname = Object.fromEntries(classes.map(x => [x.id, `${x.grade} – ${x.name}`]));
  c.append(h('h1', {}, 'الفصول والطلاب'));
  if (manage) {
    const grades = [...new Set(matrix.map(m => m.grade))];
    const g = select(grades, grades[0]), n = h('input');
    c.append(h('div', { class: 'card' }, h('h3', {}, 'إضافة فصل'), h('form', { class: 'f', onsubmit: async ev => { ev.preventDefault(); try { await post('/api/classes', { grade: g.value, name: n.value }); ctx.reload(); } catch (e) { toast(e.message, true); } } }, field('الصف', g), field('اسم الفصل', n), h('button', { class: 'btn' }, 'إضافة'))));
    if (classes.length) {
      const cl = select(classes.map(x => [x.id, cname[x.id]]), classes[0].id), nm = h('input'), csv = h('textarea', { rows: 4, placeholder: 'اسم طالب في كل سطر' });
      c.append(h('div', { class: 'grid g2', style: 'margin-top:14px' },
        h('div', { class: 'card' }, h('h3', {}, 'إضافة طالب'), h('form', { class: 'f', onsubmit: async ev => { ev.preventDefault(); try { await post('/api/students', { class_id: cl.value, full_name: nm.value }); ctx.reload(); } catch (e) { toast(e.message, true); } } }, field('الفصل', cl), field('الاسم', nm), h('button', { class: 'btn' }, 'إضافة'))),
        h('div', { class: 'card' }, h('h3', {}, 'استيراد قائمة أسماء'), field('الأسماء', csv), h('button', { class: 'btn tq', style: 'margin-top:8px', onclick: async () => { try { const r = await post('/api/students/import', { class_id: cl.value, csv: csv.value }); toast(`أُضيف ${r.created} طالبًا`); ctx.reload(); } catch (e) { toast(e.message, true); } } }, 'استيراد'))));
      // إسناد المعلمين وربط أولياء الأمور
      let us = [];
      try { us = await get('/api/users'); } catch { /* ليست لدى الجميع */ }
      const teachers = us.filter(x => x.role === 'teacher' && x.active), parents = us.filter(x => x.role === 'parent');
      if (teachers.length || parents.length) {
        const subs = [...new Set(matrix.map(m => m.subject))];
        const tsel = select(teachers.map(t => [t.id, t.full_name]), ''), csel = select(classes.map(x => [x.id, cname[x.id]]), ''), ssel = select(subs, subs[0]);
        const psel = select(parents.map(t => [t.id, t.full_name]), ''), stsel = select(students.map(s => [s.id, s.full_name]), '');
        c.append(h('div', { class: 'grid g2', style: 'margin-top:14px' },
          h('div', { class: 'card pet' }, h('h3', {}, 'إسناد معلم لفصل ومادة'), h('form', { class: 'f', onsubmit: async ev => { ev.preventDefault(); try { await post('/api/assignments', { teacher_id: tsel.value, class_id: csel.value, subject: ssel.value }); toast('تم الإسناد'); } catch (e) { toast(e.message, true); } } }, field('المعلم', tsel), field('الفصل', csel), field('المادة', ssel), h('button', { class: 'btn' }, 'إسناد'))),
          h('div', { class: 'card pet' }, h('h3', {}, 'ربط ولي أمر بطالب'), h('form', { class: 'f', onsubmit: async ev => { ev.preventDefault(); try { await post('/api/parents/link', { parent_id: psel.value, student_id: stsel.value }); toast('تم الربط'); } catch (e) { toast(e.message, true); } } }, field('ولي الأمر', psel), field('الطالب', stsel), h('button', { class: 'btn' }, 'ربط')))));
      }
    }
  }
  const showCodes = students.some(s => s.access_code);
  c.append(h('div', { class: 'row', style: 'margin-top:14px' }, h('h2', { style: 'margin:0' }, `الطلاب (${students.length})`), h('span', { class: 'sp' }), showCodes ? h('button', { class: 'btn ghost sm noprint', onclick: () => window.print() }, 'طباعة الرموز') : null));
  c.append(table(['الطالب', 'الفصل', ...(showCodes ? ['رمز دخول الاختبار'] : [])], students.map(s => [s.full_name, cname[s.class_id] || '—', ...(showCodes ? [h('bdi', { dir: 'ltr' }, s.access_code)] : [])]), 'لا يوجد طلاب'));
  if (showCodes) c.append(h('div', { class: 'note noprint' }, 'يستخدم الطالب هذا الرمز مع رابط الاختبار. الرمز خاص بالطالب؛ لا تنشره علنًا.'));
}

// ------------------------------------------------------------------ فريق نافس
export async function team(c, ctx) {
  if (ctx.user.role === 'naafes_admin' && !state.schoolId) return need_school(c);
  const members = await get('/api/team');
  const manage = ctx.user.perms.includes('team.manage');
  let users = [];
  if (manage) { try { users = await get('/api/users'); } catch { /* */ } }
  c.append(h('div', { class: 'row' }, h('h1', { style: 'margin:0' }, 'فريق نافس المدرسي'), h('span', { class: 'sp' }),
    h('a', { class: 'btn ghost sm', href: '/api/reports/team.pdf', target: '_blank' }, 'طباعة الكشف الرسمي (PDF)'), h('a', { class: 'btn ghost sm', href: '/api/reports/team.html', target: '_blank' }, 'عرض للطباعة')));
  c.append(h('div', { class: 'note' }, 'يظهر مدير المدرسة في مقدمة الفريق بصفته رئيس الفريق والمنسق العام. لا تُدرج أسماء افتراضية؛ يضيفها مسؤول نافس.'));
  members.forEach((m, i) => {
    const card = h('div', { class: 'card ' + (i === 0 ? 'gold' : ''), style: 'margin:10px 0' },
      h('div', { class: 'row' }, h('h3', { style: 'margin:0' }, `${i + 1}. ${m.title}`), h('span', { class: 'sp' }),
        manage ? h('button', { class: 'btn ghost sm', onclick: () => editMember(m, users, ctx) }, 'تعديل') : null, manage ? h('button', { class: 'btn sm tq', onclick: () => addTask(m, ctx) }, 'إسناد مهمة') : null),
      h('div', {}, m.member_name ? h('b', {}, m.member_name) : h('span', { style: 'color:#5d7480' }, 'لم يُحدَّد الاسم بعد'), m.stage ? ` — المرحلة: ${m.stage}` : '', m.grades ? ` — الصفوف: ${m.grades}` : '', m.subjects ? ` — المواد: ${m.subjects}` : ''),
      m.responsibilities ? h('div', { style: 'color:#5d7480' }, 'المسؤوليات: ' + m.responsibilities) : null,
      m.tasks.length ? table(['المهمة', 'تاريخ التكليف', 'الحالة'], m.tasks.map(t => [t.title, t.assigned_on,
        select([['open', 'مفتوحة'], ['in_progress', 'جارية'], ['done', 'منجزة']], t.status, { onchange: async ev => { try { await patch('/api/team/tasks/' + t.id, { status: ev.target.value }); toast('تم التحديث'); } catch (e) { toast(e.message, true); ctx.reload(); } } })])) : null);
    c.append(card);
  });
  if (manage) {
    const t = h('input'), st = h('input');
    c.append(h('div', { class: 'card', style: 'margin-top:14px' }, h('h3', {}, 'إضافة عضو/مسمى'), h('form', { class: 'f', onsubmit: async ev => { ev.preventDefault(); try { await post('/api/team/members', { title: t.value, stage: st.value || null }); ctx.reload(); } catch (e) { toast(e.message, true); } } }, field('المسمى', t), field('المرحلة', st), h('button', { class: 'btn' }, 'إضافة'))));
  }
  const hist = await get('/api/team/history');
  c.append(h('h2', {}, 'سجل التغييرات والتكليفات'), table(['الإجراء', 'التفاصيل', 'التاريخ'], hist.map(a => [a.action, (a.detail || '').slice(0, 140), fmtDate(a.updated_at)]), 'لا توجد تغييرات بعد'));
}

function editMember(m, users, ctx) {
  const f = { n: h('input', { value: m.member_name || '' }), u: select([['', '— بلا ربط —'], ...users.map(x => [x.id, `${x.full_name} (${x.role_label})`])], m.user_id || ''), st: h('input', { value: m.stage || '' }), g: h('input', { value: m.grades || '' }), s: h('input', { value: m.subjects || '' }), r: h('textarea', { rows: 3 }, m.responsibilities || '') };
  modal('تعديل: ' + m.title, h('form', { class: 'f' }, field('الاسم', f.n), field('ربط بحساب (يربط المهام بصلاحياته الفعلية)', f.u), field('المرحلة', f.st), field('الصفوف', f.g), field('المواد', f.s), field('المسؤوليات', f.r)), close => [
    h('button', { class: 'btn', onclick: async () => { try { await patch('/api/team/members/' + m.id, { member_name: f.n.value || null, user_id: f.u.value || null, stage: f.st.value || null, grades: f.g.value || null, subjects: f.s.value || null, responsibilities: f.r.value || null }); close(); ctx.reload(); } catch (e) { toast(e.message, true); } } }, 'حفظ')]);
}
function addTask(m, ctx) {
  const t = h('input'), d = h('input', { type: 'date' });
  modal('إسناد مهمة إلى: ' + m.title, h('form', { class: 'f' }, field('المهمة', t), field('تاريخ التكليف', d)), close => [
    h('button', { class: 'btn', onclick: async () => { try { await post(`/api/team/members/${m.id}/tasks`, { title: t.value, assigned_on: d.value || undefined }); close(); ctx.reload(); } catch (e) { toast(e.message, true); } } }, 'إسناد')]);
}
