from functools import wraps

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func

from extensions import db
from models import ChatMessage, Conversation, ConversationDocument, User, format_iso

admin_bp = Blueprint("admin", __name__)


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin:
            if request.method == "POST" or request.is_json:
                return jsonify({"error": "Administrator privileges required."}), 403
            return (
                render_template(
                    "admin.html", stats=[], summary={}, unauthorized=True
                ),
                403,
            )
        return fn(*args, **kwargs)

    return wrapper


@admin_bp.route("/admin")
@login_required
@admin_required
def dashboard():
    msg_subq = (
        db.session.query(
            ChatMessage.user_id,
            func.count(ChatMessage.id).label("msg_count"),
        )
        .group_by(ChatMessage.user_id)
        .subquery()
    )
    conv_subq = (
        db.session.query(
            Conversation.user_id,
            func.count(Conversation.id).label("conv_count"),
        )
        .group_by(Conversation.user_id)
        .subquery()
    )
    doc_subq = (
        db.session.query(
            ConversationDocument.user_id,
            func.count(ConversationDocument.id).label("doc_count"),
        )
        .group_by(ConversationDocument.user_id)
        .subquery()
    )

    rows = (
        db.session.query(
            User,
            func.coalesce(msg_subq.c.msg_count, 0),
            func.coalesce(conv_subq.c.conv_count, 0),
            func.coalesce(doc_subq.c.doc_count, 0),
        )
        .outerjoin(msg_subq, msg_subq.c.user_id == User.id)
        .outerjoin(conv_subq, conv_subq.c.user_id == User.id)
        .outerjoin(doc_subq, doc_subq.c.user_id == User.id)
        .order_by(User.id.asc())
        .all()
    )

    stats = []
    total_messages = 0
    total_conversations = 0
    total_documents = 0
    total_admins = 0

    for u, msg_count, conv_count, doc_count in rows:
        total_messages += msg_count
        total_conversations += conv_count
        total_documents += doc_count
        if u.is_admin:
            total_admins += 1
        stats.append(
            {
                "id": u.id,
                "username": u.username,
                "is_admin": u.is_admin,
                "messages": msg_count,
                "conversations": conv_count,
                "documents": doc_count,
                "theme": u.theme or "light",
                "preferred_lang": u.preferred_lang or "auto",
                "created_at": format_iso(u.created_at)[:10],
                "is_self": u.id == current_user.id,
            }
        )

    summary = {
        "total_users": len(stats),
        "total_admins": total_admins,
        "total_messages": total_messages,
        "total_conversations": total_conversations,
        "total_documents": total_documents,
    }
    return render_template(
        "admin.html", stats=stats, summary=summary, unauthorized=False
    )


@admin_bp.route("/admin/users/<int:user_id>/toggle-admin", methods=["POST"])
@login_required
@admin_required
def toggle_admin(user_id):
    user = db.session.get(User, user_id)
    if not user:
        if request.is_json:
            return jsonify({"error": "User not found."}), 404
        flash("User not found.", "danger")
        return redirect(url_for("admin.dashboard"))

    if user.id == current_user.id:
        if request.is_json:
            return jsonify({"error": "You cannot change your own admin status."}), 400
        flash("You cannot change your own admin status.", "warning")
        return redirect(url_for("admin.dashboard"))

    user.is_admin = not user.is_admin
    db.session.commit()
    if request.is_json:
        return jsonify({"status": "ok", "id": user.id, "is_admin": user.is_admin})
    role_label = "Admin" if user.is_admin else "User"
    flash(f"Updated {user.username} role to {role_label}.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/admin/users/<int:user_id>/delete", methods=["POST"])
@login_required
@admin_required
def delete_user(user_id):
    user = db.session.get(User, user_id)
    if not user:
        if request.is_json:
            return jsonify({"error": "User not found."}), 404
        flash("User not found.", "danger")
        return redirect(url_for("admin.dashboard"))

    if user.id == current_user.id:
        if request.is_json:
            return jsonify({"error": "You cannot delete your own account."}), 400
        flash("You cannot delete your own account.", "warning")
        return redirect(url_for("admin.dashboard"))

    ConversationDocument.query.filter_by(user_id=user.id).delete()
    ChatMessage.query.filter_by(user_id=user.id).delete()
    Conversation.query.filter_by(user_id=user.id).delete()
    db.session.delete(user)
    db.session.commit()
    if request.is_json:
        return jsonify({"status": "deleted", "id": user_id})
    flash(f"Deleted user {user.username} and all their data.", "info")
    return redirect(url_for("admin.dashboard"))
