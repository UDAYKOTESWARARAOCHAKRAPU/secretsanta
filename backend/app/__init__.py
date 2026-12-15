import logging
import os

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from . import db
from .auth import hash_password
from .config import Config, resolve_secret_key
from .services.santa import SantaError, current_event

log = logging.getLogger(__name__)
FRONTEND_DIST = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "dist"))


def init_database(app: Flask) -> None:
    """Create tables if missing, seed the initial admin account and the event row."""
    conn = db.connect(app.config["DB_CONNECTION_STRING"])
    try:
        db.run_schema(conn)
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM dbo.Admins")
        if cur.fetchone()[0] == 0:
            cur.execute(
                "INSERT INTO dbo.Admins (Username, PasswordHash) VALUES (?, ?)",
                app.config["INITIAL_ADMIN_USERNAME"], hash_password(app.config["INITIAL_ADMIN_PASSWORD"]),
            )
            conn.commit()
            log.warning("Created initial admin account '%s'. Change its password after first login.",
                        app.config["INITIAL_ADMIN_USERNAME"])
        current_event(conn, app.config["DEFAULT_EVENT_NAME"])
    finally:
        conn.close()


def create_app(overrides: dict | None = None) -> Flask:
    app = Flask(__name__, static_folder=None)
    app.config.from_object(Config)
    if overrides:
        app.config.update(overrides)
    app.config["SECRET_KEY"] = resolve_secret_key(app.config["SECRET_KEY"])
    if not app.config["DB_CONNECTION_STRING"]:
        raise RuntimeError("DB_CONNECTION_STRING is not set. Copy backend/.env.example to backend/.env and fill it in.")

    init_database(app)
    app.teardown_appcontext(db.close_conn)

    from .routes import admin_routes, auth_routes, employee_routes

    app.register_blueprint(auth_routes.bp)
    app.register_blueprint(employee_routes.bp)
    app.register_blueprint(admin_routes.bp)

    @app.errorhandler(SantaError)
    def _santa_error(exc: SantaError):
        return jsonify(error=exc.message, code=exc.code), exc.status

    @app.errorhandler(HTTPException)
    def _http_error(exc: HTTPException):
        if request.path.startswith("/api/"):
            msg = "The file is too large (maximum 5 MB)." if exc.code == 413 else exc.description
            return jsonify(error=msg), exc.code
        return exc

    @app.errorhandler(Exception)
    def _unhandled(exc):
        log.exception("Unhandled error")
        return jsonify(error="Something went wrong. Please try again."), 500

    @app.after_request
    def _security_headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.get("/api/health")
    def health():
        return jsonify(status="ok")

    # Serve the built React app (frontend/dist) in production.
    @app.get("/", defaults={"path": ""})
    @app.get("/<path:path>")
    def spa(path):
        if path.startswith("api/"):
            return jsonify(error="Not found."), 404
        if not os.path.isdir(FRONTEND_DIST):
            return "Frontend not built. Run `npm run build` in frontend/, or use the Vite dev server.", 404
        full = os.path.join(FRONTEND_DIST, path)
        if path and os.path.isfile(full):
            return send_from_directory(FRONTEND_DIST, path)
        return send_from_directory(FRONTEND_DIST, "index.html")

    return app
