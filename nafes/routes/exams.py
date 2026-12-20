"""إنشاء الاختبارات ونشرها، وواجهة الطالب العامة (رابط + رمز الطالب)."""
import json
import time

from flask import Blueprint, current_app, g, jsonify, request

from .. import db as dbm, scope
from ..auth import COUNSELOR_STAGE, con, has_perm, login_required, repo, require, school_scoped
from ..services import analysis, examsvc, remediation
from ..services.textutil import fold
from ..share import make_token
from .core import body, err, valid_pair
from .library import pair_ok, q_public

bp = Blueprint("exams", __name__, url_prefix="/api")


def exam_public(e):
    return {k: e.get(k) for k in ("id", "title", "kind", "grade", "term", "subject", "status", "phase", "class_id", "duration_min",
                                  "share_token", "published_at", "owner_id", "plan_id")}


def exam_visible(r_, user, e):
    if user["role"] == "naafes_admin":
        return True
    if user["role"] == "teacher":
        return e["owner_id"] == user["id"]
    if user["role"] in COUNSELOR_STAGE:
        return e["kind"] == "general" and scope.stage_of_grade(r_.con, e["grade"]) == COUNSELOR_STAGE[user["role"]] or e["owner_id"] == user["id"]
    return False


def _parts_from_body(b, kind, subject):
    parts = b.get("parts")
    if not parts:
        parts = [{"subject": subject, **{k: b.get(k) for k in ("skill_ids", "lesson_ids", "unit_ids", "count", "mix", "mode")}}]
    for p in parts:
        if kind == "subject":
            p["subject"] = subject
    return parts


@bp.get("/exams")
@login_required
@school_scoped
def list_exams():
    r_ = repo()
    if g.user["role"] in ("parent", "student", "principal"):
        return err("غير مصرح", 403)
    rows = [exam_public(e) for e in r_.list("exams", order="rowid DESC") if exam_visible(r_, g.user, e) and e["phase"] == "pre"]
    for e in rows:
        e["questions"] = r_.count("exam_questions", exam_id=e["id"])
    return jsonify(rows)


@bp.post("/exams")
@login_required
@school_scoped
def create_exam():
    b = body()
    r_ = repo()
    kind = b.get("kind") or "subject"
    need = "exams.subject" if kind == "subject" else "exams.general"
    if kind not in ("subject", "general") or not has_perm(g.user, need):
        return err("ليست لديك صلاحية لإنشاء هذا النوع من الاختبارات", 403)
    grade, subject = b.get("grade"), b.get("subject")
    title = (b.get("title") or "").strip()
    if not title or not grade:
        return err("العنوان والصف مطلوبان")
    cls = None
    if b.get("class_id"):
        cls = r_.get("classes", b["class_id"])
        if not cls or cls["grade"] != grade:
            return err("الفصل غير صالح لهذا الصف")
    if kind == "subject":
        if not valid_pair(grade, subject):
            return err("المادة غير ضمن توزيع هذا الصف")
        if not pair_ok(r_, g.user, grade, subject):
            return err("لا يمكنك إنشاء اختبار إلا لمادتك المسندة إليك", 403)
        if g.user["role"] == "teacher" and cls and not any(a["class_id"] == cls["id"] and a["subject"] == subject for a in scope.teacher_assignments(r_, g.user["id"])):
            return err("هذا الفصل غير مسند إليك في هذه المادة", 403)
    else:
        st = scope.stage_of_grade(con(), grade)
        if not st:
            return err("الصف غير ضمن التوزيع المعتمد")
        if g.user["role"] in COUNSELOR_STAGE and COUNSELOR_STAGE[g.user["role"]] != st:
            return err("هذا الصف خارج مرحلة اختصاصك", 403)
    parts = _parts_from_body(b, kind, subject)
    chosen, reports = [], []
    try:
        if b.get("question_ids"):
            for qid in b["question_ids"]:
                q = r_.get("questions", qid)
                if not q or q["status"] != "approved" or q["grade"] != grade or (kind == "subject" and q["subject"] != subject):
                    return err("سؤال غير صالح أو غير معتمد ضمن الاختبار")
                chosen.append(q)
        else:
            for p in parts:
                if not valid_pair(grade, p.get("subject")):
                    return err(f"المادة «{p.get('subject')}» غير ضمن توزيع الصف")
                if kind == "general" and not pair_ok(r_, g.user, grade, p["subject"]):
                    return err("مادة خارج صلاحيتك", 403)
                qs, rep = examsvc.pick(r_, {"grade": grade, "subject": p["subject"], "skill_ids": p.get("skill_ids"),
                                            "lesson_ids": p.get("lesson_ids"), "unit_ids": p.get("unit_ids")},
                                       None if p.get("count") in (None, "", "all") else int(p["count"]), p.get("mix"), p.get("mode"))
                rep["subject"] = p["subject"]
                reports.append(rep)
                chosen += qs
    except ValueError as e:
        return err(str(e))
    if not chosen:
        return err("لا توجد أسئلة معتمدة تطابق الاختيار. اعتمد أسئلة من بنك الأسئلة أولًا.")
    short = [x for x in reports if x["shortage"]]
    if short and not b.get("allow_shortage"):
        return jsonify({"error": "عدد الأسئلة المعتمدة المتاحة أقل من المطلوب؛ لم تُختلق أسئلة إضافية. وافق على المتاح أو عدّل الاختيار.",
                        "reports": reports, "needs_confirmation": True}), 409
    # لا تكرار لسؤال داخل اختبار واحد
    seen, uniq = set(), []
    for q in chosen:
        if q["id"] not in seen:
            seen.add(q["id"])
            uniq.append(q)
    sources = {s["id"]: s for s in r_.list("sources")}
    with dbm.transaction(con()):
        eid = r_.insert("exams", {"title": title, "kind": kind, "grade": grade, "term": b.get("term"),
                                  "subject": subject if kind == "subject" else None, "owner_id": g.user["id"], "status": "draft",
                                  "phase": "pre", "duration_min": b.get("duration_min"), "class_id": b.get("class_id")})
        for i, q in enumerate(uniq):
            src = sources[q["source_id"]]
            r_.insert("exam_questions", {"exam_id": eid, "question_id": q["id"], "subject": q["subject"], "ord": i,
                                         "source_id": src["id"], "source_version": src["source_version"]})
        r_.audit(g.user["id"], "create", "exams", eid, {"questions": len(uniq)})
    return jsonify({"id": eid, "questions": len(uniq), "reports": reports}), 201


def _exam_or_404(r_, eid):
    e = r_.get("exams", eid)
    if not e or not exam_visible(r_, g.user, e):
        return None
    return e


@bp.get("/exams/<eid>")
@login_required
@school_scoped
def preview_exam(eid):
    r_ = repo()
    e = _exam_or_404(r_, eid)
    if not e:
        return err("غير موجود", 404)
    sources = {s["id"]: s for s in r_.list("sources")}
    out = []
    for eq in r_.where("exam_questions", "exam_id=?", (eid,), order="ord"):
        q = r_.get("questions", eq["question_id"])
        d = q_public(q)
        d["source_title"] = sources[eq["source_id"]]["title"]
        d["source_version"] = eq["source_version"]
        out.append(d)
    return jsonify({"exam": exam_public(e), "questions": out,
                    "by_subject": {s: sum(1 for q in out if q["subject"] == s) for s in {q["subject"] for q in out}}})


@bp.post("/exams/<eid>/publish")
@login_required
@school_scoped
def publish_exam(eid):
    r_ = repo()
    e = _exam_or_404(r_, eid)
    if not e:
        return err("غير موجود", 404)
    if e["status"] not in ("draft", "closed"):
        return err("الاختبار منشور بالفعل")
    eqs = r_.where("exam_questions", "exam_id=?", (eid,))
    if not eqs or any((r_.get("questions", x["question_id"]) or {}).get("status") != "approved" for x in eqs):
        return err("لا يمكن النشر: يجب أن تكون جميع الأسئلة معتمدة")
    online = current_app.config["NODE_ROLE"] == "central"
    token = e["share_token"] or make_token()
    r_.update("exams", eid, {"status": "published" if online else "pending_publish", "share_token": token, "published_at": dbm.now_iso()})
    r_.audit(g.user["id"], "publish", "exams", eid)
    r_.activity(g.user["id"], "exam", f"نشر الاختبار «{e['title']}»")
    return jsonify({"status": "published" if online else "pending_publish", "token": token, "path": f"/exam/{token}",
                    "note": None if online else "النسخة المحلية: يُنشر الرابط فعليًا عند المزامنة مع الخادم المركزي المتصل بالإنترنت."})


@bp.post("/exams/<eid>/close")
@login_required
@school_scoped
def close_exam(eid):
    r_ = repo()
    e = _exam_or_404(r_, eid)
    if not e:
        return err("غير موجود", 404)
    r_.update("exams", eid, {"status": "closed"})
    r_.audit(g.user["id"], "close", "exams", eid)
    return jsonify({"ok": True})


# ================================================================== واجهة الطالب العامة
def _throttle(kind):
    ip = request.headers.get("X-Forwarded-For", request.remote_addr or "?").split(",")[0].strip()
    key = f"{kind}:{ip}"
    c = con()
    n = c.execute("SELECT COUNT(*) n FROM login_attempts WHERE username=? AND ok=0 AND ts>?", (key, time.time() - 600)).fetchone()["n"]
    return key, n >= 15


def _public_exam(token):
    row = con().execute("SELECT * FROM exams WHERE share_token=? AND deleted=0", (token,)).fetchone()
    if not row:
        return None, None
    return dbm.Repo(con(), row["school_id"]), dict(row)


def _eligible(r_, e, st):
    if e["plan_id"]:
        p = r_.get("remediation_plans", e["plan_id"])
        return bool(p) and p["student_id"] == st["id"]
    if e["class_id"]:
        return st["class_id"] == e["class_id"]
    cls = r_.get("classes", st["class_id"]) if st["class_id"] else None
    return bool(cls) and cls["grade"] == e["grade"]


@bp.get("/public/exam/<token>")
def public_exam_info(token):
    r_, e = _public_exam(token)
    if not e:
        return err("الرابط غير صالح", 404)
    school = r_.con.execute("SELECT name, edu_admin, logo_path FROM schools WHERE id=?", (e["school_id"],)).fetchone()
    return jsonify({"title": e["title"], "subject": e["subject"], "grade": e["grade"], "status": e["status"], "phase": e["phase"],
                    "duration_min": e["duration_min"], "questions": r_.count("exam_questions", exam_id=e["id"]),
                    "school": dict(school) if school else None})


def _questions_for_student(r_, eid):
    out = []
    for eq in r_.where("exam_questions", "exam_id=?", (eid,), order="ord"):
        q = r_.get("questions", eq["question_id"])
        out.append({"id": q["id"], "stem": q["stem"], "qtype": q["qtype"], "options": json.loads(q["options"]) if q["options"] else None,
                    "subject": eq["subject"]})
    return out


@bp.post("/public/exam/<token>/start")
def public_start(token):
    if current_app.config["NODE_ROLE"] != "central":
        return err("استقبال إجابات الطلاب يتطلب الخادم المركزي المتصل بالإنترنت", 503)
    r_, e = _public_exam(token)
    if not e:
        return err("الرابط غير صالح", 404)
    key, blocked = _throttle("code")
    if blocked:
        return err("محاولات كثيرة، حاول لاحقًا", 429)
    if e["status"] != "published":
        return err("هذا الاختبار غير متاح حاليًا", 403)
    code = ((request.get_json(silent=True) or {}).get("code") or "").strip().upper()
    st = con().execute("SELECT * FROM students WHERE access_code=? AND school_id=? AND deleted=0 AND active=1", (code, e["school_id"])).fetchone()
    if not st or not _eligible(r_, e, dict(st)):
        con().execute("INSERT INTO login_attempts(username,ts,ok) VALUES(?,?,0)", (key, time.time()))
        return err("رمز الطالب غير صحيح أو غير مخوّل لهذا الاختبار", 403)
    st = dict(st)
    prev = r_.where("attempts", "exam_id=? AND student_id=?", (e["id"], st["id"]), order="rowid DESC")
    open_ = [a for a in prev if a["status"] == "open"]
    if open_:
        att = open_[0]
    elif prev and e["phase"] != "training":
        return err("سبق لك تسليم هذا الاختبار", 409)
    else:
        aid = r_.insert("attempts", {"exam_id": e["id"], "student_id": st["id"], "started_at": dbm.now_iso(), "status": "open"})
        att = r_.get("attempts", aid)
    return jsonify({"attempt_id": att["id"], "student_name": st["full_name"], "title": e["title"], "duration_min": e["duration_min"],
                    "started_at": att["started_at"], "questions": _questions_for_student(r_, e["id"])})


@bp.post("/public/attempt/<aid>/submit")
def public_submit(aid):
    row = con().execute("SELECT * FROM attempts WHERE id=? AND deleted=0", (aid,)).fetchone()
    if not row:
        return err("غير موجود", 404)
    r_ = dbm.Repo(con(), row["school_id"])
    att = dict(row)
    if att["status"] != "open":
        return err("تم التسليم مسبقًا", 409)
    e = r_.get("exams", att["exam_id"])
    st = r_.get("students", att["student_id"])
    given = (request.get_json(silent=True) or {}).get("answers") or {}
    if not isinstance(given, dict):
        return err("صيغة الإجابات غير صالحة")
    with dbm.transaction(con()):
        analysis.grade_submission(r_, att, given)
        r_.update("attempts", aid, {"status": "submitted", "submitted_at": dbm.now_iso()})
        att = r_.get("attempts", aid)
        scores = analysis.attempt_scores(r_, aid)
        if e["duration_min"]:
            try:
                from datetime import datetime
                t0 = datetime.strptime(att["started_at"], "%Y-%m-%dT%H:%M:%S.%fZ")
                t1 = datetime.strptime(att["submitted_at"], "%Y-%m-%dT%H:%M:%S.%fZ")
                if (t1 - t0).total_seconds() > e["duration_min"] * 60 + 120:
                    r_.audit(None, "late_submission", "attempts", aid)
            except ValueError:
                pass
        if e["phase"] == "pre":
            batches = analysis.ensure_batches(r_, e, st)
            analysis.revert_if_approved(r_, batches, "تسليم جديد بعد الاعتماد")
            for sub, sc in scores.items():
                for sk_id, v in sc["skills"].items():
                    if v["pct"] < analysis.WEAK:
                        remediation.create_plan(r_, e["owner_id"], st, sk_id, e, v["pct"], current_app.config["NODE_ROLE"])
        elif e["phase"] in ("post", "followup") and scores:
            total = sum(s["total"] for s in scores.values())
            corr = sum(s["correct"] for s in scores.values())
            remediation.update_impact(r_, att, e, analysis.pct(corr, total))
        r_.activity(None, "exam", f"تم تسليم إجابات في «{e['title']}»")
    resp = {"submitted": True}
    if e["phase"] == "training":  # تغذية راجعة فورية في التدريب العلاجي فقط
        fb = []
        for x in r_.where("answers", "attempt_id=?", (aid,)):
            q = r_.get("questions", x["question_id"])
            fb.append({"question_id": q["id"], "correct": bool(x["correct"]), "your_answer": x["given"], "correct_answer": q["answer"],
                       "page_no": q["page_no"], "excerpt": q["excerpt"],
                       "error": None if x["correct"] else analysis.PATTERN_LABELS[analysis.error_pattern(q, x["given"])]})
        n_ok = sum(1 for f in fb if f["correct"])
        resp.update({"feedback": fb, "correct": n_ok, "total": len(fb),
                     "advice": "أحسنت! يمكنك الانتقال للاختبار البعدي." if fb and n_ok / len(fb) >= 0.8 else "راجع الشرح والأمثلة ثم أعد التدريب."})
    return jsonify(resp)


@bp.get("/public/plan/<pid>")
def public_plan(pid):
    """الطالب يفتح خطته العلاجية برمزه: الشرح والأمثلة والتدريب (دون أسئلة القياس)."""
    row = con().execute("SELECT * FROM remediation_plans WHERE id=? AND deleted=0", (pid,)).fetchone()
    key, blocked = _throttle("plan")
    if not row or blocked:
        return err("غير موجود", 404)
    r_ = dbm.Repo(con(), row["school_id"])
    code = (request.args.get("code") or "").strip().upper()
    st = r_.get("students", row["student_id"])
    if not st or st["access_code"] != code:
        con().execute("INSERT INTO login_attempts(username,ts,ok) VALUES(?,?,0)", (key, time.time()))
        return err("رمز الطالب غير صحيح", 403)
    c = json.loads(row["content"])
    out = remediation.plan_public(r_, dict(row))
    out["links"] = {ph: (r_.get("exams", c[f"{ph}_exam_id"]) or {}).get("share_token") for ph in ("training", "post", "followup") if c.get(f"{ph}_exam_id")}
    return jsonify(out)
