"""طبقة قاعدة البيانات: SQLite، معرّفات UUID، عزل المدارس، وسجل التغييرات للمزامنة.

كل جدول قابل للمزامنة يحمل الأعمدة المشتركة:
  id, school_id, version, updated_at, deleted, origin_node
وكل كتابة تتم عبر Repo تفرض school_id تلقائيًا وتسجل التغيير في sync_log.
"""
import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

COMMON = ("school_id TEXT, version INTEGER NOT NULL DEFAULT 1, "
          "updated_at TEXT NOT NULL, deleted INTEGER NOT NULL DEFAULT 0, origin_node TEXT")

# اسم الجدول -> أعمدة الجدول الخاصة (يضاف إليها id والأعمدة المشتركة)
TABLES = {
    "schools": """name TEXT NOT NULL, edu_admin TEXT, logo_path TEXT, contact TEXT, officials TEXT,
        plan TEXT NOT NULL DEFAULT 'trial', status TEXT NOT NULL DEFAULT 'active',
        max_users INTEGER NOT NULL DEFAULT 50, license_expires TEXT""",
    "users": """username TEXT NOT NULL, password_hash TEXT NOT NULL, full_name TEXT NOT NULL,
        role TEXT NOT NULL, stage TEXT, active INTEGER NOT NULL DEFAULT 1, phone_enc TEXT,
        must_change_password INTEGER NOT NULL DEFAULT 0""",
    "curriculum_matrix": "grade TEXT NOT NULL, subject TEXT NOT NULL, stage TEXT NOT NULL",
    "classes": "grade TEXT NOT NULL, name TEXT NOT NULL, term TEXT",
    "students": "class_id TEXT, full_name TEXT NOT NULL, access_code TEXT NOT NULL, student_no_enc TEXT, active INTEGER NOT NULL DEFAULT 1",
    "parent_students": "parent_id TEXT NOT NULL, student_id TEXT NOT NULL",
    "teacher_assignments": "teacher_id TEXT NOT NULL, class_id TEXT NOT NULL, grade TEXT NOT NULL, subject TEXT NOT NULL",
    "sources": """title TEXT NOT NULL, kind TEXT NOT NULL, grade TEXT NOT NULL, subject TEXT NOT NULL,
        term TEXT, source_version INTEGER NOT NULL DEFAULT 1, supersedes TEXT, file_path TEXT,
        file_sha256 TEXT, pages_total INTEGER NOT NULL DEFAULT 0, pages_extracted INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'pending', added_by TEXT""",
    "source_pages": "source_id TEXT NOT NULL, page_no INTEGER NOT NULL, text TEXT, status TEXT NOT NULL, error TEXT, char_count INTEGER NOT NULL DEFAULT 0, method TEXT, confidence REAL",
    "units": "grade TEXT NOT NULL, subject TEXT NOT NULL, term TEXT, name TEXT NOT NULL, ord INTEGER NOT NULL DEFAULT 0",
    "lessons": "unit_id TEXT NOT NULL, name TEXT NOT NULL, ord INTEGER NOT NULL DEFAULT 0, page_from INTEGER, page_to INTEGER, source_id TEXT",
    "skills": "lesson_id TEXT NOT NULL, name TEXT NOT NULL, ord INTEGER NOT NULL DEFAULT 0",
    "questions": """source_id TEXT NOT NULL, grade TEXT NOT NULL, subject TEXT NOT NULL, term TEXT,
        unit_id TEXT, lesson_id TEXT, skill_id TEXT NOT NULL, qtype TEXT NOT NULL, stem TEXT NOT NULL,
        options TEXT, answer TEXT NOT NULL, page_no INTEGER NOT NULL, excerpt TEXT NOT NULL,
        difficulty TEXT NOT NULL, origin TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'draft',
        created_by TEXT, reviewed_by TEXT, purpose TEXT NOT NULL DEFAULT 'exam'""",
    "exams": """title TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'subject', grade TEXT, term TEXT,
        subject TEXT, owner_id TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'draft', share_token TEXT,
        published_at TEXT, phase TEXT NOT NULL DEFAULT 'pre', plan_id TEXT, duration_min INTEGER,
        class_id TEXT, source_version_note TEXT""",
    "exam_questions": "exam_id TEXT NOT NULL, question_id TEXT NOT NULL, subject TEXT NOT NULL, ord INTEGER NOT NULL DEFAULT 0, source_id TEXT NOT NULL, source_version INTEGER NOT NULL",
    "attempts": "exam_id TEXT NOT NULL, student_id TEXT NOT NULL, started_at TEXT, submitted_at TEXT, status TEXT NOT NULL DEFAULT 'open'",
    "answers": "attempt_id TEXT NOT NULL, question_id TEXT NOT NULL, subject TEXT NOT NULL, skill_id TEXT NOT NULL, given TEXT, correct INTEGER NOT NULL DEFAULT 0",
    "result_batches": """exam_id TEXT NOT NULL, subject TEXT NOT NULL, class_id TEXT, teacher_id TEXT,
        status TEXT NOT NULL DEFAULT 'review', stage TEXT, teacher_approved_by TEXT, teacher_approved_at TEXT,
        counselor_confirmed_by TEXT, counselor_confirmed_at TEXT, returned_note TEXT""",
    "remediation_plans": """student_id TEXT NOT NULL, skill_id TEXT NOT NULL, pre_exam_id TEXT NOT NULL,
        pre_pct REAL NOT NULL, content TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active',
        post_exam_id TEXT, followup_exam_id TEXT, post_pct REAL, followup_pct REAL, recommendation TEXT, created_by TEXT""",
    "team_members": """title_key TEXT NOT NULL, title TEXT NOT NULL, member_name TEXT, user_id TEXT,
        ord INTEGER NOT NULL DEFAULT 0, stage TEXT, grades TEXT, subjects TEXT, responsibilities TEXT""",
    "team_tasks": "member_id TEXT NOT NULL, title TEXT NOT NULL, assigned_on TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open', note TEXT",
    "activities": "actor_id TEXT, kind TEXT NOT NULL, text TEXT NOT NULL",
    "notifications": "user_id TEXT NOT NULL, text TEXT NOT NULL, read INTEGER NOT NULL DEFAULT 0",
    "audit_log": "actor_id TEXT, action TEXT NOT NULL, entity TEXT NOT NULL, entity_id TEXT, detail TEXT",
}
SYNC_TABLES = list(TABLES)

LOCAL_ONLY = """
CREATE TABLE IF NOT EXISTS node_meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS sync_log (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, tbl TEXT NOT NULL, row_id TEXT NOT NULL,
    version INTEGER NOT NULL, ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sync_state (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS sync_conflicts (
    id TEXT PRIMARY KEY, tbl TEXT, row_id TEXT, losing_row TEXT, winning_version INTEGER, ts TEXT);
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY, user_id TEXT NOT NULL, created TEXT NOT NULL, last_seen TEXT NOT NULL, revoked INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS login_attempts (
    username TEXT NOT NULL, ts REAL NOT NULL, ok INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS reset_tokens (
    token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, expires REAL NOT NULL, used INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sync_tokens (
    token_hash TEXT PRIMARY KEY, school_id TEXT NOT NULL, label TEXT, created TEXT NOT NULL, revoked INTEGER NOT NULL DEFAULT 0, last_node TEXT);
CREATE TABLE IF NOT EXISTS nodes_seen (node_id TEXT PRIMARY KEY, school_id TEXT, last_seen TEXT);
"""

INDEXES = """
CREATE UNIQUE INDEX IF NOT EXISTS ux_users_username ON users(username) WHERE deleted=0;
CREATE UNIQUE INDEX IF NOT EXISTS ux_students_code ON students(access_code) WHERE deleted=0;
CREATE UNIQUE INDEX IF NOT EXISTS ux_exams_token ON exams(share_token) WHERE share_token IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_pages_source ON source_pages(source_id, page_no);
CREATE INDEX IF NOT EXISTS ix_q_skill ON questions(school_id, skill_id, status);
CREATE INDEX IF NOT EXISTS ix_ans_attempt ON answers(attempt_id);
CREATE INDEX IF NOT EXISTS ix_synclog_seq ON sync_log(seq);
"""

# أدوار النظام
ROLES = {
    "naafes_admin": "مسؤول نافس والتدريب",
    "principal": "مدير المدرسة",
    "teacher": "المعلم",
    "counselor_primary": "الموجه الطلابي للمرحلة الابتدائية",
    "counselor_middle": "الموجه الطلابي للمرحلة المتوسطة",
    "parent": "ولي الأمر",
    "student": "الطالب",
}

DEFAULT_MATRIX = [
    ("الثالث الابتدائي", "لغتي", "primary"), ("الثالث الابتدائي", "الرياضيات", "primary"),
    ("السادس الابتدائي", "لغتي", "primary"), ("السادس الابتدائي", "الرياضيات", "primary"),
    ("السادس الابتدائي", "العلوم", "primary"),
    ("الثالث المتوسط", "لغتي", "middle"), ("الثالث المتوسط", "الرياضيات", "middle"),
    ("الثالث المتوسط", "العلوم", "middle"),
]


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def new_id():
    return uuid.uuid4().hex


def connect(path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    con = sqlite3.connect(path, timeout=30, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=OFF")
    return con


def init_db(con, seed_matrix=True):
    con.executescript(LOCAL_ONLY)
    for name, cols in TABLES.items():
        con.execute(f"CREATE TABLE IF NOT EXISTS {name} (id TEXT PRIMARY KEY, {cols}, {COMMON})")
    con.executescript(INDEXES)
    row = con.execute("SELECT v FROM node_meta WHERE k='node_id'").fetchone()
    if not row:
        con.execute("INSERT INTO node_meta(k,v) VALUES('node_id',?)", (new_id(),))
    if seed_matrix and con.execute("SELECT COUNT(*) c FROM curriculum_matrix WHERE deleted=0").fetchone()["c"] == 0:
        repo = Repo(con, None)
        for g, s, st in DEFAULT_MATRIX:
            repo.insert("curriculum_matrix", {"grade": g, "subject": s, "stage": st})


def node_id(con):
    return con.execute("SELECT v FROM node_meta WHERE k='node_id'").fetchone()["v"]


def table_columns(con, table):
    return [r["name"] for r in con.execute(f"PRAGMA table_info({table})")]


class Repo:
    """مستودع مرتبط بمدرسة واحدة. كل استعلام/كتابة يفرض school_id تلقائيًا.
    school_id=None يعني مستوى المنصة المركزية (لا يُستخدم إلا من مسؤول نافس)."""

    def __init__(self, con, school_id):
        self.con = con
        self.school_id = school_id
        self.node = node_id(con)

    # ---- قراءة ----
    def get(self, table, row_id):
        r = self.con.execute(
            f"SELECT * FROM {table} WHERE id=? AND deleted=0 AND school_id IS ?", (row_id, self.school_id)).fetchone()
        return dict(r) if r else None

    def list(self, table, order="rowid", **filters):
        sql = f"SELECT * FROM {table} WHERE deleted=0 AND school_id IS ?"
        args = [self.school_id]
        for k, v in filters.items():
            sql += f" AND {k} IS ?"
            args.append(v)
        sql += f" ORDER BY {order}"
        return [dict(r) for r in self.con.execute(sql, args)]

    def where(self, table, clause, args=(), order="rowid"):
        sql = f"SELECT * FROM {table} WHERE deleted=0 AND school_id IS ? AND ({clause}) ORDER BY {order}"
        return [dict(r) for r in self.con.execute(sql, [self.school_id, *args])]

    def count(self, table, **filters):
        sql = f"SELECT COUNT(*) c FROM {table} WHERE deleted=0 AND school_id IS ?"
        args = [self.school_id]
        for k, v in filters.items():
            sql += f" AND {k} IS ?"
            args.append(v)
        return self.con.execute(sql, args).fetchone()["c"]

    # ---- كتابة ----
    def _log(self, table, row_id, version):
        self.con.execute("INSERT INTO sync_log(tbl,row_id,version,ts) VALUES(?,?,?,?)",
                         (table, row_id, version, now_iso()))

    def insert(self, table, data, row_id=None):
        row = dict(data)
        row["id"] = row_id or new_id()
        row["school_id"] = self.school_id
        row["version"] = 1
        row["updated_at"] = now_iso()
        row["deleted"] = 0
        row["origin_node"] = self.node
        cols = ",".join(row)
        ph = ",".join("?" * len(row))
        self.con.execute(f"INSERT INTO {table}({cols}) VALUES({ph})", list(row.values()))
        self._log(table, row["id"], 1)
        return row["id"]

    def update(self, table, row_id, data):
        cur = self.get(table, row_id)
        if not cur:
            raise KeyError("السجل غير موجود في هذه المدرسة")
        data = {k: v for k, v in data.items() if k not in ("id", "school_id", "version", "updated_at", "deleted", "origin_node")}
        data["version"] = cur["version"] + 1
        data["updated_at"] = now_iso()
        data["origin_node"] = self.node
        sets = ",".join(f"{k}=?" for k in data)
        self.con.execute(f"UPDATE {table} SET {sets} WHERE id=? AND school_id IS ?",
                         [*data.values(), row_id, self.school_id])
        self._log(table, row_id, data["version"])
        return data["version"]

    def soft_delete(self, table, row_id):
        cur = self.get(table, row_id)
        if not cur:
            raise KeyError("السجل غير موجود في هذه المدرسة")
        v = cur["version"] + 1
        self.con.execute(f"UPDATE {table} SET deleted=1, version=?, updated_at=?, origin_node=? WHERE id=? AND school_id IS ?",
                         (v, now_iso(), self.node, row_id, self.school_id))
        self._log(table, row_id, v)

    def audit(self, actor_id, action, entity, entity_id=None, detail=None):
        return self.insert("audit_log", {"actor_id": actor_id, "action": action, "entity": entity,
                                         "entity_id": entity_id, "detail": json.dumps(detail, ensure_ascii=False) if detail is not None else None})

    def activity(self, actor_id, kind, text):
        return self.insert("activities", {"actor_id": actor_id, "kind": kind, "text": text})


@contextmanager
def transaction(con):
    con.execute("BEGIN IMMEDIATE")
    try:
        yield
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
