"""النتائج ودورة الاعتماد (المعلم ← الموجه ← المنصة الأم)، تحليل الطالب، الخطط العلاجية، المنصة المركزية."""
import json

from flask import Blueprint, g, jsonify, request

from .. import db as dbm, scope
from ..auth import COUNSELOR_STAGE, con, has_perm, login_required, platform_repo, repo, require, roles_required, school_scoped
from ..services import analysis, remediation
from .core import body, err

bp = Blueprint("analysis", __name__, url_prefix="/api")

# الحالات التي يحق لكل دور رؤية نتائجها (None = الكل)
def allowed_statuses(role):
    if role in ("naafes_admin", "teacher"):
        return None
    if role in COUNSELOR_STAGE:
        return {"teacher_approved", "complete"}
    return {"complete"}  # المدير وولي الأمر: المكتمل الاعتماد فقط


def batch_row(r_, b, with_summary=False):
    ex = r_.get("exams", b["exam_id"]) or {}
    cls = r_.get("classes", b["class_id"]) if b["class_id"] else None
    teacher = r_.get("users", b["teacher_id"]) if b["teacher_id"] else None
    d = {"id": b["id"], "exam_id": b["exam_id"], "exam": ex.get("title"), "subject": b["subject"], "class": cls["name"] if cls else None,
         "grade": ex.get("grade"), "teacher": teacher["full_name"] if teacher else None, "stage": b["stage"], "status": b["status"],
         "teacher_approved_at": b["teacher_approved_at"], "counselor_confirmed_at": b["counselor_confirmed_at"], "returned_note": b["returned_note"],
         "status_label": STATUS_LABELS.get(b["status"], b["status"])}
    if with_summary:
        d["summary"] = analysis.class_summary(r_, b["exam_id"], b["subject"], b["class_id"])
    return d


STATUS_LABELS = {"review": "قيد المراجعة", "teacher_approved": "بانتظار تأكيد الموجه", "complete": "مكتمل الاعتماد", "returned": "أُعيد للتصحيح"}


def batch_visible(r_, user, b):
    role = user["role"]
    if role == "naafes_admin":
        return True
    if role == "teacher":
        return b["teacher_id"] == user["id"]
    if role in COUNSELOR_STAGE:
        return b["stage"] == COUNSELOR_STAGE[role] and b["status"] in ("teacher_approved", "complete", "returned")
    if role == "principal":
        return True  # يرى الحالة دائمًا، أما الدرجات فللمكتمل فقط
    return False


@bp.get("/batches")
@login_required
@school_scoped
def list_batches():
    r_ = repo()
    rows = [b for b in r_.list("result_batches", order="rowid DESC") if batch_visible(r_, g.user, b)]
    return jsonify([batch_row(r_, b) for b in rows])


@bp.get("/batches/<bid>")
@login_required
@school_scoped
def get_batch(bid):
    r_ = repo()
    b = r_.get("result_batches", bid)
    if not b or not batch_visible(r_, g.user, b):
        return err("غير موجود", 404)
    summary = g.user["role"] != "principal" or b["status"] == "complete"
    return jsonify(batch_row(r_, b, with_summary=summary))


def _notify_parents(r_, b):
    for s in r_.where("students", "class_id IS ?", (b["class_id"],)):
        if not r_.where("attempts", "student_id=? AND exam_id=? AND status='submitted'", (s["id"], b["exam_id"])):
            continue
        for ps in r_.where("parent_students", "student_id=?", (s["id"],)):
            r_.insert("notifications", {"user_id": ps["parent_id"], "text": f"صدرت نتيجة معتمدة جديدة لـ {s['full_name']} في مادة {b['subject']}", "read": 0})


@bp.post("/batches/<bid>/approve")
@require("results.approve_own")
@school_scoped
def teacher_approve(bid):
    r_ = repo()
    b = r_.get("result_batches", bid)
    if not b or b["teacher_id"] != g.user["id"]:
        return err("غير موجود", 404)
    if b["status"] not in ("review", "returned"):
        return err("الحالة الحالية لا تسمح بالاعتماد")
    if not r_.where("attempts", "exam_id=? AND status='submitted'", (b["exam_id"],)):
        return err("لا توجد إجابات مسلّمة لاعتمادها")
    r_.update("result_batches", bid, {"status": "teacher_approved", "teacher_approved_by": g.user["id"], "teacher_approved_at": dbm.now_iso(), "returned_note": None})
    r_.audit(g.user["id"], "teacher_approve", "result_batches", bid)
    r_.activity(g.user["id"], "results", "اعتمد المعلم نتائج وأحالها للموجه")
    return jsonify({"status": "teacher_approved"})


@bp.post("/batches/<bid>/confirm")
@require("results.confirm")
@school_scoped
def counselor_confirm(bid):
    r_ = repo()
    b = r_.get("result_batches", bid)
    if not b or b["stage"] != COUNSELOR_STAGE.get(g.user["role"]):
        return err("غير موجود", 404)
    if b["status"] != "teacher_approved":
        return err("لا يمكن التأكيد قبل اعتماد المعلم")
    r_.update("result_batches", bid, {"status": "complete", "counselor_confirmed_by": g.user["id"], "counselor_confirmed_at": dbm.now_iso()})
    r_.audit(g.user["id"], "counselor_confirm", "result_batches", bid)
    r_.activity(g.user["id"], "results", "أكّد الموجه الطلابي نتائج، وأصبحت معتمدة في منصة نافس الأم")
    _notify_parents(r_, b)
    return jsonify({"status": "complete"})


@bp.post("/batches/<bid>/return")
@require("results.confirm")
@school_scoped
def counselor_return(bid):
    r_ = repo()
    b = r_.get("result_batches", bid)
    if not b or b["stage"] != COUNSELOR_STAGE.get(g.user["role"]):
        return err("غير موجود", 404)
    note = (body().get("note") or "").strip()
    if not note:
        return err("اكتب سبب الإعادة للتصحيح")
    if b["status"] not in ("teacher_approved", "complete"):
        return err("الحالة الحالية لا تسمح بالإعادة")
    r_.update("result_batches", bid, {"status": "returned", "returned_note": note, "teacher_approved_by": None, "teacher_approved_at": None,
                                      "counselor_confirmed_by": None, "counselor_confirmed_at": None})
    r_.audit(g.user["id"], "counselor_return", "result_batches", bid, {"note": note})
    if b["teacher_id"]:
        r_.insert("notifications", {"user_id": b["teacher_id"], "text": f"أُعيدت نتائج للتصحيح: {note}", "read": 0})
    return jsonify({"status": "returned"})


@bp.get("/batches/<bid>/audit")
@login_required
@school_scoped
def batch_audit(bid):
    r_ = repo()
    b = r_.get("result_batches", bid)
    if not b or not batch_visible(r_, g.user, b):
        return err("غير موجود", 404)
    users = {u["id"]: u["full_name"] for u in r_.list("users")}
    rows = r_.where("audit_log", "entity='result_batches' AND entity_id=?", (bid,), order="rowid")
    return jsonify([{"action": a["action"], "by": users.get(a["actor_id"]), "at": a["updated_at"], "detail": json.loads(a["detail"]) if a["detail"] else None} for a in rows])


# ------------------------------------------------------------------ ملف الطالب والخطط
def _can_see_student(r_, user, student_id):
    return any(s["id"] == student_id for s in scope.visible_students(r_, user))


@bp.get("/students/<sid>/profile")
@login_required
@school_scoped
def student_profile(sid):
    r_ = repo()
    if g.user["role"] != "naafes_admin" and not _can_see_student(r_, g.user, sid):
        return err("غير موجود", 404)
    if g.user["role"] == "naafes_admin" and not r_.get("students", sid):
        return err("غير موجود", 404)
    p = analysis.student_profile(r_, sid, allowed_statuses(g.user["role"]))
    return jsonify(p)


@bp.get("/plans")
@login_required
@school_scoped
def list_plans():
    r_ = repo()
    sid = request.args.get("student_id")
    if not sid or (g.user["role"] != "naafes_admin" and not _can_see_student(r_, g.user, sid)):
        return err("غير موجود", 404)
    skills = {s["id"]: s["name"] for s in r_.list("skills")}
    out = []
    for p in r_.where("remediation_plans", "student_id=?", (sid,)):
        c = json.loads(p["content"])
        out.append({"id": p["id"], "skill": skills.get(p["skill_id"]), "status": p["status"], "shortage": c.get("shortage"),
                    "impact": remediation.impact_table(r_, p)})
    return jsonify(out)


@bp.get("/plans/<pid>")
@login_required
@school_scoped
def get_plan(pid):
    r_ = repo()
    p = r_.get("remediation_plans", pid)
    if not p or g.user["role"] in ("parent", "student", "principal") or (g.user["role"] != "naafes_admin" and not _can_see_student(r_, g.user, p["student_id"])):
        return err("غير موجود", 404)
    out = remediation.plan_public(r_, p, include_answers=True)
    out["impact"] = remediation.impact_table(r_, p)
    out["id"] = pid
    out["student_id"] = p["student_id"]
    return jsonify(out)


# ------------------------------------------------------------------ المنصة الأم المركزية
@bp.get("/central/results")
@roles_required("naafes_admin")
def central_results():
    """نتائج مكتملة الاعتماد فقط عبر كل المدارس."""
    c = con()
    out = []
    for s in c.execute("SELECT id,name FROM schools WHERE deleted=0"):
        r_ = dbm.Repo(c, s["id"])
        for b in r_.where("result_batches", "status='complete'"):
            summ = analysis.class_summary(r_, b["exam_id"], b["subject"], b["class_id"])
            ex = r_.get("exams", b["exam_id"]) or {}
            out.append({"school_id": s["id"], "school": s["name"], "exam": ex.get("title"), "grade": ex.get("grade"), "subject": b["subject"],
                        "submitted": summ["submitted"], "average": summ["average"], "confirmed_at": b["counselor_confirmed_at"]})
    return jsonify(out)
