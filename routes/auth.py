from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user
from werkzeug.security import check_password_hash, generate_password_hash

from extensions import db, limiter
from models import User

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/register", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("chat.home"))

    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""

        if len(username) < 3 or len(username) > 80:
            flash("Username must be between 3 and 80 characters.", "danger")
            return redirect(url_for("auth.register"))

        if len(password) < 8:
            flash("Password must be at least 8 characters long.", "danger")
            return redirect(url_for("auth.register"))

        if User.query.filter_by(username=username).first():
            flash("Username already exists!", "danger")
            return redirect(url_for("auth.register"))

        hashed_pw = generate_password_hash(password, method="pbkdf2:sha256")
        is_first_user = User.query.count() == 0
        new_user = User(username=username, password=hashed_pw, is_admin=is_first_user)
        db.session.add(new_user)
        db.session.commit()

        flash("Account created! Please login.", "success")
        return redirect(url_for("auth.login"))

    return render_template("register.html")


@auth_bp.route("/login", methods=["GET", "POST"])
@limiter.limit("15 per minute", methods=["POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("chat.home"))

    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""

        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password, password):
            remember = bool(request.form.get("remember"))
            session.permanent = remember
            session["remember_me"] = remember
            session["boot_id"] = current_app.config["SERVER_BOOT_ID"]
            login_user(user, remember=remember)
            flash("Logged in successfully!", "success")
            return redirect(url_for("chat.home"))

        flash("Invalid username or password!", "danger")
        return redirect(url_for("auth.login"))

    return render_template("login.html")


@auth_bp.route("/logout")
@login_required
def logout():
    logout_user()
    session.pop("remember_me", None)
    session.pop("boot_id", None)
    flash("Logged out successfully.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/account/password", methods=["POST"])
@login_required
@limiter.limit("10 per minute")
def change_password():
    data = request.get_json(silent=True) if request.is_json else request.form
    data = data or {}
    current_password = data.get("current_password") or ""
    new_password = data.get("new_password") or ""
    confirm_password = data.get("confirm_password")

    if not current_password or not check_password_hash(current_user.password, current_password):
        return jsonify({"error": "Current password is incorrect."}), 400

    if len(new_password) < 8:
        return jsonify({"error": "New password must be at least 8 characters long."}), 400

    if confirm_password is not None and new_password != confirm_password:
        return jsonify({"error": "New passwords do not match."}), 400

    if check_password_hash(current_user.password, new_password):
        return jsonify({"error": "New password must be different from your current password."}), 400

    current_user.password = generate_password_hash(new_password, method="pbkdf2:sha256")
    db.session.commit()
    return jsonify({"status": "ok", "message": "Password updated successfully."})
