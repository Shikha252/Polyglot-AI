import datetime
import os
import secrets
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def load_or_create_secret_key():
    key = os.getenv("SECRET_KEY")
    if key:
        return key
    secret_file = os.path.join(BASE_DIR, ".secret_key")
    if os.path.exists(secret_file):
        with open(secret_file, "r", encoding="utf-8") as fh:
            key = fh.read().strip()
    if not key:
        key = secrets.token_hex(32)
        with open(secret_file, "w", encoding="utf-8") as fh:
            fh.write(key)
    return key


DEFAULT_GEMINI_API_VERSION = "v1beta"
GEMINI_API_VERSION = (
    os.getenv("GEMINI_API_VERSION", DEFAULT_GEMINI_API_VERSION).strip()
    or DEFAULT_GEMINI_API_VERSION
)

PREFERRED_GEMINI_MODELS = [
    "gemini-flash-lite-latest",
    "gemini-flash-latest",
    "gemini-3.8-flash",
]

LANGUAGE_NAMES = {
    "auto": "the same language as the user's message",
    "en": "English",
    "hi": "Hindi",
    "fr": "French",
    "de": "German",
    "ta": "Tamil",
}

DETECTED_LANGUAGE_NAMES = {
    "en": "English",
    "hi": "Hindi",
    "fr": "French",
    "de": "German",
    "ta": "Tamil",
    "es": "Spanish",
    "pt": "Portuguese",
    "it": "Italian",
    "ja": "Japanese",
    "ko": "Korean",
    "zh-cn": "Chinese",
    "zh-tw": "Chinese",
    "ar": "Arabic",
    "ru": "Russian",
    "bn": "Bengali",
    "mr": "Marathi",
    "te": "Telugu",
    "gu": "Gujarati",
    "pa": "Punjabi",
    "ur": "Urdu",
}

ALLOWED_EXT = {"pdf", "txt"}


class Config:
    SECRET_KEY = load_or_create_secret_key()
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
    GEMINI_API_VERSION = GEMINI_API_VERSION
    UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URI", "sqlite:///" + os.path.join(BASE_DIR, "app.db")
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    TEMPLATES_AUTO_RELOAD = True
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024  # 10 MB upload limit
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = datetime.timedelta(days=30)
    REMEMBER_COOKIE_DURATION = datetime.timedelta(days=30)
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    SERVER_BOOT_ID = secrets.token_hex(8)
    RATELIMIT_ENABLED = os.getenv("RATELIMIT_ENABLED", "true").lower() == "true"
    RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI", "memory://")
