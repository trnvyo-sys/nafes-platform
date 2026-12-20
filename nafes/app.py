"""مصنع تطبيق منصة نافس الذكية المدرسية."""
import os

from flask import Flask, g, jsonify, render_template, send_from_directory

from . import auth, db as dbm
from .security import Keys

BASE = os.path.dirname(os.path.abspath(__file__))


def create_app(data_dir=None, db_path=None, node_role="central", testing=False):
    app = Flask(__name__, static_folder=os.path.join(BASE, "static"), template_folder=os.path.join(BASE, "templates"))
    data_dir = os.path.abspath(data_dir or os.environ.get("NAFES_DATA", os.path.join(os.path.dirname(BASE), "data")))
    os.makedirs(data_dir, exist_ok=True)
    app.config.update(
        DATA_DIR=data_dir,
        DB_PATH=db_path or os.path.join(data_dir, "nafes.db"),
        NODE_ROLE=node_role,
        TESTING=testing,
        IMPORT_BACKGROUND=(not testing) and os.environ.get("NAFES_IMPORT_SYNC", "0") != "1",
        MAX_CONTENT_LENGTH=200 * 1024 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("NAFES_SECURE_COOKIE", "0") == "1",
        JSON_AS_ASCII=False,
    )
    app.keys = Keys(data_dir)
    app.secret_key = app.keys.secret
    c = dbm.connect(app.config["DB_PATH"])
    dbm.init_db(c, seed_matrix=(node_role == "central"))
    c.close()
    if not testing and os.environ.get("NAFES_AUTO_BACKUP", "1") != "0":
        from .services import backup as _bk
        _bk.start_scheduler(data_dir, app.config["DB_PATH"], every_hours=int(os.environ.get("NAFES_BACKUP_HOURS", "24")))

    @app.before_request
    def _load():
        g.user = None
        auth.load_user()

    @app.teardown_appcontext
    def _close(_exc):
        c_ = g.pop("con", None)
        if c_ is not None:
            c_.close()

    @app.after_request
    def _headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data: blob:; "
                                                   "style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'")
        return resp

    from .routes import core
    app.register_blueprint(core.bp)
    for modname in ("library", "exams", "analysis", "portals", "reports", "syncapi", "ops"):
        try:
            mod = __import__(f"nafes.routes.{modname}", fromlist=["bp"])
        except ModuleNotFoundError as e:
            if e.name != f"nafes.routes.{modname}":
                raise
            continue
        app.register_blueprint(mod.bp)

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/exam/<token>")
    def exam_page(token):
        return render_template("exam.html", token=token)

    @app.get("/logos/<name>")
    def logos(name):
        return send_from_directory(os.path.join(data_dir, "logos"), name)

    @app.get("/sw.js")
    def sw():
        r = send_from_directory(app.static_folder, "sw.js")
        r.headers["Service-Worker-Allowed"] = "/"
        r.headers["Cache-Control"] = "no-cache"
        return r

    @app.get("/api/health")
    def health():
        return jsonify({"ok": True, "node_role": app.config["NODE_ROLE"]})

    @app.errorhandler(413)
    def too_big(_e):
        return jsonify({"error": "الملف أكبر من الحد المسموح"}), 413

    @app.errorhandler(404)
    def nf(_e):
        return jsonify({"error": "غير موجود"}), 404

    @app.errorhandler(500)
    def boom(_e):
        return jsonify({"error": "خطأ داخلي في الخادم"}), 500

    return app
