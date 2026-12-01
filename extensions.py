import re
import threading
import time
from collections import defaultdict, deque
from functools import wraps

from flask import current_app, has_app_context, jsonify, request
from flask_login import LoginManager
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()
login_manager = LoginManager()
login_manager.login_view = "auth.login"


class _FallbackLimiter:
    """Thread-safe in-memory sliding-window rate limiter used if Flask-Limiter is absent."""

    _PERIODS = {
        "second": 1,
        "seconds": 1,
        "sec": 1,
        "minute": 60,
        "minutes": 60,
        "min": 60,
        "hour": 3600,
        "hours": 3600,
        "day": 86400,
        "days": 86400,
    }

    def __init__(self):
        self._lock = threading.Lock()
        self._hits = defaultdict(deque)
        self.enabled = True

    def init_app(self, app):
        self.enabled = bool(app.config.get("RATELIMIT_ENABLED", True))

    def reset(self):
        with self._lock:
            self._hits.clear()

    @classmethod
    def _parse_limit(cls, limit_str):
        match = re.match(
            r"^\s*(\d+)\s*(?:/|per)\s*(\w+)\s*$", str(limit_str), re.IGNORECASE
        )
        if not match:
            return 60, 60
        count = max(1, int(match.group(1)))
        unit = match.group(2).lower()
        window = cls._PERIODS.get(unit, 60)
        return count, window

    def limit(self, limit_value, methods=None, key_func=None):
        max_calls, window = self._parse_limit(limit_value)
        allowed_methods = {m.upper() for m in methods} if methods else None

        def decorator(fn):
            @wraps(fn)
            def wrapper(*args, **kwargs):
                if not current_app.config.get("RATELIMIT_ENABLED", self.enabled):
                    return fn(*args, **kwargs)
                if allowed_methods and request.method.upper() not in allowed_methods:
                    return fn(*args, **kwargs)

                client_key = (
                    key_func()
                    if key_func
                    else (request.remote_addr or "127.0.0.1")
                )
                bucket_key = f"{request.endpoint}:{request.method}:{client_key}"
                now = time.monotonic()

                with self._lock:
                    dq = self._hits[bucket_key]
                    cutoff = now - window
                    while dq and dq[0] <= cutoff:
                        dq.popleft()
                    if len(dq) >= max_calls:
                        retry_after = max(1, int(dq[0] + window - now))
                        resp = jsonify(
                            {
                                "error": "Rate limit exceeded. Please wait before trying again.",
                                "retry_after": retry_after,
                            }
                        )
                        resp.status_code = 429
                        resp.headers["Retry-After"] = str(retry_after)
                        return resp
                    dq.append(now)

                return fn(*args, **kwargs)

            return wrapper

        return decorator


try:
    from flask_limiter import Limiter
    from flask_limiter.util import get_remote_address

    class _SafeLimiter(Limiter):
        """Limiter subclass with per-app enabled resolution and safe reset()."""

        def __init__(self, *args, **kwargs):
            self._enabled = True
            self._initializing_app = None
            super().__init__(*args, **kwargs)

        @property
        def enabled(self) -> bool:
            if getattr(self, "_initializing_app", None) is not None:
                return bool(
                    self._initializing_app.config.get("RATELIMIT_ENABLED", self._enabled)
                )
            if has_app_context():
                return bool(current_app.config.get("RATELIMIT_ENABLED", self._enabled))
            return getattr(self, "_enabled", True)

        @enabled.setter
        def enabled(self, value: bool) -> None:
            self._enabled = bool(value)

        def init_app(self, app) -> None:
            prev = getattr(self, "_initializing_app", None)
            self._initializing_app = app
            try:
                super().init_app(app)
            finally:
                self._initializing_app = prev

        def reset(self) -> None:
            if getattr(self, "_storage", None) is None:
                return
            super().reset()

    limiter = _SafeLimiter(
        key_func=get_remote_address,
        default_limits=[],
        storage_uri="memory://",
    )
    HAS_FLASK_LIMITER = True
except ImportError:
    limiter = _FallbackLimiter()
    HAS_FLASK_LIMITER = False
