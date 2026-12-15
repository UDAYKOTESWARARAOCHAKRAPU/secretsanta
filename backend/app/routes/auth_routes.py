from flask import Blueprint, current_app, g, jsonify, request

from ..auth import (
    any_login_required,
    hash_password,
    issue_token,
    throttle,
    validate_new_password,
    verify_employee_password,
    verify_password,
)
from ..db import get_conn, query_one
from ..services.santa import audit

bp = Blueprint("auth", __name__, url_prefix="/api/auth")

INVALID = "Invalid login ID or password."


def _credentials():
    body = request.get_json(silent=True) or {}
    username = str(body.get("username", "")).strip()[:100]
    password = str(body.get("password", ""))[:200]
    return username, password


def _locked_response():
    minutes = current_app.config["LOGIN_LOCK_MINUTES"]
    return jsonify(error=f"Too many failed attempts. Try again in {minutes} minutes."), 429


@bp.post("/login")
def employee_login():
    username, password = _credentials()
    if not username or not password:
        return jsonify(error="Enter your Employee ID and password."), 400
    key = f"emp:{username.upper()}"
    if throttle.is_locked(key):
        return _locked_response()

    acct = query_one(
        """SELECT e.EmployeeId, e.EmpCode, e.FullName, c.PasswordHash, c.MustChangePassword, c.TokenVersion
           FROM dbo.Employees e JOIN dbo.EmployeeCredentials c ON c.EmployeeId = e.EmployeeId
           WHERE e.EmpCode = ?""",
        username,
    )
    if not acct or not verify_employee_password(acct, acct["EmpCode"], password):
        throttle.fail(key)
        return jsonify(error=INVALID), 401

    throttle.clear(key)
    conn = get_conn()
    conn.cursor().execute("UPDATE dbo.EmployeeCredentials SET LastLoginAt = SYSUTCDATETIME() WHERE EmployeeId = ?", acct["EmployeeId"])
    conn.commit()
    return jsonify(
        token=issue_token("employee", acct["EmployeeId"], acct["TokenVersion"]),
        role="employee",
        name=acct["FullName"],
        employeeId=acct["EmpCode"],
        mustChangePassword=bool(acct["MustChangePassword"]),
    )


@bp.post("/admin/login")
def admin_login():
    username, password = _credentials()
    if not username or not password:
        return jsonify(error="Enter your login ID and password."), 400
    key = f"admin:{username.lower()}"
    if throttle.is_locked(key):
        return _locked_response()

    acct = query_one("SELECT AdminId, Username, PasswordHash, TokenVersion FROM dbo.Admins WHERE Username = ?", username)
    if not acct or not verify_password(acct["PasswordHash"], password):
        throttle.fail(key)
        return jsonify(error=INVALID), 401

    throttle.clear(key)
    conn = get_conn()
    conn.cursor().execute("UPDATE dbo.Admins SET LastLoginAt = SYSUTCDATETIME() WHERE AdminId = ?", acct["AdminId"])
    audit(conn, f"admin:{acct['Username']}", "LOGIN")
    conn.commit()
    return jsonify(
        token=issue_token("admin", acct["AdminId"], acct["TokenVersion"]),
        role="admin",
        name=acct["Username"],
        mustChangePassword=False,
    )


@bp.get("/me")
@any_login_required
def me():
    if g.role == "admin":
        return jsonify(role="admin", name=g.admin["Username"], mustChangePassword=False)
    e = g.employee
    return jsonify(role="employee", name=e["FullName"], employeeId=e["EmpCode"], mustChangePassword=bool(e["MustChangePassword"]))


@bp.post("/change-password")
@any_login_required
def change_password():
    body = request.get_json(silent=True) or {}
    current = str(body.get("currentPassword", ""))
    new = str(body.get("newPassword", ""))
    conn = get_conn()
    cur = conn.cursor()

    if g.role == "admin":
        acct = query_one("SELECT AdminId, Username, PasswordHash, TokenVersion FROM dbo.Admins WHERE AdminId = ?", g.admin["AdminId"])
        if not verify_password(acct["PasswordHash"], current):
            return jsonify(error="Your current password is incorrect."), 400
        err = validate_new_password(new, acct["Username"])
        if err:
            return jsonify(error=err), 400
        cur.execute(
            "UPDATE dbo.Admins SET PasswordHash = ?, TokenVersion = TokenVersion + 1 WHERE AdminId = ?",
            hash_password(new), acct["AdminId"],
        )
        audit(conn, f"admin:{acct['Username']}", "CHANGE_PASSWORD")
        conn.commit()
        return jsonify(token=issue_token("admin", acct["AdminId"], acct["TokenVersion"] + 1), message="Password changed.")

    acct = query_one(
        """SELECT e.EmployeeId, e.EmpCode, c.PasswordHash, c.TokenVersion
           FROM dbo.Employees e JOIN dbo.EmployeeCredentials c ON c.EmployeeId = e.EmployeeId WHERE e.EmployeeId = ?""",
        g.employee["EmployeeId"],
    )
    if not verify_employee_password(acct, acct["EmpCode"], current):
        return jsonify(error="Your current password is incorrect."), 400
    err = validate_new_password(new, acct["EmpCode"])
    if err:
        return jsonify(error=err), 400
    cur.execute(
        """UPDATE dbo.EmployeeCredentials SET PasswordHash = ?, MustChangePassword = 0,
               PasswordChangedAt = SYSUTCDATETIME(), TokenVersion = TokenVersion + 1
           WHERE EmployeeId = ?""",
        hash_password(new), acct["EmployeeId"],
    )
    conn.commit()
    return jsonify(token=issue_token("employee", acct["EmployeeId"], acct["TokenVersion"] + 1), message="Password changed.")
