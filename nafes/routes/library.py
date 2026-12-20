"""مكتبة المناهج والموارد، التصنيف (وحدات/دروس/مهارات)، وبنك الأسئلة المرتبط بالمصادر."""
import json
import os

from flask import Blueprint, current_app, g, jsonify, request, send_file

from .. import db as dbm, scope
from ..auth import con, login_required, repo, require, school_scoped
from ..services import library as lib, qgen
from ..services.textutil import contains_excerpt, fold, to_number
from .core import body, err, valid_pair

bp = Blueprint("library", __name__, url_prefix="/api")

DIFFS = ("easy", "medium", "hard")
QTYPES = ("mcq", "truefalse", "blank", "numeric")


def allowed_pairs(r_, user):
    """مجموعة (الصف، المادة) المسموح للمستخدم العمل عليها (None = الكل)."""
    if user["role"] == "naafes_admin":
        return None
    if user["role"] == "teacher":
        return scope.teacher_subjects(r_, user)
    from ..auth import COUNSELOR_STAGE
    st = COUNSELOR_STAGE[user["role"]]
    rows = con().execute("SELECT grade,subject FROM curriculum_matrix WHERE stage=? AND deleted=0", (st,)).fetchall()
    return {(x["grade"], x["subject"]) for x in rows}


def pair_ok(r_, user, grade, subject):
    p = allowed_pairs(r_, user)
    return p is None or (grade, subject) in p


def filter_pairs(rows, pairs):
    return rows if pairs is None else [x for x in rows if (x["grade"], x["subject"]) in pairs]


# ------------------------------------------------------------------ المصادر
@bp.get("/sources")
@require("library.manage")
@school_scoped
def list_sources():
    r_ = repo()
    rows = filter_pairs(r_.list("sources", order="grade, subject, title, source_version"), allowed_pairs(r_, g.user))
    for s in rows:
        s.pop("file_path", None)
    return jsonify(rows)


@bp.post("/sources")
@require("library.manage")
@school_scoped
def add_source():
    r_ = repo()
    f = request.files.get("file")
    if not f:
        return err("لم يتم رفع ملف")
    meta = {k: (request.form.get(k) or "").strip() for k in ("title", "kind", "grade", "subject", "term", "supersedes")}
    if not meta["title"] or not meta["grade"] or not meta["subject"]:
        return err("العنوان والصف والمادة مطلوبة")
    if not valid_pair(meta["grade"], meta["subject"]):
        return err("المادة غير ضمن توزيع هذا الصف")
    if not pair_ok(r_, g.user, meta["grade"], meta["subject"]):
        return err("ليست لديك صلاحية على هذا الصف/المادة", 403)
    try:
        sid, is_pdf = lib.register_source(r_, g.user["id"], current_app.config["DATA_DIR"], f.filename, f.read(), meta)
    except ValueError as e:
        return err(str(e))
    if is_pdf:
        bg = current_app.config.get("IMPORT_BACKGROUND", True)
        lib.start_pdf_processing(current_app.config, r_.school_id, sid, g.user["id"], bg)
    return jsonify({"id": sid, "report": lib.source_report(r_, sid)}), 202 if (is_pdf and current_app.config.get("IMPORT_BACKGROUND", True)) else 201


def _src(r_, sid):
    s = r_.get("sources", sid)
    if not s or not pair_ok(r_, g.user, s["grade"], s["subject"]):
        return None
    return s


@bp.get("/sources/<sid>/report")
@require("library.manage")
@school_scoped
def source_report(sid):
    r_ = repo()
    if not _src(r_, sid):
        return err("غير موجود", 404)
    return jsonify(lib.source_report(r_, sid))


@bp.get("/sources/<sid>/pages")
@require("library.manage")
@school_scoped
def source_pages(sid):
    r_ = repo()
    if not _src(r_, sid):
        return err("غير موجود", 404)
    rows = r_.where("source_pages", "source_id=?", (sid,), order="page_no")
    full = request.args.get("full") == "1"
    return jsonify([{"page_no": p["page_no"], "status": p["status"], "error": p["error"], "chars": p["char_count"],
                     "method": p["method"], "confidence": p["confidence"], "text": p["text"] if full else (p["text"] or "")[:200]} for p in rows])


@bp.get("/sources/<sid>/pages/<int:n>")
@require("library.manage")
@school_scoped
def source_page(sid, n):
    r_ = repo()
    if not _src(r_, sid):
        return err("غير موجود", 404)
    p = r_.where("source_pages", "source_id=? AND page_no=?", (sid, n))
    return jsonify(p[0]) if p else err("الصفحة غير موجودة", 404)


@bp.get("/sources/<sid>/pages/<int:n>/image")
@require("library.manage")
@school_scoped
def source_page_image(sid, n):
    """صورة الصفحة الأصلية للمطابقة البصرية قبل اعتماد الأسئلة (PDF فقط)."""
    r_ = repo()
    s = _src(r_, sid)
    if not s or not s["file_path"].endswith(".pdf") or not 1 <= n <= s["pages_total"]:
        return err("غير موجود", 404)
    path = os.path.join(current_app.config["DATA_DIR"], "sources", r_.school_id, s["file_path"])
    try:
        png = lib.page_image(path, n)
    except RuntimeError as e:
        return err(str(e), 500)
    from flask import Response
    return Response(png, mimetype="image/png", headers={"Cache-Control": "private, max-age=300"})


@bp.post("/sources/<sid>/reextract")
@require("library.manage")
@school_scoped
def source_reextract(sid):
    r_ = repo()
    if not _src(r_, sid):
        return err("غير موجود", 404)
    try:
        fixed = lib.reextract_failed(r_, g.user["id"], current_app.config["DATA_DIR"], sid)
    except ValueError as e:
        return err(str(e))
    return jsonify({"fixed": fixed, "report": lib.source_report(r_, sid)})


@bp.get("/sources/<sid>/file")
@require("library.manage")
@school_scoped
def source_file(sid):
    r_ = repo()
    s = _src(r_, sid)
    if not s:
        return err("غير موجود", 404)
    p = os.path.join(current_app.config["DATA_DIR"], "sources", r_.school_id, s["file_path"])
    return send_file(p, as_attachment=True, download_name=f"{s['title']}{os.path.splitext(s['file_path'])[1]}")


@bp.get("/library/search")
@require("library.manage")
@school_scoped
def library_search():
    r_ = repo()
    sid = request.args.get("source_id")
    if sid and not _src(r_, sid):
        return err("غير موجود", 404)
    res = lib.search_pages(r_, request.args.get("q", ""), sid)
    pairs = allowed_pairs(r_, g.user)
    if pairs is not None:
        srcs = {s["id"] for s in filter_pairs(r_.list("sources"), pairs)}
        res = [x for x in res if x["source_id"] in srcs]
    return jsonify(res)


# ------------------------------------------------------------------ التصنيف
@bp.get("/taxonomy")
@require("library.manage")
@school_scoped
def taxonomy():
    r_ = repo()
    pairs = allowed_pairs(r_, g.user)
    units = filter_pairs(r_.list("units", order="grade, subject, ord, rowid"), pairs)
    lessons = r_.list("lessons", order="ord, rowid")
    skills = r_.list("skills", order="ord, rowid")
    out = []
    for u in units:
        if request.args.get("grade") and u["grade"] != request.args["grade"]:
            continue
        if request.args.get("subject") and u["subject"] != request.args["subject"]:
            continue
        u = dict(u)
        u["lessons"] = []
        for l in lessons:
            if l["unit_id"] == u["id"]:
                l = dict(l)
                l["skills"] = [s for s in skills if s["lesson_id"] == l["id"]]
                u["lessons"].append(l)
        out.append(u)
    return jsonify(out)


@bp.post("/units")
@require("library.manage")
@school_scoped
def add_unit():
    b = body()
    r_ = repo()
    if not valid_pair(b.get("grade"), b.get("subject")) or not pair_ok(r_, g.user, b["grade"], b["subject"]):
        return err("الصف/المادة غير صالحين أو غير مصرح بهما", 400)
    if not (b.get("name") or "").strip():
        return err("اسم الوحدة مطلوب")
    uid = r_.insert("units", {"grade": b["grade"], "subject": b["subject"], "term": b.get("term"), "name": b["name"].strip(), "ord": r_.count("units")})
    return jsonify({"id": uid}), 201


@bp.post("/lessons")
@require("library.manage")
@school_scoped
def add_lesson():
    b = body()
    r_ = repo()
    u = r_.get("units", b.get("unit_id") or "")
    if not u or not pair_ok(r_, g.user, u["grade"], u["subject"]):
        return err("الوحدة غير صالحة")
    if not (b.get("name") or "").strip():
        return err("اسم الدرس مطلوب")
    pf, pt = b.get("page_from"), b.get("page_to")
    if (pf is None) != (pt is None) or (pf is not None and (int(pf) > int(pt) or int(pf) < 1)):
        return err("نطاق الصفحات غير صالح")
    if b.get("source_id") and not r_.get("sources", b["source_id"]):
        return err("المصدر غير موجود")
    lid = r_.insert("lessons", {"unit_id": u["id"], "name": b["name"].strip(), "ord": r_.count("lessons"),
                                "page_from": pf, "page_to": pt, "source_id": b.get("source_id")})
    return jsonify({"id": lid}), 201


@bp.post("/skills")
@require("library.manage")
@school_scoped
def add_skill():
    b = body()
    r_ = repo()
    l = r_.get("lessons", b.get("lesson_id") or "")
    u = r_.get("units", l["unit_id"]) if l else None
    if not u or not pair_ok(r_, g.user, u["grade"], u["subject"]):
        return err("الدرس غير صالح")
    if not (b.get("name") or "").strip():
        return err("اسم المهارة مطلوب")
    sid = r_.insert("skills", {"lesson_id": l["id"], "name": b["name"].strip(), "ord": r_.count("skills")})
    return jsonify({"id": sid}), 201


def skill_context(r_, skill_id):
    s = r_.get("skills", skill_id)
    l = r_.get("lessons", s["lesson_id"]) if s else None
    u = r_.get("units", l["unit_id"]) if l else None
    return (s, l, u) if (s and l and u) else (None, None, None)


# ------------------------------------------------------------------ الأسئلة
def _validate_question(r_, b):
    s, l, u = skill_context(r_, b.get("skill_id") or "")
    if not s:
        raise ValueError("المهارة غير موجودة")
    if not pair_ok(r_, g.user, u["grade"], u["subject"]):
        raise PermissionError
    src = r_.get("sources", b.get("source_id") or "")
    if not src:
        raise ValueError("يجب ربط السؤال بمصدر معتمد")
    if src["status"] == "superseded":
        raise ValueError("هذا المصدر استُبدلت نسخته؛ اربط السؤال بالنسخة الحالية")
    if (src["grade"], src["subject"]) != (u["grade"], u["subject"]):
        raise ValueError("صف/مادة المصدر لا تطابق المهارة")
    try:
        page_no = int(b.get("page_no"))
    except (TypeError, ValueError):
        raise ValueError("رقم الصفحة/الموضع مطلوب")
    page = r_.where("source_pages", "source_id=? AND page_no=?", (src["id"], page_no))
    if not page or page[0]["status"] != "ok":
        raise ValueError("الصفحة غير موجودة في المصدر أو لم يُستخرج نصها")
    excerpt = (b.get("excerpt") or "").strip()
    if not contains_excerpt(page[0]["text"], excerpt):
        raise ValueError("المقتطف المرجعي غير موجود في نص الصفحة المحددة؛ انسخه من الصفحة كما هو")
    qtype, diff = b.get("qtype"), b.get("difficulty")
    if qtype not in QTYPES or diff not in DIFFS:
        raise ValueError("نوع السؤال أو مستوى الصعوبة غير صالح")
    stem, answer = (b.get("stem") or "").strip(), str(b.get("answer") if b.get("answer") is not None else "").strip()
    if not stem or not answer:
        raise ValueError("نص السؤال والإجابة مطلوبان")
    options = b.get("options")
    if qtype == "mcq":
        if not isinstance(options, list) or len(options) < 2 or len({fold(str(o)) for o in options}) != len(options):
            raise ValueError("اختيارات غير صالحة (اثنان على الأقل ومختلفة)")
        if answer not in [str(o) for o in options]:
            raise ValueError("الإجابة الصحيحة يجب أن تكون ضمن الاختيارات")
    elif qtype == "truefalse":
        options = ["صح", "خطأ"]
        if answer not in options:
            raise ValueError("إجابة الصح/الخطأ يجب أن تكون «صح» أو «خطأ»")
    elif qtype == "numeric":
        options = None
        if to_number(answer) is None:
            raise ValueError("الإجابة الرقمية غير صالحة")
    else:
        options = None
    return {"source_id": src["id"], "grade": u["grade"], "subject": u["subject"], "term": u["term"], "unit_id": u["id"],
            "lesson_id": l["id"], "skill_id": s["id"], "qtype": qtype, "stem": stem,
            "options": json.dumps(options, ensure_ascii=False) if options else None, "answer": answer,
            "page_no": page_no, "excerpt": excerpt, "difficulty": diff}


def q_public(q, r_=None):
    d = dict(q)
    d["options"] = json.loads(d["options"]) if d.get("options") else None
    return d


def question_in_exam(r_, qid):
    return bool(r_.where("exam_questions", "question_id=?", (qid,)))


@bp.get("/questions")
@require("questions.author")
@school_scoped
def list_questions():
    r_ = repo()
    rows = filter_pairs(r_.list("questions", order="rowid DESC"), allowed_pairs(r_, g.user))
    for k in ("skill_id", "lesson_id", "unit_id", "status", "source_id", "difficulty", "grade", "subject"):
        if request.args.get(k):
            rows = [q for q in rows if q[k] == request.args[k]]
    return jsonify([q_public(q) for q in rows])


@bp.post("/questions")
@require("questions.author")
@school_scoped
def add_question():
    r_ = repo()
    try:
        data = _validate_question(r_, body())
    except PermissionError:
        return err("ليست لديك صلاحية على هذا الصف/المادة", 403)
    except ValueError as e:
        return err(str(e))
    data.update({"origin": "manual", "status": "draft", "created_by": g.user["id"]})
    qid = r_.insert("questions", data)
    r_.audit(g.user["id"], "create", "questions", qid)
    return jsonify({"id": qid}), 201


@bp.patch("/questions/<qid>")
@require("questions.author")
@school_scoped
def edit_question(qid):
    r_ = repo()
    q = r_.get("questions", qid)
    if not q or not pair_ok(r_, g.user, q["grade"], q["subject"]):
        return err("غير موجود", 404)
    if question_in_exam(r_, qid):
        return err("السؤال مستخدم في اختبار ولا يمكن تعديله؛ أنشئ سؤالًا جديدًا")
    merged = {**q_public(q), **body()}
    merged["options"] = merged.get("options")
    try:
        data = _validate_question(r_, merged)
    except PermissionError:
        return err("ليست لديك صلاحية على هذا الصف/المادة", 403)
    except ValueError as e:
        return err(str(e))
    data.update({"status": "draft", "reviewed_by": None})  # أي تعديل يعيد السؤال للمراجعة
    r_.update("questions", qid, data)
    r_.audit(g.user["id"], "edit", "questions", qid)
    return jsonify({"ok": True})


@bp.post("/questions/<qid>/review")
@require("questions.review")
@school_scoped
def review_question(qid):
    r_ = repo()
    q = r_.get("questions", qid)
    if not q or not pair_ok(r_, g.user, q["grade"], q["subject"]):
        return err("غير موجود", 404)
    decision = body().get("decision")
    if decision not in ("approve", "reject"):
        return err("قرار غير صالح")
    if question_in_exam(r_, qid) and decision == "reject":
        return err("السؤال مستخدم في اختبار")
    r_.update("questions", qid, {"status": "approved" if decision == "approve" else "rejected", "reviewed_by": g.user["id"]})
    r_.audit(g.user["id"], decision, "questions", qid)
    return jsonify({"ok": True})


@bp.delete("/questions/<qid>")
@require("questions.author")
@school_scoped
def delete_question(qid):
    r_ = repo()
    q = r_.get("questions", qid)
    if not q or not pair_ok(r_, g.user, q["grade"], q["subject"]):
        return err("غير موجود", 404)
    if question_in_exam(r_, qid):
        return err("السؤال مستخدم في اختبار ولا يمكن حذفه")
    r_.soft_delete("questions", qid)
    r_.audit(g.user["id"], "delete", "questions", qid)
    return jsonify({"ok": True})


@bp.post("/questions/generate")
@require("questions.author")
@school_scoped
def generate_questions():
    """توليد مسودات أسئلة من صفحات المصدر فقط، ثم تُراجع وتُعتمد قبل الاستخدام."""
    b = body()
    r_ = repo()
    s, l, u = skill_context(r_, b.get("skill_id") or "")
    if not s:
        return err("المهارة غير موجودة")
    if not pair_ok(r_, g.user, u["grade"], u["subject"]):
        return err("ليست لديك صلاحية على هذا الصف/المادة", 403)
    src = r_.get("sources", b.get("source_id") or l.get("source_id") or "")
    if not src or src["status"] == "superseded" or (src["grade"], src["subject"]) != (u["grade"], u["subject"]):
        return err("اختر مصدرًا حاليًا مطابقًا للصف والمادة")
    pf = int(b.get("page_from") or l["page_from"] or 1)
    pt = int(b.get("page_to") or l["page_to"] or src["pages_total"])
    pages = [(p["page_no"], p["text"]) for p in r_.where("source_pages", "source_id=? AND status='ok' AND page_no BETWEEN ? AND ?", (src["id"], pf, pt), order="page_no")]
    if not pages:
        return err("لا توجد صفحات مستخرجة ضمن النطاق المحدد")
    types = tuple(t for t in (b.get("types") or ["mcq"]) if t in ("mcq", "truefalse", "blank")) or ("mcq",)
    count = b.get("count")
    existing = [q["stem"] for q in r_.where("questions", "skill_id=? AND status!='rejected'", (s["id"],))]
    try:
        made, report = qgen.generate(pages, None if count in (None, "", "all") else int(count), types, b.get("mix"),
                                     seed=int(b.get("seed") or 1), existing_stems=existing)
    except ValueError as e:
        return err(str(e))
    ids = []
    with dbm.transaction(con()):
        for q in made:
            ids.append(r_.insert("questions", {
                "source_id": src["id"], "grade": u["grade"], "subject": u["subject"], "term": u["term"], "unit_id": u["id"],
                "lesson_id": l["id"], "skill_id": s["id"], "qtype": q["qtype"], "stem": q["stem"],
                "options": json.dumps(q["options"], ensure_ascii=False) if q["options"] else None, "answer": q["answer"],
                "page_no": q["page_no"], "excerpt": q["excerpt"], "difficulty": q["difficulty"],
                "origin": "auto", "status": "draft", "created_by": g.user["id"]}))
        r_.audit(g.user["id"], "generate", "questions", None, {"skill": s["id"], "created": len(ids), "report": report})
    msg = None
    if report["shortage"]:
        msg = "المحتوى المعتمد لا يكفي لإنشاء العدد المطلوب؛ تم إنشاء المتاح فقط دون اختلاق أسئلة إضافية."
    elif not made:
        msg = "لم يُستخرج من هذه الصفحات ما يصلح لأسئلة؛ أضف مصدرًا أو انسخ مقتطفات يدويًا."
    return jsonify({"created": len(ids), "ids": ids, "report": report, "message": msg}), 201
