import os
import sqlite3
import tempfile
import unittest

os.environ["POLYGLOT_SKIP_AUTO_APP"] = "1"

from werkzeug.security import check_password_hash, generate_password_hash

from app import create_app
from extensions import db, limiter
from models import ChatMessage, Conversation, User
from tests.base import BasePolyglotTestCase


class TestAdminAndMigrations(BasePolyglotTestCase):
    def test_admin_access_control_and_user_management(self):
        c_admin = self.app.test_client()
        self.register_user("admin_u", "Password123", client=c_admin)
        self.login_user("admin_u", "Password123", client=c_admin)

        c_user = self.app.test_client()
        self.register_user("normal_u", "Password123", client=c_user)
        self.login_user("normal_u", "Password123", client=c_user)

        # Non-admin blocked from /admin
        self.assertEqual(c_user.get("/admin").status_code, 403)

        with self.app.app_context():
            admin_obj = User.query.filter_by(username="admin_u").first()
            normal_obj = User.query.filter_by(username="normal_u").first()
            admin_id = admin_obj.id
            normal_id = normal_obj.id

        csrf_user = self.get_csrf(c_user, "/")
        self.assertEqual(
            c_user.post(
                f"/admin/users/{admin_id}/delete",
                data={"csrf_token": csrf_user},
            ).status_code,
            403,
        )

        # Admin loads dashboard
        dash = c_admin.get("/admin")
        self.assertEqual(dash.status_code, 200)
        self.assertIn(b"admin_u", dash.data)
        self.assertIn(b"normal_u", dash.data)

        # Admin cannot demote or delete self
        csrf_admin = self.get_csrf(c_admin, "/")
        c_admin.post(
            f"/admin/users/{admin_id}/toggle-admin",
            data={"csrf_token": csrf_admin},
            follow_redirects=True,
        )
        with self.app.app_context():
            self.assertTrue(db.session.get(User, admin_id).is_admin)

        # Admin promotes normal_u then deletes normal_u
        c_admin.post(
            f"/admin/users/{normal_id}/toggle-admin",
            data={"csrf_token": csrf_admin},
            follow_redirects=True,
        )
        with self.app.app_context():
            self.assertTrue(db.session.get(User, normal_id).is_admin)

        c_admin.post(
            f"/admin/users/{normal_id}/delete",
            data={"csrf_token": csrf_admin},
            follow_redirects=True,
        )
        with self.app.app_context():
            self.assertIsNone(db.session.get(User, normal_id))

    def test_admin_template_prevents_xss_in_username(self):
        self.register_user("admin_u", "Password123")
        c_evil = self.app.test_client()
        evil_name = "bob');alert(1);//"
        self.register_user(evil_name, "Password123", client=c_evil)
        self.login_user("admin_u", "Password123")

        dash = self.client.get("/admin")
        self.assertEqual(dash.status_code, 200)
        html = dash.data.decode("utf-8")
        # Must NOT interpolate username inside inline onsubmit JS handler
        self.assertNotIn("onsubmit=", html)
        self.assertIn("data-username=\"bob&#39;);alert(1);//\"", html)


class TestSafeLegacySQLiteMigration(unittest.TestCase):
    def test_preserves_legacy_users_and_migrates_messages_into_thread(self):
        with tempfile.TemporaryDirectory() as tmp:
            legacy_db = os.path.join(tmp, "legacy.db")
            conn = sqlite3.connect(legacy_db)
            try:
                cur = conn.cursor()
                cur.execute(
                    """
                    CREATE TABLE user (
                        id INTEGER PRIMARY KEY,
                        username VARCHAR(80) UNIQUE NOT NULL,
                        password VARCHAR(200) NOT NULL,
                        theme VARCHAR(20),
                        preferred_lang VARCHAR(8),
                        created_at DATETIME
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE chat_message (
                        id INTEGER PRIMARY KEY,
                        user_id INTEGER NOT NULL,
                        sender VARCHAR(10) NOT NULL,
                        text TEXT NOT NULL,
                        timestamp DATETIME
                    )
                    """
                )
                pw_sp = generate_password_hash("oldsecret", method="pbkdf2:sha256")
                pw_shikha = generate_password_hash("shikha1", method="pbkdf2:sha256")
                cur.execute(
                    "INSERT INTO user (id, username, password, theme, preferred_lang) VALUES (3, 'sp', ?, 'dark', 'hi')",
                    (pw_sp,),
                )
                cur.execute(
                    "INSERT INTO user (id, username, password, theme, preferred_lang) VALUES (4, 'shikha', ?, 'light', 'auto')",
                    (pw_shikha,),
                )
                cur.execute(
                    "INSERT INTO chat_message (id, user_id, sender, text) VALUES (10, 3, 'user', 'Namaste')"
                )
                cur.execute(
                    "INSERT INTO chat_message (id, user_id, sender, text) VALUES (11, 3, 'bot', 'Namaste! Kaise madad karun?')"
                )
                conn.commit()
            finally:
                conn.close()

            migrated_app = None
            try:
                migrated_app = create_app(
                    {
                        "TESTING": True,
                        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{legacy_db}",
                        "UPLOAD_FOLDER": tmp,
                        "RATELIMIT_ENABLED": False,
                        "GEMINI_API_KEY": "test-key",
                    }
                )
                with migrated_app.app_context():
                    sp = User.query.filter_by(username="sp").first()
                    shikha = User.query.filter_by(username="shikha").first()
                    self.assertIsNotNone(sp)
                    self.assertIsNotNone(shikha)
                    self.assertTrue(check_password_hash(sp.password, "oldsecret"))
                    self.assertTrue(check_password_hash(shikha.password, "shikha1"))
                    self.assertTrue(sp.is_admin)
                    self.assertFalse(shikha.is_admin)
                    self.assertEqual(sp.theme, "dark")
                    self.assertEqual(sp.preferred_lang, "hi")

                    convs = Conversation.query.filter_by(user_id=sp.id).all()
                    self.assertEqual(len(convs), 1)
                    self.assertEqual(convs[0].title, "Previous Chat")

                    msgs = ChatMessage.query.filter_by(user_id=sp.id).order_by(ChatMessage.id.asc()).all()
                    self.assertEqual(len(msgs), 2)
                    self.assertTrue(all(m.conversation_id == convs[0].id for m in msgs))
            finally:
                if migrated_app is not None:
                    with migrated_app.app_context():
                        db.session.remove()
                        db.engine.dispose()
                limiter.reset()
