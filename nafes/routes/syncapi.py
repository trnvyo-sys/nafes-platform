"""واجهة المزامنة: رموز العقد المحلية، الدفع، السحب، الملفات، وتشغيل المزامنة من العقدة المحلية."""
import os
import secrets
import time

from flask import Blueprint, Response, current_app, g, jsonify, request

from .. import db as dbm
from ..auth import con, login_required, platform_repo, require, roles_required
from ..security import sha256_text
from ..services import sync as sy
from .core import body, err

bp = Blueprint("syncapi", __name__, url_prefix="/api/sync")


def _token_school():
    tok = request.headers.get("X-Sync-Token") or ""
    row = con().execute("SELECT * FROM sync_tokens WHERE token_hash=? AND revoked=0", (sha256_text(tok),)).fetchone()
    if not row:
        return None
    sc = con().execute("SELECT status FROM schools WHERE id=? AND deleted=0", (row["school_id"],)).fetchone()
    if not sc or sc["status"] != "active":
        return None
    return row


# ------------------------------------------------------------------ إدارة رموز العقد (على الخادم المركزي)
@bp.post("/nodes")
@roles_required("naafes_admin")
def issue_token():
    b = body()
    if not con().execute("SELECT 1 FROM schools WHERE id=? AND deleted=0", (b.get("school_id"),)).fetchone():
        return err("المدرسة غير موجودة")
    tok = "nsn_" + secrets.token_urlsafe(32)
    con().execute("INSERT INTO sync_tokens(token_hash,school_id,label,created) VALUES(?,?,?,?)",
                  (sha256_text(tok), b["school_id"], b.get("label") or "عقدة محلية", dbm.now_iso()))
    dbm.Repo(con(), b["school_id"]).audit(g.user["id"], "issue_sync_token", "sync_tokens", None, {"label": b.get("label")})
    return jsonify({"token": tok, "note": "يُعرض الرمز مرة واحدة فقط؛ احفظه في إعدادات العقدة المحلية."}), 201


@bp.get("/nodes")
@roles_required("naafes_admin")
def list_tokens():
    rows = con().execute("SELECT token_hash, school_id, label, created, revoked, last_node FROM sync_tokens ORDER BY created").fetchall()
    return jsonify([{"id": r["token_hash"][:12], "school_id": r["school_id"], "label": r["label"], "created": r["created"],
                     "revoked": bool(r["revoked"]), "last_node": r["last_node"]} for r in rows])


@bp.delete("/nodes/<tid>")
@roles_required("naafes_admin")
def revoke_token(tid):
    n = con().execute("UPDATE sync_tokens SET revoked=1 WHERE substr(token_hash,1,12)=?", (tid,)).rowcount
    return jsonify({"revoked": n})


# ------------------------------------------------------------------ نقاط الخادم المركزي (تُستدعى برمز العقدة)
@bp.post("/push")
def push():
    t = _token_school()
    if not t:
        return err("رمز المزامنة غير صالح", 401)
    b = request.get_json(silent=True) or {}
    changes = b.get("changes") or []
    if len(changes) > 1000:
        return err("دفعة كبيرة جدًا")
    c = con()
    with dbm.transaction(c):
        res = sy.apply_changes(c, changes, current_app.config["NODE_ROLE"], b.get("node_id"), school_id=t["school_id"])
        c.execute("UPDATE sync_tokens SET last_node=? WHERE token_hash=?", (b.get("node_id"), t["token_hash"]))
    return jsonify(res)


@bp.post("/pull")
def pull():
    t = _token_school()
    if not t:
        return err("رمز المزامنة غير صالح", 401)
    b = request.get_json(silent=True) or {}
    rows, cursor, more = sy.pull_rows(con(), t["school_id"], int(b.get("cursor") or 0), b.get("node_id"))
    return jsonify({"changes": rows, "cursor": cursor, "more": more})


def _blob_file(kind, school_id, name):
    if kind not in ("sources", "logos") or name != os.path.basename(name) or name.startswith("."):
        return None
    d = current_app.config["DATA_DIR"]
    return os.path.join(d, "sources", school_id, name) if kind == "sources" else os.path.join(d, "logos", name)


@bp.route("/blob/<kind>/<school_id>/<name>", methods=["GET", "PUT"])
def blob(kind, school_id, name):
    t = _token_school()
    if not t or t["school_id"] != school_id:
        return err("رمز المزامنة غير صالح", 401)
    p = _blob_file(kind, school_id, name)
    if not p:
        return err("غير صالح", 400)
    if request.method == "GET":
        if not os.path.exists(p):
            return err("غير موجود", 404)
        if request.args.get("exists"):
            return jsonify({"exists": True})
        with open(p, "rb") as f:
            return Response(f.read(), mimetype="application/octet-stream")
    data = request.get_data()
    if not sy.blob_ok(kind, name, data):
        return err("محتوى الملف لا يطابق اسمه", 400)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data)
    return jsonify({"ok": True})


# ------------------------------------------------------------------ على العقدة المحلية
def default_transport(url, token):
    return sy.HttpTransport(url, token)


@bp.post("/configure")
@roles_required("naafes_admin", "principal")
def configure():
    b = body()
    if current_app.config["NODE_ROLE"] != "local":
        return err("الإعداد متاح في النسخة المحلية فقط")
    if not (b.get("central_url") or "").startswith(("http://", "https://")) or not b.get("token"):
        return err("عنوان الخادم المركزي والرمز مطلوبان")
    sy.state_set(con(), "central_url", b["central_url"].strip())
    sy.state_set(con(), "sync_token", b["token"].strip())
    return jsonify({"ok": True})


@bp.get("/status")
@login_required
def status():
    c = con()
    return jsonify({"node_role": current_app.config["NODE_ROLE"], "node_id": dbm.node_id(c),
                    "configured": bool(sy.state_get(c, "sync_token")), "pending": sy.pending_count(c),
                    "last_sync_at": sy.state_get(c, "last_sync_at"),
                    "conflicts": c.execute("SELECT COUNT(*) n FROM sync_conflicts").fetchone()["n"],
                    "synced_means": "لا يُعدّ السجل متزامنًا إلا بعد تأكيد الخادم المركزي"})


@bp.post("/run")
@login_required
def run():
    if current_app.config["NODE_ROLE"] != "local":
        return err("المزامنة تُشغَّل من النسخة المحلية")
    if g.user["role"] not in ("naafes_admin", "principal", "teacher", "counselor_primary", "counselor_middle"):
        return err("غير مصرح", 403)
    c = con()
    url, tok = sy.state_get(c, "central_url"), sy.state_get(c, "sync_token")
    if not url or not tok:
        return err("لم تُضبط بيانات الخادم المركزي بعد")
    factory = current_app.config.get("SYNC_TRANSPORT_FACTORY") or default_transport
    try:
        rep = sy.sync_once(c, factory(url, tok), current_app.config["DATA_DIR"], "local")
    except sy.SyncError as e:
        return err(str(e), 502)
    return jsonify(rep)


@bp.get("/conflicts")
@require("sync.manage")
def conflicts():
    rows = con().execute("SELECT id,tbl,row_id,winning_version,ts FROM sync_conflicts ORDER BY ts DESC LIMIT 200").fetchall()
    return jsonify([dict(r) for r in rows])
