import io
import os
import re

import pyodbc
import pytest
from openpyxl import Workbook

from app import create_app
from app import db as appdb

TEST_CONN = os.environ.get("TEST_DB_CONNECTION_STRING", "")


def _ensure_test_database(conn_str: str) -> None:
    m = re.search(r"DATABASE=([^;]+);", conn_str, re.IGNORECASE)
    assert m, "TEST_DB_CONNECTION_STRING must include DATABASE=..."
    name = m.group(1)
    assert name.lower() != "game", "Refusing to run tests against the main database."
    master = conn_str.replace(m.group(0), "DATABASE=master;")
    conn = pyodbc.connect(master, autocommit=True)
    conn.cursor().execute(f"IF DB_ID(N'{name}') IS NULL CREATE DATABASE [{name}]")
    conn.close()


@pytest.fixture(scope="session")
def app():
    if not TEST_CONN:
        pytest.skip("TEST_DB_CONNECTION_STRING not configured in backend/.env")
    _ensure_test_database(TEST_CONN)
    return create_app({"DB_CONNECTION_STRING": TEST_CONN, "SECRET_KEY": "test-secret-key-that-is-long-enough-for-hs256", "TESTING": True})


@pytest.fixture(autouse=True)
def clean_db(request):
    if "app" not in request.fixturenames:
        yield
        return
    app = request.getfixturevalue("app")
    conn = appdb.connect(app.config["DB_CONNECTION_STRING"])
    cur = conn.cursor()
    for table in ("Selections", "SantaNumbers", "EmployeeCredentials", "Employees", "AuditLog"):
        cur.execute(f"DELETE FROM dbo.{table}")
    cur.execute("UPDATE dbo.Events SET Status = N'Draft', OpenedAt = NULL, ClosedAt = NULL, StartsAt = NULL, EndsAt = NULL")
    cur.execute("DELETE FROM dbo.Admins WHERE Username <> N'admin'")
    from app.auth import hash_password
    cur.execute("UPDATE dbo.Admins SET PasswordHash = ?, TokenVersion = 1", hash_password("admin@123"))
    conn.commit()
    conn.close()
    from app.auth import throttle
    throttle._failures.clear()
    yield


@pytest.fixture
def conn(app):
    c = appdb.connect(app.config["DB_CONNECTION_STRING"])
    yield c
    c.close()


@pytest.fixture
def client(app):
    return app.test_client()


def make_xlsx(rows, headers=("S.No", "Employee ID", "Employee Name")) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append(list(headers))
    for r in rows:
        ws.append(list(r))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def staff(n):
    return [(i, f"SC{i:03d}", f"Employee {i}") for i in range(1, n + 1)]


def admin_headers(client):
    r = client.post("/api/auth/admin/login", json={"username": "admin", "password": "admin@123"})
    assert r.status_code == 200, r.get_json()
    return {"Authorization": f"Bearer {r.get_json()['token']}"}


def upload(client, headers, data: bytes, endpoint="confirm"):
    return client.post(
        f"/api/admin/import/{endpoint}",
        data={"file": (io.BytesIO(data), "staff.xlsx")},
        headers=headers,
        content_type="multipart/form-data",
    )


def employee_headers(client, emp_code, new_password="Gift2026x"):
    """Log in with the initial password and complete the forced password change."""
    r = client.post("/api/auth/login", json={"username": emp_code, "password": emp_code})
    assert r.status_code == 200, r.get_json()
    h = {"Authorization": f"Bearer {r.get_json()['token']}"}
    r = client.post("/api/auth/change-password", json={"currentPassword": emp_code, "newPassword": new_password}, headers=h)
    assert r.status_code == 200, r.get_json()
    return {"Authorization": f"Bearer {r.get_json()['token']}"}
