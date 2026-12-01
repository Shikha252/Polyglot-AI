import os
import re
import tempfile
import unittest

os.environ["POLYGLOT_SKIP_AUTO_APP"] = "1"

from app import create_app
from extensions import db, limiter


class BasePolyglotTestCase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.db_path = os.path.join(self.tmpdir.name, "test.db")
        self.upload_dir = os.path.join(self.tmpdir.name, "uploads")
        os.makedirs(self.upload_dir, exist_ok=True)

        self.app = None
        self.addCleanup(self._dispose_db)
        self.app = create_app(
            {
                "TESTING": True,
                "SQLALCHEMY_DATABASE_URI": f"sqlite:///{self.db_path}",
                "UPLOAD_FOLDER": self.upload_dir,
                "RATELIMIT_ENABLED": False,
                "GEMINI_API_KEY": "test-dummy-key",
                "SECRET_KEY": "test-secret-key-for-unit-tests",
            }
        )
        limiter.reset()
        self.client = self.app.test_client()

    def _dispose_db(self):
        if getattr(self, "app", None) is not None:
            with self.app.app_context():
                db.session.remove()
                db.engine.dispose()

    @staticmethod
    def extract_csrf_from_html(html_bytes):
        html = html_bytes.decode("utf-8", errors="ignore")
        m = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
        if m:
            return m.group(1)
        m = re.search(r'name="csrf-token"\s+content="([^"]+)"', html)
        return m.group(1) if m else ""

    def get_csrf(self, client=None, path="/login"):
        c = client or self.client
        resp = c.get(path)
        return self.extract_csrf_from_html(resp.data)

    def register_user(self, username, password, client=None):
        c = client or self.client
        csrf = self.get_csrf(c, "/register")
        return c.post(
            "/register",
            data={"username": username, "password": password, "csrf_token": csrf},
            follow_redirects=True,
        )

    def login_user(self, username, password, remember=False, client=None):
        c = client or self.client
        csrf = self.get_csrf(c, "/login")
        payload = {"username": username, "password": password, "csrf_token": csrf}
        if remember:
            payload["remember"] = "on"
        return c.post("/login", data=payload, follow_redirects=True)
