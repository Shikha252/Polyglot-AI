import datetime
import os
from flask_login import UserMixin
from sqlalchemy import text

from extensions import db


def utcnow():
    return datetime.datetime.now(datetime.timezone.utc)


def format_iso(dt):
    if dt is None:
        return utcnow().isoformat()
    if dt.tzinfo is None:
        return dt.replace(tzinfo=datetime.timezone.utc).isoformat()
    return dt.isoformat()


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    theme = db.Column(db.String(20), default="light")
    preferred_lang = db.Column(db.String(8), default="auto")
    is_admin = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)


class Conversation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    title = db.Column(db.String(120), nullable=False, default="New Chat")
    summary = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)


class ChatMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    conversation_id = db.Column(
        db.Integer, db.ForeignKey("conversation.id"), nullable=True, index=True
    )
    sender = db.Column(db.String(10), nullable=False)  # 'user' or 'bot'
    text = db.Column(db.Text, nullable=False)
    timestamp = db.Column(db.DateTime, default=utcnow)


class ConversationDocument(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    conversation_id = db.Column(
        db.Integer, db.ForeignKey("conversation.id"), nullable=False, index=True
    )
    filename = db.Column(db.String(255), nullable=False)
    content = db.Column(db.Text, nullable=False)
    chunks_json = db.Column(db.Text, nullable=False, default="[]")
    created_at = db.Column(db.DateTime, default=utcnow)


def ensure_schema():
    """Create tables and safely migrate existing SQLite columns without data loss."""
    db.create_all()

    user_cols = {
        row[1]
        for row in db.session.execute(text("PRAGMA table_info(user)")).fetchall()
    }
    if "is_admin" not in user_cols:
        db.session.execute(
            text("ALTER TABLE user ADD COLUMN is_admin BOOLEAN NOT NULL DEFAULT 0")
        )
        db.session.commit()

    msg_cols = {
        row[1]
        for row in db.session.execute(text("PRAGMA table_info(chat_message)")).fetchall()
    }
    if "conversation_id" not in msg_cols:
        db.session.execute(
            text(
                "ALTER TABLE chat_message ADD COLUMN conversation_id INTEGER REFERENCES conversation(id)"
            )
        )
        db.session.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_chat_message_conversation_id ON chat_message (conversation_id)"
            )
        )
        db.session.commit()

    # Migrate any orphan ChatMessage rows (conversation_id IS NULL) into a default thread per user
    orphan_user_ids = [
        row[0]
        for row in db.session.query(ChatMessage.user_id)
        .filter(ChatMessage.conversation_id.is_(None))
        .distinct()
        .all()
    ]
    if orphan_user_ids:
        for uid in orphan_user_ids:
            conv = (
                Conversation.query.filter_by(user_id=uid)
                .order_by(Conversation.id.asc())
                .first()
            )
            if not conv:
                conv = Conversation(user_id=uid, title="Previous Chat")
                db.session.add(conv)
                db.session.flush()
            ChatMessage.query.filter_by(user_id=uid, conversation_id=None).update(
                {"conversation_id": conv.id}
            )
        db.session.commit()

    # Ensure designated admin user(s) or first existing user has admin access
    admin_env = [
        u.strip() for u in os.getenv("ADMIN_USERS", "").split(",") if u.strip()
    ]
    if admin_env:
        for uname in admin_env:
            u = User.query.filter_by(username=uname).first()
            if u and not u.is_admin:
                u.is_admin = True
        db.session.commit()
    elif User.query.filter_by(is_admin=True).count() == 0:
        first_user = User.query.order_by(User.id.asc()).first()
        if first_user:
            first_user.is_admin = True
            db.session.commit()
