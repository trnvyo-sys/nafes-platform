"""العمليات: النسخ الاحتياطي (المنصة المركزية)."""
import os

from flask import Blueprint, Response, current_app, g, jsonify, request, send_from_directory

from .. import db as dbm
from ..auth import con, login_required, require
from ..services import backup as bk
from .core import body, err

bp = Blueprint("ops", __name__, url_prefix="/api")


@bp.get("/backups")
@require("backup.manage")
def backups():
    return jsonify(bk.list_backups(current_app.config["DATA_DIR"]))


@bp.post("/backups")
@require("backup.manage")
def make_backup():
    inc = bool(body().get("include_keys"))
    path = bk.create_backup(current_app.config["DATA_DIR"], current_app.config["DB_PATH"], include_keys=inc)
    dbm.Repo(con(), None).audit(g.user["id"], "backup", "backups", None, {"name": os.path.basename(path), "keys": inc})
    ok, info = bk.verify_backup(path)
    return jsonify({"name": os.path.basename(path), "verified": ok, "info": info,
                    "warning": "النسخة تحوي مفاتيح التشفير؛ احفظها في مكان آمن ومنفصل." if inc else
                               "النسخة لا تحوي مفاتيح التشفير (secret.key وfield.key): احفظها بشكل منفصل لاستعادة الحقول المشفّرة."}), 201


@bp.post("/backups/<name>/verify")
@require("backup.manage")
def verify(name):
    if name != os.path.basename(name):
        return err("اسم غير صالح")
    p = os.path.join(bk.backups_dir(current_app.config["DATA_DIR"]), name)
    if not os.path.exists(p):
        return err("غير موجودة", 404)
    ok, info = bk.verify_backup(p)
    return jsonify({"ok": ok, **info})


@bp.get("/backups/<name>/download")
@require("backup.manage")
def download(name):
    if name != os.path.basename(name):
        return err("اسم غير صالح")
    return send_from_directory(bk.backups_dir(current_app.config["DATA_DIR"]), name, as_attachment=True)


@bp.get("/qr")
@login_required
def qr():
    """QR للرابط فقط؛ الدخول يظل يتطلب تسجيل دخول وتحققًا من الهوية."""
    data = (request.args.get("data") or "").strip()
    if not data.startswith(("http://", "https://")) or len(data) > 400:
        return err("رابط غير صالح")
    try:
        from ..services.qrsvg import qr_svg
        svg = qr_svg(data)
    except Exception:  # noqa: BLE001
        return err("تعذر توليد الرمز على هذا الخادم", 501)
    return Response(svg, mimetype="image/svg+xml")
