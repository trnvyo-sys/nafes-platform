let csrf = null;
export const state = { user: null, school: null, schoolId: localStorage.getItem('school_id') || '' };
export function setCsrf(t) { csrf = t; }
export function setSchool(id) { state.schoolId = id || ''; if (id) localStorage.setItem('school_id', id); else localStorage.removeItem('school_id'); }
export async function api(path, { method = 'GET', body, form } = {}) {
  const headers = {};
  if (csrf) headers['X-CSRF-Token'] = csrf;
  if (state.schoolId && state.user && state.user.role === 'naafes_admin') headers['X-School-Id'] = state.schoolId;
  let payload;
  if (form) payload = form; else if (body !== undefined) { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body); }
  let res;
  try { res = await fetch(path, { method, headers, body: payload, credentials: 'same-origin' }); }
  catch (e) { const err = new Error('تعذر الاتصال بالخادم'); err.offline = true; throw err; }
  const ct = res.headers.get('content-type') || '';
  const data = ct.includes('json') ? await res.json() : null;
  if (!res.ok) {
    if (res.status === 401 && state.user) window.dispatchEvent(new Event('nafes-unauth'));
    const err = new Error((data && data.error) || `خطأ ${res.status}`); err.status = res.status; err.data = data; throw err;
  }
  return data;
}
export const get = p => api(p);
export const post = (p, body) => api(p, { method: 'POST', body: body || {} });
export const patch = (p, body) => api(p, { method: 'PATCH', body });
export const del = p => api(p, { method: 'DELETE' });
