"""نطاق الرؤية: من يرى أي صفوف/طلاب/مواد. هذا هو مصدر الحقيقة لعزل المعلمين والمراحل."""
from .auth import COUNSELOR_STAGE


def stage_of_grade(con, grade):
    r = con.execute("SELECT stage FROM curriculum_matrix WHERE grade=? AND deleted=0 LIMIT 1", (grade,)).fetchone()
    return r["stage"] if r else None


def teacher_assignments(repo, teacher_id):
    return repo.list("teacher_assignments", teacher_id=teacher_id)


def visible_classes(repo, user):
    """الصفوف الدراسية (classes) التي يحق للمستخدم رؤيتها داخل مدرسته."""
    role = user["role"]
    classes = repo.list("classes", order="grade, name")
    if role in ("naafes_admin", "principal"):
        return classes
    if role == "teacher":
        ids = {a["class_id"] for a in teacher_assignments(repo, user["id"])}
        return [c for c in classes if c["id"] in ids]
    if role in COUNSELOR_STAGE:
        st = COUNSELOR_STAGE[role]
        return [c for c in classes if stage_of_grade(repo.con, c["grade"]) == st]
    return []


def visible_students(repo, user):
    if user["role"] == "parent":
        ids = [r["student_id"] for r in repo.list("parent_students", parent_id=user["id"])]
        return [s for s in repo.list("students") if s["id"] in ids]
    cls = {c["id"] for c in visible_classes(repo, user)}
    return [s for s in repo.list("students", order="full_name") if s["class_id"] in cls]


def teacher_subjects(repo, user):
    """مجموعة (الصف، المادة) المسندة للمعلم."""
    return {(a["grade"], a["subject"]) for a in teacher_assignments(repo, user["id"])}


def can_author_for(repo, user, grade, subject):
    if user["role"] == "naafes_admin":
        return True
    if user["role"] == "teacher":
        return (grade, subject) in teacher_subjects(repo, user)
    if user["role"] in COUNSELOR_STAGE:
        return stage_of_grade(repo.con, grade) == COUNSELOR_STAGE[user["role"]]
    return False
