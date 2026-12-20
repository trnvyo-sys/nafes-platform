"""المصادقة والجلسات والصلاحيات (RBAC) وعزل المدارس."""
import time
from functools import wraps

from flask import current_app, g, jsonify, request, session

from . import db as dbm
from .security import hash_password, password_problem, sha256_text, verify_password

IDLE_SECONDS = 8 * 3600
MAX_FAILS = 5
LOCK_SECONDS = 600

# الصلاحيات حسب الدور. لا توجد أي صلاحية "تعديل درجات" لأي دور؛ الدرجات تُحسب آليًا فقط.
PERMS = {
    "naafes_admin": {
        "platform.manage", "school.edit", "users.manage", "library.manage", "questions.author", "questions.review",
        "exams.subject", "exams.general", "results.view_all", "team.manage", "team.view", "audit.view",
        "backup.manage", "reports.view_all", "matrix.manage", "sync.manage", "students.manage",
    },
    "principal": {
        "school.edit", "users.manage", "team.view", "audit.view", "reports.view_approved", "students.manage", "results.view_status",
    },
    "teacher": {
        "library.manage", "questions.author", "questions.review", "exams.subject", "results.approve_own",
        "team.view", "students.view", "reports.own",
    },
    "counselor_primary": {
        "exams.general", "results.confirm", "team.view", "students.view", "reports.stage", "questions.review", "library.manage",
    },
    "counselor_middle": {
        "exams.general", "results.confirm", "team.view", "students.view", "reports.stage", "questions.review", "library.manage",
    },
    "parent": {"parent.view_children"},
    "student": set(),
}
STAFF_ROLES = {"naafes_admin", "principal", "teacher", "counselor_primary", "counselor_middle"}
COUNSELOR_STAGE = {"counselor_primary": "primary", "counselor_middle": "middle"}


def con():
    if "con" not in g:
        g.con = dbm.connect(current_app.config["DB_PATH"])
    return g.con


def repo():
    """مستودع المدرسة الحالية للمستخدم المسجل. مسؤول نافس يمرّر school_id صراحة."""
    if "repo" not in g:
        u = g.user
        sid = u["school_id"]
        if u["role"] == "naafes_admin":
            body = request.get_json(silent=True) if request.is_json else None
            sid = (request.headers.get("X-School-Id") or request.args.get("school_id")
                   or (body.get("school_id") if isinstance(body, dict) else None) or None)
            if sid and not con().execute("SELECT 1 FROM schools WHERE id=? AND deleted=0", (sid,)).fetchone():
                sid = None
        g.repo = dbm.Repo(con(), sid)
    return g.repo


def platform_repo():
    return dbm.Repo(con(), None)


def has_perm(user, perm):
    return perm in PERMS.get(user["role"], set())


def _json_error(msg, code):
    r = jsonify({"error": msg})
    r.status_code = code
    return r


def load_user():
    g.user = None
    sid = session.get("sid")
    if not sid:
        return
    c = con()
    s = c.execute("SELECT * FROM sessions WHERE id=? AND revoked=0", (sid,)).fetchone()
    if not s:
        session.clear()
        return
    if time.time() - _ts(s["last_seen"]) > IDLE_SECONDS:
        c.execute("UPDATE sessions SET revoked=1 WHERE id=?", (sid,))
        session.clear()
        return
    u = c.execute("SELECT * FROM users WHERE id=? AND deleted=0 AND active=1", (s["user_id"],)).fetchone()
    if not u:
        session.clear()
        return
    if u["school_id"]:
        sc = c.execute("SELECT status, license_expires FROM schools WHERE id=? AND deleted=0", (u["school_id"],)).fetchone()
        if not sc or sc["status"] != "active":
            session.clear()
            return
    c.execute("UPDATE sessions SET last_seen=? WHERE id=?", (str(time.time()), sid))
    g.user = dict(u)


def _ts(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def login_required(f):
    @wraps(f)
    def wrapper(*a, **kw):
        if not g.get("user"):
            return _json_error("يلزم تسجيل الدخول", 401)
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            if request.headers.get("X-CSRF-Token") != session.get("csrf"):
                return _json_error("رمز الحماية غير صالح", 403)
        return f(*a, **kw)
    return wrapper


def require(perm):
    def deco(f):
        @wraps(f)
        @login_required
        def wrapper(*a, **kw):
            if not has_perm(g.user, perm):
                repo_ = dbm.Repo(con(), g.user["school_id"])
                try:
                    repo_.audit(g.user["id"], "denied", perm, None, {"path": request.path})
                except Exception:
                    pass
                return _json_error("ليست لديك صلاحية لهذا الإجراء", 403)
            return f(*a, **kw)
        return wrapper
    return deco


def roles_required(*roles):
    def deco(f):
        @wraps(f)
        @login_required
        def wrapper(*a, **kw):
            if g.user["role"] not in roles:
                return _json_error("ليست لديك صلاحية لهذا الإجراء", 403)
            return f(*a, **kw)
        return wrapper
    return deco


def school_scoped(f):
    """يضمن وجود مدرسة محددة للطلب (للأدوار المرتبطة بمدرسة، أو مسؤول نافس عند تحديدها)."""
    @wraps(f)
    def wrapper(*a, **kw):
        if repo().school_id is None:
            return _json_error("حدّد المدرسة أولًا", 400)
        return f(*a, **kw)
    return wrapper


# ---------- تسجيل الدخول ----------
def attempt_login(username, password):
    c = con()
    now = time.time()
    fails = c.execute("SELECT COUNT(*) n FROM login_attempts WHERE username=? AND ok=0 AND ts>?",
                      (username, now - LOCK_SECONDS)).fetchone()["n"]
    if fails >= MAX_FAILS:
        return None, "تم قفل الحساب مؤقتًا بسبب محاولات فاشلة متكررة، حاول بعد 10 دقائق"
    u = c.execute("SELECT * FROM users WHERE username=? AND deleted=0 AND active=1", (username,)).fetchone()
    if not u or not verify_password(u["password_hash"], password):
        c.execute("INSERT INTO login_attempts(username,ts,ok) VALUES(?,?,0)", (username, now))
        return None, "اسم المستخدم أو كلمة المرور غير صحيحة"
    if u["school_id"]:
        sc = c.execute("SELECT status FROM schools WHERE id=? AND deleted=0", (u["school_id"],)).fetchone()
        if not sc or sc["status"] != "active":
            return None, "اشتراك المدرسة غير مفعّل"
    c.execute("DELETE FROM login_attempts WHERE username=?", (username,))
    sid = dbm.new_id()
    c.execute("INSERT INTO sessions(id,user_id,created,last_seen) VALUES(?,?,?,?)", (sid, u["id"], str(now), str(now)))
    return dict(u), sid


def public_user(u):
    return {"id": u["id"], "username": u["username"], "full_name": u["full_name"], "role": u["role"],
            "role_label": dbm.ROLES.get(u["role"]), "stage": u["stage"], "school_id": u["school_id"],
            "must_change_password": bool(u["must_change_password"]),
            "perms": sorted(PERMS.get(u["role"], set()))}


def create_user(repo_, username, password, full_name, role, stage=None, phone_enc=None, must_change=False):
    if role not in dbm.ROLES or role == "student":
        raise ValueError("دور غير صالح")
    p = password_problem(password)
    if p:
        raise ValueError(p)
    if role in COUNSELOR_STAGE:
        stage = COUNSELOR_STAGE[role]
    exists = repo_.con.execute("SELECT 1 FROM users WHERE username=? AND deleted=0", (username,)).fetchone()
    if exists:
        raise ValueError("اسم المستخدم مستخدم مسبقًا")
    if repo_.school_id is not None:
        sc = repo_.con.execute("SELECT max_users FROM schools WHERE id=?", (repo_.school_id,)).fetchone()
        n = repo_.con.execute("SELECT COUNT(*) c FROM users WHERE school_id=? AND deleted=0 AND active=1", (repo_.school_id,)).fetchone()["c"]
        if sc and n >= sc["max_users"]:
            raise ValueError("تجاوزت الحد الأقصى للمستخدمين حسب ترخيص المدرسة")
    return repo_.insert("users", {"username": username, "password_hash": hash_password(password), "full_name": full_name,
                                  "role": role, "stage": stage, "active": 1, "phone_enc": phone_enc,
                                  "must_change_password": 1 if must_change else 0})


def make_reset_token(c, user_id):
    import secrets
    tok = secrets.token_urlsafe(18)
    c.execute("INSERT INTO reset_tokens(token_hash,user_id,expires,used) VALUES(?,?,?,0)",
              (sha256_text(tok), user_id, time.time() + 3600))
    return tok


def use_reset_token(c, token, new_password):
    p = password_problem(new_password)
    if p:
        raise ValueError(p)
    row = c.execute("SELECT * FROM reset_tokens WHERE token_hash=? AND used=0 AND expires>?",
                    (sha256_text(token), time.time())).fetchone()
    if not row:
        raise ValueError("رمز الاستعادة غير صالح أو منتهي")
    u = c.execute("SELECT * FROM users WHERE id=? AND deleted=0", (row["user_id"],)).fetchone()
    if not u:
        raise ValueError("المستخدم غير موجود")
    r = dbm.Repo(c, u["school_id"])
    r.update("users", u["id"], {"password_hash": hash_password(new_password), "must_change_password": 0})
    c.execute("UPDATE reset_tokens SET used=1 WHERE token_hash=?", (row["token_hash"],))
    c.execute("UPDATE sessions SET revoked=1 WHERE user_id=?", (u["id"],))
    r.audit(u["id"], "password_reset", "users", u["id"])
