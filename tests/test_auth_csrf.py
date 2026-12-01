import os
import tempfile

from flask import abort

from app import create_app
from extensions import db, limiter
from models import User
from tests.base import BasePolyglotTestCase


class TestAuthAndSecurity(BasePolyglotTestCase):
    def test_favicon_served_without_auth(self):
        resp = self.client.get("/favicon.ico")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("image/svg+xml", resp.content_type)

    def test_register_requires_min_8_char_password(self):
        resp = self.register_user("alice", "short7")
        self.assertIn(b"at least 8 characters", resp.data)
        with self.app.app_context():
            self.assertIsNone(User.query.filter_by(username="alice").first())

        resp_ok = self.register_user("alice", "StrongPass1")
        self.assertIn(b"Account created", resp_ok.data)
        with self.app.app_context():
            u = User.query.filter_by(username="alice").first()
            self.assertIsNotNone(u)
            self.assertTrue(u.is_admin)

    def test_second_user_is_not_admin(self):
        self.register_user("firstuser", "Password123")
        self.register_user("seconduser", "Password123")
        with self.app.app_context():
            u1 = User.query.filter_by(username="firstuser").first()
            u2 = User.query.filter_by(username="seconduser").first()
            self.assertTrue(u1.is_admin)
            self.assertFalse(u2.is_admin)

    def test_csrf_blocks_api_without_token(self):
        self.register_user("alice", "Password123")
        self.login_user("alice", "Password123")
        resp = self.client.post("/chat", json={"message": "hello"})
        self.assertEqual(resp.status_code, 403)
        self.assertIn("CSRF", resp.get_json()["error"])

    def test_boot_id_invalidates_non_remember_session_but_keeps_remembered(self):
        self.register_user("alice", "Password123")

        # Non-remembered client
        c1 = self.app.test_client()
        self.login_user("alice", "Password123", remember=False, client=c1)
        self.assertEqual(c1.get("/conversations").status_code, 200)

        # Remembered client
        c2 = self.app.test_client()
        self.login_user("alice", "Password123", remember=True, client=c2)
        self.assertEqual(c2.get("/conversations").status_code, 200)

        # Simulate server restart by rotating SERVER_BOOT_ID
        self.app.config["SERVER_BOOT_ID"] = "new-boot-id-after-restart"

        self.assertEqual(c1.get("/conversations").status_code, 401)
        self.assertEqual(c2.get("/conversations").status_code, 200)

    def test_change_password(self):
        self.register_user("alice", "Password123")
        self.login_user("alice", "Password123")
        csrf = self.get_csrf(path="/")

        bad_curr = self.client.post(
            "/account/password",
            json={
                "current_password": "WrongPassword",
                "new_password": "NewPassword456",
                "confirm_password": "NewPassword456",
            },
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(bad_curr.status_code, 400)

        mismatch = self.client.post(
            "/account/password",
            json={
                "current_password": "Password123",
                "new_password": "NewPassword456",
                "confirm_password": "DifferentPassword",
            },
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(mismatch.status_code, 400)

        ok = self.client.post(
            "/account/password",
            json={
                "current_password": "Password123",
                "new_password": "NewPassword456",
                "confirm_password": "NewPassword456",
            },
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(ok.status_code, 200)

        self.client.get("/logout")
        fail_old = self.login_user("alice", "Password123")
        self.assertIn(b"Invalid username or password", fail_old.data)

        ok_new = self.login_user("alice", "NewPassword456")
        self.assertIn(b"Polyglot AI", ok_new.data)

    def test_rate_limiting_enforced_when_enabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_file = os.path.join(tmp, "rl.db")
            rl_app = None
            try:
                rl_app = create_app(
                    {
                        "TESTING": True,
                        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_file}",
                        "UPLOAD_FOLDER": tmp,
                        "RATELIMIT_ENABLED": True,
                        "GEMINI_API_KEY": "test-key",
                    }
                )
                limiter.reset()
                client = rl_app.test_client()
                csrf = self.extract_csrf_from_html(client.get("/login").data)
                statuses = []
                for _ in range(18):
                    r = client.post(
                        "/login",
                        data={
                            "username": "nobody",
                            "password": "badpassword",
                            "csrf_token": csrf,
                        },
                    )
                    statuses.append(r.status_code)
                    if r.status_code == 429:
                        break
                self.assertIn(429, statuses)
            finally:
                if rl_app is not None:
                    with rl_app.app_context():
                        db.session.remove()
                        db.engine.dispose()
                limiter.reset()

    def test_rate_limiting_survives_subsequent_disabled_app(self):
        with tempfile.TemporaryDirectory() as tmp:
            rl_app = None
            disabled_app = None
            try:
                rl_app = create_app(
                    {
                        "TESTING": True,
                        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{os.path.join(tmp, 'rl.db')}",
                        "UPLOAD_FOLDER": tmp,
                        "RATELIMIT_ENABLED": True,
                        "GEMINI_API_KEY": "test-key",
                    }
                )
                disabled_app = create_app(
                    {
                        "TESTING": True,
                        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{os.path.join(tmp, 'dis.db')}",
                        "UPLOAD_FOLDER": tmp,
                        "RATELIMIT_ENABLED": False,
                        "GEMINI_API_KEY": "test-key",
                    }
                )
                limiter.reset()
                client = rl_app.test_client()
                csrf = self.extract_csrf_from_html(client.get("/login").data)
                statuses = []
                for _ in range(18):
                    r = client.post(
                        "/login",
                        data={
                            "username": "nobody",
                            "password": "badpassword",
                            "csrf_token": csrf,
                        },
                    )
                    statuses.append(r.status_code)
                    if r.status_code == 429:
                        break
                self.assertIn(429, statuses)
            finally:
                for app_obj in (disabled_app, rl_app):
                    if app_obj is not None:
                        with app_obj.app_context():
                            db.session.remove()
                            db.engine.dispose()
                limiter.reset()

    def test_429_errorhandler_returns_429_for_html_and_api(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_file = os.path.join(tmp, "t429.db")
            t_app = None
            try:
                t_app = create_app(
                    {
                        "TESTING": True,
                        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_file}",
                        "UPLOAD_FOLDER": tmp,
                        "RATELIMIT_ENABLED": False,
                        "GEMINI_API_KEY": "test-key",
                    }
                )

                @t_app.route("/_test_429")
                def _t429():
                    abort(429)

                c = t_app.test_client()
                self.register_user("alice", "Password123", client=c)
                self.login_user("alice", "Password123", client=c)

                r_html = c.get("/_test_429")
                self.assertEqual(r_html.status_code, 429)

                r_api = c.get("/_test_429", headers={"Accept": "application/json"})
                self.assertEqual(r_api.status_code, 429)
                self.assertIn("Rate limit exceeded", r_api.get_json()["error"])
            finally:
                if t_app is not None:
                    with t_app.app_context():
                        db.session.remove()
                        db.engine.dispose()
