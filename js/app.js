import { api, get, post, setCsrf, setSchool, state } from './api.js';
import { $, clear, field, h, modal, toast } from './ui.js';
import * as core from './pages_core.js';
import * as edu from './pages_edu.js';
import * as res from './pages_results.js';
import * as ops from './pages_ops.js';

const STAFF = ['naafes_admin', 'principal', 'teacher', 'counselor_primary', 'counselor_middle'];
const ROUTES = {
  home: { t: 'الرئيسية', i: '⌂', r: core.home },
  schools: { t: 'المدارس والتراخيص', i: '▦', r: core.schools, perm: 'platform.manage', sec: 'الإدارة' },
  users: { t: 'المستخدمون', i: '☺', r: core.users, perm: 'users.manage', sec: 'الإدارة' },
  people: { t: 'الفصول والطلاب', i: '☰', r: core.people, any: ['students.manage', 'students.view'], sec: 'الإدارة' },
  team: { t: 'فريق نافس المدرسي', i: '★', r: core.team, perm: 'team.view', sec: 'الإدارة' },
  library: { t: 'مكتبة المناهج والموارد', i: '▤', r: edu.library, perm: 'library.manage', sec: 'المحتوى والاختبارات' },
  questions: { t: 'بنك الأسئلة', i: '?', r: edu.questions, perm: 'questions.author', sec: 'المحتوى والاختبارات' },
  exams: { t: 'الاختبارات', i: '✎', r: edu.exams, any: ['exams.subject', 'exams.general'], sec: 'المحتوى والاختبارات' },
  results: { t: 'النتائج والاعتماد', i: '✔', r: res.results, any: ['results.approve_own', 'results.confirm', 'results.view_all', 'results.view_status'], sec: 'التحليل' },
  parent: { t: 'أبنائي', i: '☺', r: res.parent, perm: 'parent.view_children', sec: 'التحليل' },
  audit: { t: 'سجل التدقيق', i: '☷', r: ops.audit, perm: 'audit.view', sec: 'النظام' },
  backups: { t: 'النسخ الاحتياطي', i: '⇩', r: ops.backups, perm: 'backup.manage', sec: 'النظام' },
  sync: { t: 'المزامنة والعمل دون إنترنت', i: '⇄', r: ops.sync, roles: STAFF, sec: 'النظام' },
  settings: { t: 'الإعدادات والحساب', i: '⚙', r: ops.settings, sec: 'النظام' },
};
const root = $('#root');
let shell = null;

const can = (route) => {
  const p = new Set(state.user.perms);
  if (route.perm) return p.has(route.perm);
  if (route.any) return route.any.some(x => p.has(x));
  if (route.roles) return route.roles.includes(state.user.role);
  return true;
};

async function boot() {
  let me;
  try { me = await get('/api/me'); } catch (e) { return renderLogin(e.offline ? 'الخادم غير متاح حاليًا' : null); }
  if (!me.user) return renderLogin();
  state.user = me.user; state.school = me.school; setCsrf(me.csrf);
  if (me.user.must_change_password) return forcePasswordChange();
  renderShell();
}

function renderLogin(msg) {
  clear(root);
  const u = h('input', { id: 'u', autocomplete: 'username', required: true }), p = h('input', { id: 'p', type: 'password', autocomplete: 'current-password', required: true });
  const box = h('div', { class: 'login' }, h('div', { class: 'ksa' }, 'المملكة العربية السعودية'), h('div', { class: 'plat' }, 'منصة نافس الذكية المدرسية'),
    msg ? h('div', { class: 'err' }, msg) : null,
    h('form', { onsubmit: async ev => {
      ev.preventDefault();
      try { const r = await post('/api/auth/login', { username: u.value.trim(), password: p.value }); state.user = r.user; setCsrf(r.csrf); boot(); }
      catch (e) { box.querySelector('.msg').textContent = e.message; box.querySelector('.msg').className = 'err msg'; }
    } }, field('اسم المستخدم', u), h('div', { style: 'height:10px' }), field('كلمة المرور', p), h('div', { class: 'msg' }),
      h('button', { class: 'btn', style: 'width:100%;margin-top:12px' }, 'تسجيل الدخول')),
    h('p', { style: 'font-size:12.5px;color:#5d7480;margin-top:14px' }, 'استعادة الحساب: اطلب من مسؤول النظام أو مدير المدرسة رمز استعادة مؤقتًا.'),
    h('div', {}, h('a', { href: '#', onclick: ev => { ev.preventDefault(); resetDialog(); } }, 'لدي رمز استعادة')));
  root.append(box);
}

function resetDialog() {
  const t = h('input'), n = h('input', { type: 'password' });
  modal('استعادة الحساب', h('div', {}, field('رمز الاستعادة', t), field('كلمة المرور الجديدة (8 أحرف على الأقل، حروف وأرقام)', n)), close => [
    h('button', { class: 'btn', onclick: async () => { try { await post('/api/auth/reset', { token: t.value.trim(), new_password: n.value }); toast('تم تغيير كلمة المرور'); close(); } catch (e) { toast(e.message, true); } } }, 'تعيين')]);
}

function forcePasswordChange() {
  clear(root);
  const o = h('input', { type: 'password' }), n = h('input', { type: 'password' });
  root.append(h('div', { class: 'login' }, h('h2', {}, 'يلزم تغيير كلمة المرور المؤقتة'), field('كلمة المرور الحالية', o), field('كلمة المرور الجديدة', n),
    h('button', { class: 'btn', style: 'margin-top:12px', onclick: async () => { try { await post('/api/auth/change-password', { old_password: o.value, new_password: n.value }); toast('تم'); boot(); } catch (e) { toast(e.message, true); } } }, 'حفظ')));
}

const PRODUCT_CREDIT = 'إعداد وتصميم وتطوير : المعلم أحمد مكتلي';

function renderShell() {
  clear(root);
  const u = state.user;
  const menuBtn = h('button', { class: 'menu-btn', 'aria-label': 'القائمة', onclick: () => side.classList.toggle('open') }, '☰');
  const nav = h('nav', { class: 'nav' });
  let sec = null;
  for (const [k, r] of Object.entries(ROUTES)) {
    if (!can(r)) continue;
    if (r.sec && r.sec !== sec) { sec = r.sec; nav.append(h('div', { class: 'sec' }, sec)); }
    nav.append(h('a', { href: '#/' + k, 'data-r': k, onclick: () => side.classList.remove('open') }, h('span', { class: 'ni' }, r.i), r.t));
  }
  const schoolSel = h('select', { class: 'school-sel', onchange: ev => { setSchool(ev.target.value); loadIdentity().then(route); } });
  const userCard = h('div', { class: 'ucard' }, h('div', { class: 'av' }, (u.full_name || '؟').trim().charAt(0)),
    h('div', {}, h('small', {}, 'مرحبًا بك'), h('b', {}, u.full_name), h('em', {}, u.role_label)));
  const logout = h('button', { class: 'logout', onclick: async () => { await post('/api/auth/logout'); state.user = null; boot(); } }, h('span', {}, '⇦'), 'تسجيل الخروج');
  const side = h('aside', { class: 'side' }, userCard, u.role === 'naafes_admin' ? schoolSel : null, nav, logout);
  const eduEl = h('div', { class: 'hdr-edu' }), pill = h('div', { class: 'school-pill', hidden: true });
  const hdr = h('header', { class: 'hdr' },
    h('div', { class: 'hdr-brand' }, menuBtn, h('div', { class: 'logo-mark' }), h('div', { class: 'wm' }, h('b', {}, 'نافس'), h('small', {}, 'NAFS'))),
    h('div', { class: 'hdr-title' }, h('div', { class: 'ksa' }, 'المملكة العربية السعودية'), h('h1', {}, 'منصة نافس الذكية المدرسية'), pill),
    eduEl);
  const main = h('main', { id: 'main' });
  const foot = h('footer', { class: 'foot' });
  shell = { main, hdr, eduEl, pill, schoolSel, foot };
  root.append(h('div', { class: 'app' }, hdr, side, main, foot));
  loadIdentity().then(() => { route(); });
  loadFooter();
}

async function loadIdentity() {
  const u = state.user;
  let sc = null;
  try {
    if (u.role === 'naafes_admin') {
      const list = await get('/api/schools');
      clear(shell.schoolSel);
      shell.schoolSel.append(h('option', { value: '' }, 'المنصة المركزية (كل المدارس)'));
      list.forEach(s => shell.schoolSel.append(h('option', { value: s.id, selected: s.id === state.schoolId }, s.name)));
      if (state.schoolId && !list.find(s => s.id === state.schoolId)) setSchool('');
      sc = list.find(s => s.id === state.schoolId) || null;
    } else if (u.school_id) sc = await get('/api/schools/' + u.school_id);
  } catch { /* الهوية اختيارية */ }
  state.school = sc;
  clear(shell.eduEl);
  shell.pill.hidden = !(sc && sc.name);
  shell.pill.textContent = sc && sc.name ? sc.name : '';
  if (sc) {
    if (sc.logo_path) shell.eduEl.append(h('img', { src: '/logos/' + encodeURIComponent(sc.logo_path), alt: '' }));
    if (sc.edu_admin) shell.eduEl.append(h('span', {}, sc.edu_admin));
  }
}

async function loadFooter() {
  clear(shell.foot);
  let st = null;
  try { st = await get('/api/sync/status'); } catch { /* غير متاح */ }
  const local = st && st.node_role === 'local';
  const syncTxt = !st ? 'مزامنة تلقائية عند الاتصال بالإنترنت' : local ? (st.pending ? `مزامنة تلقائية — ${st.pending} سجل بانتظار تأكيد الخادم` : 'مزامنة تلقائية — لا سجلات معلّقة') : 'مزامنة تلقائية عند الاتصال بالإنترنت';
  const item = (ic, t) => h('span', { class: 'fi' }, h('i', {}, ic), t);
  shell.foot.append(item('⛨', 'أمن وموثوق'), item('⌁', local ? 'نسخة محلية تعمل دون إنترنت' : 'يعمل بدون إنترنت'), item('⟳', syncTxt), item('◆', 'جودة عالية وذكاء متقدم'), h('span', { class: 'sp' }), h('span', { class: 'credit' }, PRODUCT_CREDIT));
}

async function route() {
  if (!state.user || !shell) return;
  let k = (location.hash.replace(/^#\//, '') || 'home').split('?')[0];
  if (!ROUTES[k] || !can(ROUTES[k])) k = 'home';
  [...document.querySelectorAll('.nav a')].forEach(a => a.classList.toggle('on', a.dataset.r === k));
  clear(shell.main);
  const ctx = { user: state.user, school: state.school, go: r => { location.hash = '#/' + r; }, reload: route, refreshIdentity: () => loadIdentity() };
  try { await ROUTES[k].r(shell.main, ctx); }
  catch (e) { shell.main.append(h('div', { class: 'err' }, e.message)); }
}

window.addEventListener('hashchange', route);
window.addEventListener('nafes-unauth', () => { state.user = null; renderLogin('انتهت الجلسة، سجّل الدخول من جديد'); });
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
boot();
