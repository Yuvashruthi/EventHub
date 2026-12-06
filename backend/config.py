import os

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


class Config:
    # IMPORTANT: set a real SECRET_KEY via environment variable in production.
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-me")
    DATABASE = os.path.join(BASE_DIR, "database", "eventhub.db")
    SCHEMA = os.path.join(BASE_DIR, "database", "schema.sql")
    UPLOAD_FOLDER = os.path.join(BASE_DIR, "frontend", "static", "uploads")

    # Upload security: 5 MB limit + allowed image types
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024
    ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif"}

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
