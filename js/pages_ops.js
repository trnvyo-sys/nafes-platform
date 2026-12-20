import { api, get, post, del, state } from './api.js';
import { schoolEditor } from './pages_core.js';
import { clear, copy, field, fmtDate, h, modal, showErr, table, toast } from './ui.js';

const ACT = { create: 'إنشاء', update: 'تعديل', delete: 'حذف', login: 'دخول', approve: 'اعتماد', reject: 'رفض', publish: 'نشر', teacher_approve: 'اعتماد المعلم', counselor_confirm: 'تأكيد الموجه', counselor_return: 'إعادة للتصحيح', generate: 'توليد أسئلة', backup: 'نسخة احتياطية', password_change: 'تغيير كلمة المرور', issue_sync_token: 'إصدار رمز مزامنة', late_submission: 'تسليم متأخر' };

export async function audit(c, ctx) {
  if (ctx.user.role === 'naafes_admin' && !state.schoolId) { c.append(h('h1', {}, 'سجل التدقيق'), h('div', { class: 'note' }, 'اختر مدرسة لعرض سجلها.')); return; }
  const rows = await get('/api/audit');
  const q = h('input', { placeholder: 'تصفية بالإجراء أو الكيان' }), box = h('div');
  const users = {}; try { (await get('/api/users')).forEach(u => { users[u.id] = u.full_name; }); } catch { /* ignore */ }
  const draw = () => { clear(box); const t = q.value.trim(); box.append(table(['الوقت', 'المنفّذ', 'الإجراء', 'الكيان', 'تفاصيل'], rows.filter(r => !t || (r.action + r.entity).includes(t) || (ACT[r.action] || '').includes(t)).map(r => [fmtDate(r.updated_at), users[r.actor_id] || (r.actor_id ? '—' : 'النظام'), ACT[r.action] || r.action, r.entity, h('small', { style: 'direction:ltr;display:inline-block' }, (r.detail || '').slice(0, 120))]), 'لا سجلات')); };
  q.addEventListener('input', draw);
  c.append(h('h1', {}, 'سجل التدقيق'), h('div', { class: 'note' }, 'يُسجَّل من اعتمد ومتى لكل خطوة؛ السجل للقراءة فقط.'), q, box); draw();
}

export async function backups(c, ctx) {
  const list = await get('/api/backups');
  const msg = h('div'), keys = h('input', { type: 'checkbox' });
  c.append(h('h1', {}, 'النسخ الاحتياطي والاستعادة'), msg,
    h('div', { class: 'card' }, h('p', {}, 'تُنشأ نسخة متسقة من قاعدة البيانات والملفات (الكتب والشعارات) مع بيان بالبصمات للتحقق.'),
      h('label', {}, keys, ' تضمين مفاتيح التشفير في النسخة (لا تفعل ذلك إن كانت ستُخزَّن في مكان غير آمن)'),
      h('div', { style: 'margin-top:8px' }, h('button', { class: 'btn', onclick: async () => { try { const r = await post('/api/backups', { include_keys: keys.checked }); toast(r.verified ? 'أُنشئت النسخة وتم التحقق منها' : 'أُنشئت لكن التحقق فشل', !r.verified); clear(msg).append(h('div', { class: 'note' }, r.warning)); ctx.reload(); } catch (e) { showErr(msg, e); } } }, 'إنشاء نسخة الآن'))),
    h('div', { class: 'note' }, 'الاستعادة تتم من سطر الأوامر على الخادم (scripts/restore_backup.py) حفاظًا على سلامة البيانات أثناء التشغيل؛ راجع docs/backup-restore.md.'),
    table(['النسخة', 'الحجم', 'التاريخ', ''], list.map(b => [h('span', { style: 'direction:ltr;display:inline-block' }, b.name), (b.size / 1024 / 1024).toFixed(2) + ' م.ب', fmtDate(b.created),
      h('div', { class: 'row' }, h('button', { class: 'btn ghost sm', onclick: async () => { const r = await post(`/api/backups/${b.name}/verify`); toast(r.ok ? 'النسخة سليمة' : 'النسخة بها مشاكل: ' + (r.problems || []).join('، '), !r.ok); } }, 'تحقق'), h('a', { class: 'btn ghost sm', href: `/api/backups/${b.name}/download` }, 'تنزيل'))]), 'لا نسخ بعد'));
}

export async function sync(c, ctx) {
  const st = await get('/api/sync/status');
  c.append(h('h1', {}, 'المزامنة والعمل دون إنترنت'));
  c.append(h('div', { class: 'grid g4' }, [['نوع العقدة', st.node_role === 'local' ? 'محلية' : 'مركزية'], ['تغييرات لم يؤكدها الخادم', st.node_role === 'local' ? st.pending : '—'], ['آخر مزامنة ناجحة', st.last_sync_at ? fmtDate(st.last_sync_at) : '—'], ['تعارضات محفوظة', st.conflicts]].map(([l, n]) => h('div', { class: 'card stat' }, h('div', { class: 'n', style: 'font-size:20px' }, n), h('div', { class: 'l' }, l)))));
  c.append(h('div', { class: 'note' }, st.synced_means));
  const msg = h('div');
  c.append(msg);
  if (st.node_role === 'local') {
    const url = h('input', { placeholder: 'https://server.example.sa', style: 'direction:ltr' }), tok = h('input', { type: 'password', placeholder: 'رمز المزامنة', style: 'direction:ltr' });
    c.append(h('div', { class: 'card' }, h('h3', {}, 'ربط العقدة بالخادم المركزي'), h('div', { class: 'f' }, field('عنوان الخادم', url), field('رمز المزامنة', tok), h('button', { class: 'btn', onclick: async () => { try { await post('/api/sync/configure', { central_url: url.value, token: tok.value }); toast('حُفظت الإعدادات'); ctx.reload(); } catch (e) { toast(e.message, true); } } }, 'حفظ')),
      h('div', { style: 'margin-top:10px' }, h('button', { class: 'btn tq', disabled: !st.configured, onclick: async ev => { ev.target.disabled = true; try { const r = await post('/api/sync/run'); toast(`رُفع ${r.pushed} وسُحب ${r.pulled}`); ctx.reload(); } catch (e) { toast(e.message, true); ev.target.disabled = false; } } }, 'مزامنة الآن'), st.configured ? null : h('small', {}, ' أكمل الإعداد أولًا'))));
  } else if (ctx.user.role === 'naafes_admin') {
    const schools = await get('/api/schools'), toks = await get('/api/sync/nodes');
    const ss = h('select', {}, schools.map(s => h('option', { value: s.id }, s.name || '(بلا اسم)'))), lb = h('input', { placeholder: 'وصف العقدة' });
    c.append(h('div', { class: 'card' }, h('h3', {}, 'إصدار رمز مزامنة لعقدة محلية'), h('div', { class: 'f' }, field('المدرسة', ss), field('الوصف', lb), h('button', { class: 'btn', onclick: async () => { try { const r = await post('/api/sync/nodes', { school_id: ss.value, label: lb.value }); modal('رمز المزامنة (يظهر مرة واحدة)', h('div', {}, h('h3', { style: 'direction:ltr;word-break:break-all' }, r.token), h('div', { class: 'note' }, r.note), h('button', { class: 'btn', onclick: () => copy(r.token) }, 'نسخ'))); ctx.reload(); } catch (e) { toast(e.message, true); } } }, 'إصدار'))),
      table(['الوصف', 'المدرسة', 'تاريخ الإصدار', 'الحالة', ''], toks.map(t => [t.label, (schools.find(s => s.id === t.school_id) || {}).name || '—', fmtDate(t.created), t.revoked ? h('span', { class: 'badge bad' }, 'مُلغى') : h('span', { class: 'badge ok' }, 'فعّال'), t.revoked ? '' : h('button', { class: 'btn bad sm', onclick: async () => { if (confirm('إلغاء الرمز؟ ستتوقف العقدة عن المزامنة.')) { await del('/api/sync/nodes/' + t.id); ctx.reload(); } } }, 'إلغاء')]), 'لا رموز'));
    const cf = await get('/api/sync/conflicts');
    if (cf.length) c.append(h('h3', {}, 'تعارضات التعديل (حُفظت النسخة الخاسرة للمراجعة)'), table(['الجدول', 'السجل', 'الإصدار الفائز', 'الوقت'], cf.map(x => [x.tbl, x.row_id, x.winning_version, fmtDate(x.ts)])));
  }
}

export async function settings(c, ctx) {
  c.append(h('h1', {}, 'الإعدادات والحساب'));
  const o = h('input', { type: 'password', autocomplete: 'current-password' }), n = h('input', { type: 'password', autocomplete: 'new-password' }), msg = h('div');
  c.append(h('div', { class: 'card' }, h('h3', {}, 'تغيير كلمة المرور'), msg, h('div', { class: 'f' }, field('الحالية', o), field('الجديدة (8 أحرف على الأقل مع أحرف وأرقام)', n), h('button', { class: 'btn', onclick: async () => { clear(msg); try { await post('/api/auth/change-password', { old_password: o.value, new_password: n.value }); toast('تم تغيير كلمة المرور'); o.value = n.value = ''; } catch (e) { showErr(msg, e); } } }, 'تغيير'))));
  if (ctx.user.perms.includes('school.edit') && ctx.user.role !== 'naafes_admin' && ctx.school) {
    const ed = schoolEditor(ctx.school, false);
    c.append(h('div', { class: 'card' }, h('h3', {}, 'هوية المدرسة'), h('div', { class: 'note' }, 'تنعكس هذه البيانات على الواجهة والتقارير وملفات PDF. كل الحقول اختيارية.'), ed.body, h('button', { class: 'btn', style: 'margin-top:10px', onclick: async () => { try { await ed.save(); toast('تم الحفظ'); ctx.refreshIdentity(); } catch (e) { toast(e.message, true); } } }, 'حفظ')));
  }
}
