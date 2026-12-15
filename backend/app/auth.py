import hmac
import threading
import time
from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from flask import current_app, g, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash

from .db import query_one

PASSWORD_MIN_LENGTH = 8


def hash_password(password: str) -> str:
    return generate_password_hash(password, method="scrypt")


def verify_password(stored_hash: str, password: str) -> bool:
    return check_password_hash(stored_hash, password)


def verify_employee_password(cred: dict, emp_code: str, password: str) -> bool:
    """Employees start with their Employee ID as password (PasswordHash is NULL until changed)."""
    if cred["PasswordHash"] is None:
        return hmac.compare_digest(password.encode(), emp_code.encode())
    return verify_password(cred["PasswordHash"], password)


def validate_new_password(new_password: str, username: str) -> str | None:
    if not isinstance(new_password, str) or len(new_password) < PASSWORD_MIN_LENGTH:
        return f"Password must be at least {PASSWORD_MIN_LENGTH} characters."
    if len(new_password) > 128:
        return "Password must be at most 128 characters."
    if new_password.strip().lower() == (username or "").strip().lower():
        return "Password cannot be the same as your login ID."
    if not any(c.isalpha() for c in new_password) or not any(c.isdigit() for c in new_password):
        return "Password must contain at least one letter and one number."
    return None


def issue_token(role: str, subject_id: int, token_version: int) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(subject_id),
        "role": role,
        "tv": token_version,
        "iat": now,
        "exp": now + timedelta(hours=current_app.config["JWT_HOURS"]),
    }
    return jwt.encode(payload, current_app.config["SECRET_KEY"], algorithm="HS256")


def _decode_request_token():
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return None
    try:
        return jwt.decode(header[7:], current_app.config["SECRET_KEY"], algorithms=["HS256"])
    except jwt.PyJWTError:
        return None


def _unauthorized(msg="Please sign in again."):
    return jsonify(error=msg), 401


def login_required(role: str, allow_password_change: bool = False):
    """Role-based guard. Re-checks the account in the database on every request so that
    password resets, re-imports and deleted accounts invalidate old tokens immediately."""

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            claims = _decode_request_token()
            if not claims:
                return _unauthorized()
            if claims.get("role") != role:
                return jsonify(error="You do not have access to this resource."), 403
            subject_id = int(claims["sub"])
            if role == "admin":
                acct = query_one(
                    "SELECT AdminId, Username, TokenVersion FROM dbo.Admins WHERE AdminId = ?", subject_id
                )
                if not acct or acct["TokenVersion"] != claims.get("tv"):
                    return _unauthorized()
                g.admin = acct
            else:
                acct = query_one(
                    """SELECT e.EmployeeId, e.EventId, e.EmpCode, e.FullName, e.SerialNo,
                              c.MustChangePassword, c.TokenVersion
                       FROM dbo.Employees e JOIN dbo.EmployeeCredentials c ON c.EmployeeId = e.EmployeeId
                       WHERE e.EmployeeId = ?""",
                    subject_id,
                )
                if not acct or acct["TokenVersion"] != claims.get("tv"):
                    return _unauthorized()
                if acct["MustChangePassword"] and not allow_password_change:
                    return jsonify(error="You must change your password first.", code="PASSWORD_CHANGE_REQUIRED"), 403
                g.employee = acct
            g.role = role
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def any_login_required(fn):
    """For endpoints both roles share (change password, whoami)."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        claims = _decode_request_token()
        if not claims or claims.get("role") not in ("admin", "employee"):
            return _unauthorized()
        guarded = login_required(claims["role"], allow_password_change=True)(fn)
        return guarded(*args, **kwargs)

    return wrapper


class LoginThrottle:
    """In-process brute-force protection: lock an account after repeated failures."""

    def __init__(self):
        self._lock = threading.Lock()
        self._failures: dict[str, list[float]] = {}

    def _window(self):
        return current_app.config["LOGIN_LOCK_MINUTES"] * 60

    def is_locked(self, key: str) -> bool:
        now = time.time()
        with self._lock:
            attempts = [t for t in self._failures.get(key, []) if now - t < self._window()]
            self._failures[key] = attempts
            return len(attempts) >= current_app.config["LOGIN_MAX_FAILURES"]

    def fail(self, key: str):
        with self._lock:
            self._failures.setdefault(key, []).append(time.time())

    def clear(self, key: str):
        with self._lock:
            self._failures.pop(key, None)


throttle = LoginThrottle()
