import os
import secrets
import warnings

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env"))


class Config:
    # ODBC connection string for SQL Server, e.g.
    # DRIVER={ODBC Driver 18 for SQL Server};SERVER=(localdb)\MSSQLLocalDB;DATABASE=game;UID=sa;PWD={secret};TrustServerCertificate=yes;
    DB_CONNECTION_STRING = os.environ.get("DB_CONNECTION_STRING", "")

    SECRET_KEY = os.environ.get("SECRET_KEY") or ""
    JWT_HOURS = int(os.environ.get("JWT_HOURS", "8"))

    INITIAL_ADMIN_USERNAME = os.environ.get("INITIAL_ADMIN_USERNAME", "admin")
    INITIAL_ADMIN_PASSWORD = os.environ.get("INITIAL_ADMIN_PASSWORD", "admin@123")
    DEFAULT_EVENT_NAME = os.environ.get("DEFAULT_EVENT_NAME", "SCERT Secret Santa")

    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB upload cap
    LOGIN_MAX_FAILURES = int(os.environ.get("LOGIN_MAX_FAILURES", "5"))
    LOGIN_LOCK_MINUTES = int(os.environ.get("LOGIN_LOCK_MINUTES", "15"))


def resolve_secret_key(value: str) -> str:
    if value:
        return value
    warnings.warn(
        "SECRET_KEY is not set; using a random key. All sessions end when the server restarts.",
        RuntimeWarning,
    )
    return secrets.token_urlsafe(48)
