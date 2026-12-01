import os
import secrets

from flask import (
    Flask,
    Response,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, logout_user
from werkzeug.exceptions import RequestEntityTooLarge

from config import BASE_DIR, DEFAULT_GEMINI_API_VERSION, Config, load_or_create_secret_key
from extensions import db, limiter, login_manager
from models import User, ensure_schema
from routes.admin import admin_bp
from routes.auth import auth_bp
from routes.chat import chat_bp

_FAVICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
    '<stop offset="0%" stop-color="#6366f1"/><stop offset="100%" stop-color="#06b6d4"/>'
    "</linearGradient></defs>"
    '<rect width="64" height="64" rx="16" fill="url(#g)"/>'
    '<circle cx="32" cy="32" r="18" fill="none" stroke="#fff" stroke-width="3"/>'
    '<ellipse cx="32" cy="32" rx="9" ry="18" fill="none" stroke="#fff" stroke-width="2.5"/>'
    '<line x1="14" y1="32" x2="50" y2="32" stroke="#fff" stroke-width="2.5"/>'
    "</svg>"
)


def _is_api_request():
    if request.is_json:
        return True
    if request.path.startswith(
        (
            "/chat",
            "/upload",
            "/transcribe",
            "/history",
            "/prefs",
            "/conversations",
            "/messages",
            "/account",
        )
    ):
        return True
    if "application/json" in (request.headers.get("Accept") or ""):
        return True
    return False


def create_app(test_config=None):
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config.from_object(Config)

    # Re-read dynamic env overrides so tests/deployments can configure via env vars
    app.config["SECRET_KEY"] = load_or_create_secret_key()
    app.config["GEMINI_API_KEY"] = os.getenv("GEMINI_API_KEY", app.config.get("GEMINI_API_KEY", ""))
    app.config["GEMINI_API_VERSION"] = (
        os.getenv("GEMINI_API_VERSION", "").strip() or DEFAULT_GEMINI_API_VERSION
    )
    app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv(
        "DATABASE_URI", "sqlite:///" + os.path.join(BASE_DIR, "app.db")
    )
    app.config["SERVER_BOOT_ID"] = secrets.token_hex(8)

    if test_config:
        app.config.update(test_config)

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    limiter.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    # ------------------- CSRF Helpers -------------------
    def get_csrf_token():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)
        return session["csrf_token"]

    @app.context_processor
    def inject_csrf_token():
        return dict(csrf_token=get_csrf_token)

    def verify_csrf():
        token = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token")
        expected = session.get("csrf_token")
        return bool(expected and token and secrets.compare_digest(token, expected))

    # ------------------- Security Middleware -------------------
    @app.before_request
    def security_checks():
        allowed_routes = {"auth.login", "auth.register", "static", "favicon"}

        # Require fresh login after server restart unless user chose "Remember me"
        if (
            current_user.is_authenticated
            and not session.get("remember_me")
            and session.get("boot_id") != app.config["SERVER_BOOT_ID"]
        ):
            logout_user()
            session.clear()

        if request.endpoint not in allowed_routes and not current_user.is_authenticated:
            if _is_api_request():
                return jsonify({"error": "Authentication required"}), 401
            return redirect(url_for("auth.login"))

        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            if not verify_csrf():
                if _is_api_request():
                    return jsonify({"error": "Invalid or missing CSRF token"}), 403
                flash("Session expired or invalid request. Please try again.", "danger")
                return redirect(request.url)

    # ------------------- Error Handlers & Favicon -------------------
    @app.errorhandler(RequestEntityTooLarge)
    def handle_file_too_large(_err):
        return jsonify({"error": "File is too large. Maximum size is 10 MB."}), 413

    @app.errorhandler(429)
    def handle_rate_limit(_err):
        if _is_api_request():
            return (
                jsonify({"error": "Rate limit exceeded. Please wait before trying again."}),
                429,
            )
        flash("Too many requests. Please slow down and try again shortly.", "warning")
        if request.endpoint == "auth.register":
            return render_template("register.html"), 429
        return render_template("login.html"), 429

    @app.route("/favicon.ico")
    def favicon():
        return Response(
            _FAVICON_SVG,
            mimetype="image/svg+xml",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    # ------------------- Blueprints -------------------
    app.register_blueprint(auth_bp)
    app.register_blueprint(chat_bp)
    app.register_blueprint(admin_bp)

    with app.app_context():
        try:
            ensure_schema()
        except Exception:
            db.session.remove()
            db.engine.dispose()
            raise

    return app


if os.getenv("POLYGLOT_SKIP_AUTO_APP") != "1":
    app = create_app()


if __name__ == "__main__":
    host = os.getenv("FLASK_HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "5000"))
    debug = os.getenv("FLASK_DEBUG", "false").lower() == "true"
    use_waitress = os.getenv("USE_WAITRESS", "false").lower() == "true"

    if use_waitress and not debug:
        from waitress import serve

        serve(app, host=host, port=port)
    else:
        app.run(host=host, port=port, debug=debug)
