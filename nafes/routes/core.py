"""المسارات الأساسية: الدخول، المدارس، المستخدمون، الصفوف والطلاب، الفريق، لوحة الرئيسية."""
import csv
import io
import json
import os
import secrets

from flask import Blueprint, current_app, g, jsonify, request, session

from .. import auth, db as dbm
from ..auth import con, login_required, platform_repo, public_user, repo, require, roles_required, school_scoped
from ..security import hash_password, password_problem, share_token, student_code, temp_password, verify_password
from .. import scope

bp = Blueprint("core", __name__, url_prefix="/api")


def err(msg, code=400):
    r = jsonify({"error": msg})
    r.status_code = code
    return r


def body():
    return request.get_json(silent=True) or {}


# ------------------------------------------------------------------ الدخول
@bp.post("/auth/login")
def login():
    b = body()
    u, res = auth.attempt_login((b.get("username") or "").strip(), b.get("password") or "")
    if u is None:
        return err(res, 401)
    session.clear()
    session["sid"] = res
    session["csrf"] = secrets.token_urlsafe(24)
    session.permanent = False
    r_ = dbm.Repo(con(), u["school_id"])
    r_.audit(u["id"], "login", "users", u["id"])
    return jsonify({"user": public_user(u), "csrf": session["csrf"]})


@bp.post("/auth/logout")
@login_required
def logout():
    con().execute("UPDATE sessions SET revoked=1 WHERE id=?", (session.get("sid"),))
    session.clear()
    return jsonify({"ok": True})


@bp.get("/me")
def me():
    if not g.get("user"):
        return jsonify({"user": None})
    sc = None
    if g.user["school_id"]:
        sc = school_public(con().execute("SELECT * FROM schools WHERE id=?", (g.user["school_id"],)).fetchone())
    return jsonify({"user": public_user(g.user), "csrf": session.get("csrf"), "school": sc})


@bp.post("/auth/change-password")
@login_required
def change_password():
    b = body()
    if not verify_password(g.user["password_hash"], b.get("old_password") or ""):
        return err("كلمة المرور الحالية غير صحيحة", 400)
    p = password_problem(b.get("new_password") or "")
    if p:
        return err(p)
    r_ = dbm.Repo(con(), g.user["school_id"])
    r_.update("users", g.user["id"], {"password_hash": hash_password(b["new_password"]), "must_change_password": 0})
    r_.audit(g.user["id"], "password_change", "users", g.user["id"])
    return jsonify({"ok": True})


@bp.post("/auth/reset")
def reset_with_token():
    b = body()
    try:
        auth.use_reset_token(con(), b.get("token") or "", b.get("new_password") or "")
    except ValueError as e:
        return err(str(e))
    return jsonify({"ok": True})


@bp.post("/users/<uid>/reset-token")
@require("users.manage")
def make_reset(uid):
    u = con().execute("SELECT * FROM users WHERE id=? AND deleted=0", (uid,)).fetchone()
    if not u or (g.user["role"] != "naafes_admin" and u["school_id"] != g.user["school_id"]):
        return err("المستخدم غير موجود", 404)
    if g.user["role"] != "naafes_admin" and u["role"] in ("naafes_admin", "principal") and u["id"] != g.user["id"]:
        return err("ليست لديك صلاحية لهذا الإجراء", 403)
    tok = auth.make_reset_token(con(), uid)
    dbm.Repo(con(), u["school_id"]).audit(g.user["id"], "reset_token_issued", "users", uid)
    return jsonify({"token": tok, "valid_minutes": 60})


# ------------------------------------------------------------------ المدارس
def school_public(s):
    if not s:
        return None
    d = dict(s)
    d["officials"] = json.loads(d["officials"]) if d.get("officials") else []
    return {k: d.get(k) for k in ("id", "name", "edu_admin", "logo_path", "contact", "officials", "plan", "status", "max_users", "license_expires")}


@bp.get("/schools")
@roles_required("naafes_admin")
def list_schools():
    rows = con().execute("SELECT * FROM schools WHERE deleted=0 ORDER BY rowid").fetchall()
    out = []
    for s in rows:
        d = school_public(s)
        d["users"] = con().execute("SELECT COUNT(*) c FROM users WHERE school_id=? AND deleted=0", (s["id"],)).fetchone()["c"]
        d["students"] = con().execute("SELECT COUNT(*) c FROM students WHERE school_id=? AND deleted=0", (s["id"],)).fetchone()["c"]
        out.append(d)
    return jsonify(out)


def _seed_team(r_):
    rows = [("principal", "مدير المدرسة – رئيس فريق نافس والمنسق العام للفريق"),
            ("naafes_admin", "مسؤول نافس والتدريب"),
            ("counselor_primary", "الموجه الطلابي للمرحلة الابتدائية"),
            ("counselor_middle", "الموجه الطلابي للمرحلة المتوسطة"),
            ("training_coordinator", "منسق التدريب")]
    for i, (k, t) in enumerate(rows):
        r_.insert("team_members", {"title_key": k, "title": t, "member_name": None, "ord": i})


@bp.post("/schools")
@roles_required("naafes_admin")
def create_school():
    b = body()
    name = (b.get("name") or "").strip()
    if not name:
        return err("اسم المدرسة مطلوب")
    p = platform_repo()
    sid = dbm.new_id()
    try:
        with dbm.transaction(con()):
            p.insert("schools", {"name": name, "edu_admin": b.get("edu_admin"), "contact": b.get("contact"),
                                 "officials": json.dumps(b.get("officials") or [], ensure_ascii=False),
                                 "plan": b.get("plan") or "trial", "status": "active",
                                 "max_users": int(b.get("max_users") or 50), "license_expires": b.get("license_expires")}, row_id=sid)
            # school_id لسجل المدرسة نفسه هو معرّفها لتسهيل العزل
            con().execute("UPDATE schools SET school_id=? WHERE id=?", (sid, sid))
            r_ = dbm.Repo(con(), sid)
            _seed_team(r_)
            pr = b.get("principal")
            if pr:
                auth.create_user(r_, pr["username"], pr["password"], pr["full_name"], "principal", must_change=True)
            r_.audit(g.user["id"], "create", "schools", sid, {"name": name})
    except ValueError as e:
        return err(str(e))
    return jsonify({"id": sid}), 201


@bp.get("/schools/<sid>")
@login_required
def get_school(sid):
    if g.user["role"] != "naafes_admin" and g.user["school_id"] != sid:
        return err("غير مصرح", 403)
    s = con().execute("SELECT * FROM schools WHERE id=? AND deleted=0", (sid,)).fetchone()
    return jsonify(school_public(s)) if s else err("غير موجودة", 404)


@bp.patch("/schools/<sid>")
@require("school.edit")
def edit_school(sid):
    if g.user["role"] != "naafes_admin" and g.user["school_id"] != sid:
        return err("غير مصرح", 403)
    b = body()
    allowed = {"name", "edu_admin", "contact"}
    data = {k: b[k] for k in allowed if k in b}
    if "officials" in b:
        data["officials"] = json.dumps(b["officials"] or [], ensure_ascii=False)
    if g.user["role"] == "naafes_admin":  # التراخيص حصرًا لمسؤول نافس
        for k in ("plan", "status", "max_users", "license_expires"):
            if k in b:
                data[k] = b[k]
    if "name" in data and not (data["name"] or "").strip():
        return err("اسم المدرسة مطلوب")
    dbm.Repo(con(), sid).update("schools", sid, data) if dbm.Repo(con(), sid).get("schools", sid) else None
    dbm.Repo(con(), sid).audit(g.user["id"], "update", "schools", sid, data)
    return jsonify({"ok": True})


@bp.post("/schools/<sid>/logo")
@require("school.edit")
def upload_logo(sid):
    if g.user["role"] != "naafes_admin" and g.user["school_id"] != sid:
        return err("غير مصرح", 403)
    f = request.files.get("logo")
    if not f:
        return err("لم يتم رفع ملف")
    ext = os.path.splitext(f.filename or "")[1].lower()
    if ext not in (".png", ".jpg", ".jpeg", ".svg", ".webp"):
        return err("صيغة الشعار غير مدعومة")
    d = os.path.join(current_app.config["DATA_DIR"], "logos")
    os.makedirs(d, exist_ok=True)
    name = f"{sid}{ext}"
    f.save(os.path.join(d, name))
    dbm.Repo(con(), sid).update("schools", sid, {"logo_path": name})
    return jsonify({"logo_path": name})


@bp.delete("/schools/<sid>/logo")
@require("school.edit")
def delete_logo(sid):
    if g.user["role"] != "naafes_admin" and g.user["school_id"] != sid:
        return err("غير مصرح", 403)
    dbm.Repo(con(), sid).update("schools", sid, {"logo_path": None})
    return jsonify({"ok": True})


# ------------------------------------------------------------------ المستخدمون
def user_public(u, with_phone=False):
    d = {k: u[k] for k in ("id", "username", "full_name", "role", "stage", "active", "school_id")}
    d["role_label"] = dbm.ROLES.get(u["role"])
    if with_phone:
        d["phone"] = current_app.keys.decrypt(u["phone_enc"])
    return d


@bp.get("/users")
@require("users.manage")
def list_users():
    r_ = repo()
    rows = con().execute("SELECT * FROM users WHERE deleted=0 AND school_id IS ? ORDER BY rowid", (r_.school_id,)).fetchall()
    return jsonify([user_public(u, True) for u in rows])


@bp.post("/users")
@require("users.manage")
def add_user():
    b = body()
    r_ = repo()
    role = b.get("role")
    if role == "naafes_admin":
        if g.user["role"] != "naafes_admin" or r_.school_id is not None:
            return err("إنشاء مسؤول نافس متاح لمسؤول المنصة على مستوى المنصة فقط", 403)
    else:
        if r_.school_id is None:
            return err("حدّد المدرسة أولًا")
        if g.user["role"] == "principal" and role not in ("teacher", "counselor_primary", "counselor_middle", "parent"):
            return err("لا يمكن للمدير إنشاء هذا الدور", 403)
    password = b.get("password") or temp_password()
    try:
        uid = auth.create_user(r_, (b.get("username") or "").strip(), password, (b.get("full_name") or "").strip(), role,
                               stage=b.get("stage"), phone_enc=current_app.keys.encrypt(b.get("phone")),
                               must_change=not b.get("password"))
    except ValueError as e:
        return err(str(e))
    r_.audit(g.user["id"], "create", "users", uid, {"role": role})
    return jsonify({"id": uid, "temp_password": None if b.get("password") else password}), 201


@bp.patch("/users/<uid>")
@require("users.manage")
def edit_user(uid):
    r_ = repo()
    u = r_.get("users", uid)
    if not u:
        return err("المستخدم غير موجود", 404)
    if g.user["role"] == "principal" and u["role"] in ("naafes_admin", "principal"):
        return err("ليست لديك صلاحية لهذا الإجراء", 403)
    b = body()
    data = {}
    for k in ("full_name", "active"):
        if k in b:
            data[k] = b[k]
    if "phone" in b:
        data["phone_enc"] = current_app.keys.encrypt(b["phone"])
    r_.update("users", uid, data)
    if data.get("active") == 0 or data.get("active") is False:
        con().execute("UPDATE sessions SET revoked=1 WHERE user_id=?", (uid,))
    r_.audit(g.user["id"], "update", "users", uid, {k: v for k, v in data.items() if k != "phone_enc"})
    return jsonify({"ok": True})


# ------------------------------------------------------------------ المصفوفة (الصفوف/المواد)
@bp.get("/matrix")
@login_required
def get_matrix():
    rows = [dict(r) for r in con().execute("SELECT grade,subject,stage FROM curriculum_matrix WHERE deleted=0 ORDER BY rowid").fetchall()]
    # المعلم يرى مواده المسندة فقط، والموجه مواد مرحلته (لتجنب خيارات غير مسموحة في الواجهة)
    if g.user["role"] == "teacher":
        mine = scope.teacher_subjects(repo(), g.user)
        rows = [r for r in rows if (r["grade"], r["subject"]) in mine]
    elif g.user["role"] in auth.COUNSELOR_STAGE:
        rows = [r for r in rows if r["stage"] == auth.COUNSELOR_STAGE[g.user["role"]]]
    return jsonify(rows)


@bp.post("/matrix")
@require("matrix.manage")
def add_matrix():
    b = body()
    if not all(b.get(k) for k in ("grade", "subject", "stage")) or b["stage"] not in ("primary", "middle"):
        return err("بيانات غير مكتملة")
    p = platform_repo()
    if con().execute("SELECT 1 FROM curriculum_matrix WHERE grade=? AND subject=? AND deleted=0", (b["grade"], b["subject"])).fetchone():
        return err("موجودة مسبقًا")
    mid = p.insert("curriculum_matrix", {"grade": b["grade"], "subject": b["subject"], "stage": b["stage"]})
    p.audit(g.user["id"], "create", "curriculum_matrix", mid, b)
    return jsonify({"id": mid}), 201


def valid_pair(grade, subject):
    return con().execute("SELECT 1 FROM curriculum_matrix WHERE grade=? AND subject=? AND deleted=0", (grade, subject)).fetchone() is not None


# ------------------------------------------------------------------ الصفوف والطلاب
@bp.get("/classes")
@login_required
@school_scoped
def list_classes():
    return jsonify(scope.visible_classes(repo(), g.user))


@bp.post("/classes")
@require("students.manage")
@school_scoped
def add_class():
    b = body()
    grades = {r["grade"] for r in con().execute("SELECT grade FROM curriculum_matrix WHERE deleted=0")}
    if b.get("grade") not in grades:
        return err("الصف غير ضمن التوزيع المعتمد")
    if not (b.get("name") or "").strip():
        return err("اسم الفصل مطلوب")
    cid = repo().insert("classes", {"grade": b["grade"], "name": b["name"].strip(), "term": b.get("term")})
    repo().audit(g.user["id"], "create", "classes", cid)
    return jsonify({"id": cid}), 201


@bp.post("/assignments")
@require("students.manage")
@school_scoped
def assign_teacher():
    b = body()
    r_ = repo()
    t = r_.get("users", b.get("teacher_id") or "")
    c = r_.get("classes", b.get("class_id") or "")
    if not t or t["role"] != "teacher" or not c:
        return err("معلم أو فصل غير صالح")
    if not valid_pair(c["grade"], b.get("subject")):
        return err("المادة غير ضمن توزيع هذا الصف")
    if r_.where("teacher_assignments", "teacher_id=? AND class_id=? AND subject=?", (t["id"], c["id"], b["subject"])):
        return err("الإسناد موجود")
    aid = r_.insert("teacher_assignments", {"teacher_id": t["id"], "class_id": c["id"], "grade": c["grade"], "subject": b["subject"]})
    r_.audit(g.user["id"], "assign", "teacher_assignments", aid)
    return jsonify({"id": aid}), 201


@bp.get("/assignments")
@login_required
@school_scoped
def list_assignments():
    r_ = repo()
    if g.user["role"] == "teacher":
        return jsonify(r_.list("teacher_assignments", teacher_id=g.user["id"]))
    if g.user["role"] in ("naafes_admin", "principal"):
        return jsonify(r_.list("teacher_assignments"))
    return err("غير مصرح", 403)


def _new_code():
    for _ in range(20):
        c = student_code()
        if not con().execute("SELECT 1 FROM students WHERE access_code=?", (c,)).fetchone():
            return c
    raise RuntimeError("تعذر توليد رمز فريد")


def student_public(s, with_code):
    d = {"id": s["id"], "full_name": s["full_name"], "class_id": s["class_id"], "active": s["active"]}
    if with_code:
        d["access_code"] = s["access_code"]
    return d


@bp.get("/students")
@login_required
@school_scoped
def list_students():
    can_codes = g.user["role"] in ("naafes_admin", "principal", "teacher")
    return jsonify([student_public(s, can_codes) for s in scope.visible_students(repo(), g.user)])


@bp.post("/students")
@require("students.manage")
@school_scoped
def add_student():
    b = body()
    r_ = repo()
    if not (b.get("full_name") or "").strip():
        return err("اسم الطالب مطلوب")
    if not r_.get("classes", b.get("class_id") or ""):
        return err("الفصل غير صالح")
    sid = r_.insert("students", {"class_id": b["class_id"], "full_name": b["full_name"].strip(), "access_code": _new_code(),
                                 "student_no_enc": current_app.keys.encrypt(b.get("student_no"))})
    r_.audit(g.user["id"], "create", "students", sid)
    return jsonify({"id": sid}), 201


@bp.post("/students/import")
@require("students.manage")
@school_scoped
def import_students():
    """استيراد طلاب من نص CSV: الاسم الكامل (عمود واحد). الفصل يحدد في الطلب."""
    b = body()
    r_ = repo()
    cls = r_.get("classes", b.get("class_id") or "")
    if not cls:
        return err("الفصل غير صالح")
    names = [row[0].strip() for row in csv.reader(io.StringIO(b.get("csv") or "")) if row and row[0].strip()]
    if not names:
        return err("لا توجد أسماء")
    ids = []
    with dbm.transaction(con()):
        for n in names:
            ids.append(r_.insert("students", {"class_id": cls["id"], "full_name": n, "access_code": _new_code()}))
        r_.audit(g.user["id"], "import", "students", None, {"count": len(ids)})
    return jsonify({"created": len(ids)}), 201


@bp.post("/parents/link")
@require("students.manage")
@school_scoped
def link_parent():
    b = body()
    r_ = repo()
    p = r_.get("users", b.get("parent_id") or "")
    s = r_.get("students", b.get("student_id") or "")
    if not p or p["role"] != "parent" or not s:
        return err("ولي أمر أو طالب غير صالح")
    if r_.where("parent_students", "parent_id=? AND student_id=?", (p["id"], s["id"])):
        return err("الربط موجود")
    lid = r_.insert("parent_students", {"parent_id": p["id"], "student_id": s["id"]})
    r_.audit(g.user["id"], "link", "parent_students", lid)
    return jsonify({"id": lid}), 201


# ------------------------------------------------------------------ فريق نافس
@bp.get("/team")
@require("team.view")
@school_scoped
def team():
    r_ = repo()
    members = r_.list("team_members", order="ord, rowid")
    tasks = r_.list("team_tasks")
    users = {u["id"]: u for u in r_.list("users")}
    out = []
    for m in members:
        m = dict(m)
        m["tasks"] = [t for t in tasks if t["member_id"] == m["id"]]
        # الاسم يُملأ من الحساب المرتبط، أو يدويًا. لا تُخترع أسماء.
        if m["user_id"] in users:
            m["member_name"] = users[m["user_id"]]["full_name"]
        out.append(m)
    return jsonify(out)


@bp.post("/team/members")
@require("team.manage")
@school_scoped
def team_add():
    b = body()
    r_ = repo()
    if not (b.get("title") or "").strip():
        return err("المسمى مطلوب")
    n = r_.count("team_members")
    mid = r_.insert("team_members", {"title_key": b.get("title_key") or "member", "title": b["title"].strip(),
                                     "member_name": b.get("member_name"), "user_id": b.get("user_id"), "ord": n,
                                     "stage": b.get("stage"), "grades": b.get("grades"), "subjects": b.get("subjects"),
                                     "responsibilities": b.get("responsibilities")})
    r_.audit(g.user["id"], "create", "team_members", mid)
    return jsonify({"id": mid}), 201


@bp.patch("/team/members/<mid>")
@require("team.manage")
@school_scoped
def team_edit(mid):
    b = body()
    r_ = repo()
    before = r_.get("team_members", mid)
    if not before:
        return err("غير موجود", 404)
    data = {k: b[k] for k in ("member_name", "user_id", "title", "stage", "grades", "subjects", "responsibilities") if k in b}
    r_.update("team_members", mid, data)
    # سجل التغييرات والتكليفات السابقة
    r_.audit(g.user["id"], "team_change", "team_members", mid,
             {"before": {k: before.get(k) for k in data}, "after": data})
    return jsonify({"ok": True})


@bp.post("/team/members/<mid>/tasks")
@require("team.manage")
@school_scoped
def team_task_add(mid):
    b = body()
    r_ = repo()
    if not r_.get("team_members", mid):
        return err("غير موجود", 404)
    if not (b.get("title") or "").strip():
        return err("عنوان المهمة مطلوب")
    tid = r_.insert("team_tasks", {"member_id": mid, "title": b["title"].strip(), "assigned_on": b.get("assigned_on") or dbm.now_iso()[:10],
                                   "status": "open", "note": b.get("note")})
    r_.audit(g.user["id"], "assign_task", "team_tasks", tid)
    return jsonify({"id": tid}), 201


@bp.patch("/team/tasks/<tid>")
@require("team.view")
@school_scoped
def team_task_update(tid):
    r_ = repo()
    t = r_.get("team_tasks", tid)
    if not t:
        return err("غير موجودة", 404)
    m = r_.get("team_members", t["member_id"])
    if g.user["role"] not in ("naafes_admin",) and m["user_id"] != g.user["id"]:
        return err("لا يمكنك تعديل مهمة غيرك", 403)
    b = body()
    if b.get("status") not in ("open", "in_progress", "done"):
        return err("حالة غير صالحة")
    r_.update("team_tasks", tid, {"status": b["status"], "note": b.get("note", t["note"])})
    r_.audit(g.user["id"], "task_status", "team_tasks", tid, {"status": b["status"]})
    return jsonify({"ok": True})


@bp.get("/team/history")
@require("team.view")
@school_scoped
def team_history():
    rows = repo().where("audit_log", "entity IN ('team_members','team_tasks')", order="rowid DESC")
    return jsonify(rows[:200])


# ------------------------------------------------------------------ لوحة الرئيسية والتدقيق
@bp.get("/dashboard")
@login_required
def dashboard():
    u = g.user
    if u["role"] == "naafes_admin" and repo().school_id is None:
        c = con()
        return jsonify({"scope": "platform", "schools": c.execute("SELECT COUNT(*) n FROM schools WHERE deleted=0").fetchone()["n"],
                        "users": c.execute("SELECT COUNT(*) n FROM users WHERE deleted=0").fetchone()["n"],
                        "students": c.execute("SELECT COUNT(*) n FROM students WHERE deleted=0").fetchone()["n"],
                        "exams": c.execute("SELECT COUNT(*) n FROM exams WHERE deleted=0").fetchone()["n"],
                        "sources": c.execute("SELECT COUNT(*) n FROM sources WHERE deleted=0").fetchone()["n"]})
    if u["role"] in ("parent", "student"):
        return jsonify({"scope": u["role"]})
    r_ = repo()
    students = scope.visible_students(r_, u)
    sids = {s["id"] for s in students}
    exams = r_.list("exams")
    if u["role"] == "teacher":
        exams = [e for e in exams if e["owner_id"] == u["id"]]
    elif u["role"] in auth.COUNSELOR_STAGE:
        exams = [e for e in exams if e["kind"] == "general" or e["owner_id"] == u["id"]]
    srcs = r_.list("sources")
    qs = r_.list("questions", status="approved")
    attempts = [a for a in r_.list("attempts") if a["student_id"] in sids and a["status"] == "submitted"]
    out = {"scope": "school", "students": len(students), "exams": len(exams), "sources": len(srcs),
           "approved_questions": len(qs), "submitted_attempts": len(attempts),
           "classes": len(scope.visible_classes(r_, u))}
    if u["role"] in ("principal", "naafes_admin"):
        bs = r_.list("result_batches")
        out["batches"] = {k: sum(1 for b in bs if b["status"] == k) for k in ("review", "teacher_approved", "complete", "returned")}
    # متوسط الأداء ومعدل النجاح: من النتائج مكتملة الاعتماد فقط (قيم حقيقية، أو None إن لم توجد)
    from ..services import analysis as an
    tot, n_ok, n_all = 0.0, 0, 0
    for b in r_.where("result_batches", "status='complete'"):
        if u["role"] == "teacher" and b["teacher_id"] != u["id"]:
            continue
        if u["role"] in auth.COUNSELOR_STAGE and b["stage"] != auth.COUNSELOR_STAGE[u["role"]]:
            continue
        for st in an.class_summary(r_, b["exam_id"], b["subject"], b["class_id"])["students"]:
            if st["submitted"]:
                n_all += 1
                tot += st["pct"]
                n_ok += 1 if st["pct"] >= 50 else 0
    out["avg_pct"] = round(tot / n_all, 1) if n_all else None
    out["pass_rate"] = round(100 * n_ok / n_all, 1) if n_all else None
    acts = r_.list("activities", order="rowid DESC")[:8]
    out["activities"] = [{"text": a["text"], "kind": a["kind"], "at": a["updated_at"]} for a in acts]
    return jsonify(out)


@bp.get("/audit")
@require("audit.view")
@school_scoped
def audit_list():
    return jsonify(repo().list("audit_log", order="rowid DESC")[:500])


@bp.get("/notifications")
@login_required
@school_scoped
def my_notifications():
    r_ = repo()
    return jsonify(r_.where("notifications", "user_id=?", (g.user["id"],), order="rowid DESC")[:50])


@bp.post("/notifications/<nid>/read")
@login_required
@school_scoped
def read_notification(nid):
    r_ = repo()
    n = r_.get("notifications", nid)
    if not n or n["user_id"] != g.user["id"]:
        return err("غير موجود", 404)
    r_.update("notifications", nid, {"read": 1})
    return jsonify({"ok": True})
