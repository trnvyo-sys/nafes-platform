"""التقارير والتصدير: PDF / HTML للطباعة / PNG / Excel، بنفس قواعد الرؤية والاعتماد."""
import json

from flask import Blueprint, Response, current_app, g, jsonify

from .. import scope
from ..auth import COUNSELOR_STAGE, con, login_required, repo, require, school_scoped
from ..services import analysis, remediation, reports as rp
from .analysis import STATUS_LABELS, allowed_statuses, batch_row, batch_visible, _can_see_student
from .core import err

bp = Blueprint("reports", __name__, url_prefix="/api/reports")


def _respond(html, fmt, name, rows=0):
    if fmt == "html":
        return Response(html, mimetype="text/html; charset=utf-8")
    try:
        if fmt == "pdf":
            return Response(rp.to_pdf(html), mimetype="application/pdf", headers={"Content-Disposition": f"inline; filename={name}.pdf"})
        if fmt == "png":
            return Response(rp.to_png(html, rows), mimetype="image/png", headers={"Content-Disposition": f"inline; filename={name}.png"})
    except RuntimeError as e:
        return err(str(e), 500)
    return err("صيغة غير مدعومة", 400)


def _render(template, r_, title, **ctx):
    return rp.render(template, con(), r_.school_id, current_app.config["DATA_DIR"], title, **ctx)


@bp.get("/student/<sid>.<fmt>")
@login_required
@school_scoped
def student_report(sid, fmt):
    r_ = repo()
    st = r_.get("students", sid)
    if not st or (g.user["role"] != "naafes_admin" and not _can_see_student(r_, g.user, sid)):
        return err("غير موجود", 404)
    p = analysis.student_profile(r_, sid, allowed_statuses(g.user["role"]))
    cls = r_.get("classes", st["class_id"]) if st["class_id"] else None
    simple = g.user["role"] == "parent"
    html = _render("student.html", r_, f"تقرير {st['full_name']}", p=p, class_name=cls["name"] if cls else None, simple=simple)
    return _respond(html, fmt, "student-report")


@bp.get("/batch/<bid>.<fmt>")
@login_required
@school_scoped
def batch_report(bid, fmt):
    r_ = repo()
    b = r_.get("result_batches", bid)
    if not b or not batch_visible(r_, g.user, b):
        return err("غير موجود", 404)
    if g.user["role"] == "principal" and b["status"] != "complete":
        return err("التقرير غير مكتمل الاعتماد", 403)
    row = batch_row(r_, b, with_summary=True)
    s = row["summary"]
    if fmt == "xlsx":
        return Response(rp.batch_xlsx(row, s), mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": "attachment; filename=results.xlsx"})
    html = _render("batch.html", r_, "تقرير النتائج", b=row, s=s)
    return _respond(html, fmt, "class-report", rows=len(s["students"]) + len(s["skills"]))


@bp.get("/plan/<pid>.<fmt>")
@login_required
@school_scoped
def plan_report(pid, fmt):
    r_ = repo()
    p = r_.get("remediation_plans", pid)
    if not p or g.user["role"] in ("parent", "student", "principal") or (g.user["role"] != "naafes_admin" and not _can_see_student(r_, g.user, p["student_id"])):
        return err("غير موجود", 404)
    st = r_.get("students", p["student_id"])
    plan = remediation.plan_public(r_, p, include_answers=True)
    html = _render("plan.html", r_, "الخطة العلاجية", plan=plan, impact=remediation.impact_table(r_, p), student_name=st["full_name"])
    return _respond(html, fmt, "remediation-plan")


def _teacher_rows(r_):
    rows = []
    for b in r_.where("result_batches", "status='complete'"):
        row = batch_row(r_, b)
        s = analysis.class_summary(r_, b["exam_id"], b["subject"], b["class_id"])
        avg = s["average"]
        rows.append({"teacher": row["teacher"], "grade": row["grade"], "class": row["class"], "subject": b["subject"], "exam": row["exam"],
                     "submitted": s["submitted"], "average": avg, "grade_label": analysis.grade_label(avg) if avg is not None else "—"})
    return rows


@bp.get("/teachers.<fmt>")
@login_required
@school_scoped
def teachers_report(fmt):
    r_ = repo()
    if g.user["role"] not in ("principal", "naafes_admin"):
        return err("غير مصرح", 403)
    rows = _teacher_rows(r_)
    if fmt == "xlsx":
        data = rp.rows_xlsx(["المعلم", "الصف", "الفصل", "المادة", "الاختبار", "المسلّمون", "المتوسط %", "التقدير"],
                            [[x["teacher"], x["grade"], x["class"], x["subject"], x["exam"], x["submitted"], x["average"], x["grade_label"]] for x in rows], "أداء المعلمين")
        return Response(data, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": "attachment; filename=teachers.xlsx"})
    return _respond(_render("teachers.html", r_, "تقرير أداء المعلمين والفصول", rows=rows), fmt, "teachers-report")


@bp.get("/team.<fmt>")
@require("team.view")
@school_scoped
def team_report(fmt):
    r_ = repo()
    members = r_.list("team_members", order="ord, rowid")
    tasks = r_.list("team_tasks")
    users = {u["id"]: u["full_name"] for u in r_.list("users")}
    for m in members:
        m["tasks"] = [t for t in tasks if t["member_id"] == m["id"]]
        if m["user_id"] in users:
            m["member_name"] = users[m["user_id"]]
    return _respond(_render("team.html", r_, "كشف فريق نافس المدرسي", members=members), fmt, "team-roster")
