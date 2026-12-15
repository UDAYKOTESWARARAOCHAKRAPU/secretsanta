import io

from openpyxl import load_workbook

from tests.conftest import admin_headers, employee_headers, make_xlsx, staff, upload


def _open_event(client, ah, n=4):
    assert upload(client, ah, make_xlsx(staff(n))).status_code == 200
    assert client.post("/api/admin/event/status", json={"status": "Open"}, headers=ah).status_code == 200


def test_admin_login_and_wrong_password(client):
    assert client.post("/api/auth/admin/login", json={"username": "admin", "password": "nope"}).status_code == 401
    assert admin_headers(client)


def test_login_lockout_after_repeated_failures(client):
    for _ in range(5):
        client.post("/api/auth/admin/login", json={"username": "admin", "password": "bad"})
    r = client.post("/api/auth/admin/login", json={"username": "admin", "password": "admin@123"})
    assert r.status_code == 429


def test_routes_are_role_protected(client):
    ah = admin_headers(client)
    _open_event(client, ah)
    eh = employee_headers(client, "SC001")
    assert client.get("/api/admin/summary").status_code == 401
    assert client.get("/api/admin/summary", headers=eh).status_code == 403
    assert client.get("/api/admin/export", headers=eh).status_code == 403
    assert client.get("/api/employee/me", headers=ah).status_code == 403
    assert client.get("/api/employee/me", headers={"Authorization": "Bearer forged"}).status_code == 401


def test_import_preview_shows_rows_and_errors_without_saving(client):
    ah = admin_headers(client)
    r = upload(client, ah, make_xlsx([(1, "SC001", "A"), (1, "SC001", "B"), (3, "SC003", "C")]), "preview")
    body = r.get_json()
    assert r.status_code == 200 and body["canImport"] is False and body["errorCount"] == 2
    assert client.get("/api/admin/summary", headers=ah).get_json()["total"] == 0
    r = upload(client, ah, make_xlsx([(1, "SC001", "A"), (1, "SC001", "B"), (3, "SC003", "C")]))
    assert r.status_code == 400


def test_unreadable_csv_upload_rejected(client):
    ah = admin_headers(client)
    r = client.post("/api/admin/import/preview", data={"file": (io.BytesIO(b"a,b"), "x.csv")},
                    headers=ah, content_type="multipart/form-data")
    assert r.status_code == 400 and "employee columns" in r.get_json()["error"]


def test_first_login_forces_password_change(client):
    ah = admin_headers(client)
    _open_event(client, ah)
    r = client.post("/api/auth/login", json={"username": "SC002", "password": "SC002"})
    assert r.get_json()["mustChangePassword"] is True
    h = {"Authorization": f"Bearer {r.get_json()['token']}"}
    assert client.get("/api/employee/numbers", headers=h).get_json()["code"] == "PASSWORD_CHANGE_REQUIRED"
    weak = client.post("/api/auth/change-password", json={"currentPassword": "SC002", "newPassword": "short"}, headers=h)
    assert weak.status_code == 400
    eh = employee_headers(client, "SC003")
    assert client.get("/api/employee/numbers", headers=eh).status_code == 200
    # Old password no longer works; new one does.
    assert client.post("/api/auth/login", json={"username": "SC003", "password": "SC003"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "SC003", "password": "Gift2026x"}).status_code == 200


def test_full_employee_flow_and_confidentiality(client):
    ah = admin_headers(client)
    _open_event(client, ah)
    eh = employee_headers(client, "SC001")

    board = client.get("/api/employee/numbers", headers=eh).get_json()
    assert all(set(n) == {"number", "status"} for n in board["numbers"])  # no recipient data leaks
    pick = next(n["number"] for n in board["numbers"] if n["status"] == "available")

    r = client.post("/api/employee/select", json={"number": pick}, headers=eh)
    sel = r.get_json()["selection"]
    assert r.status_code == 200 and sel["number"] == pick and sel["recipientEmployeeId"] != "SC001"

    # Second pick refused; selection persists across logins.
    assert client.post("/api/employee/select", json={"number": pick}, headers=eh).status_code == 409
    me = client.get("/api/employee/me", headers=eh).get_json()
    assert me["selection"]["recipientEmployeeId"] == sel["recipientEmployeeId"]

    # Another employee sees the number as taken, never who it maps to.
    eh2 = employee_headers(client, "SC002")
    other_board = client.get("/api/employee/numbers", headers=eh2).get_json()["numbers"]
    assert {"number": pick, "status": "taken"} in other_board
    assert client.get("/api/employee/me", headers=eh2).get_json()["selection"] is None

    # Admin sees it in the summary and the export.
    s = client.get("/api/admin/summary", headers=ah).get_json()
    assert (s["total"], s["completed"], s["pending"]) == (4, 1, 3)
    wb = load_workbook(io.BytesIO(client.get("/api/admin/export", headers=ah).data))
    ws = wb.active
    assert [c.value for c in ws[1]] == ["S.No", "Employee ID", "Employee Name", "Selected Number",
                                        "Gift Recipient ID", "Gift Recipient Name"]
    row = [c.value for c in ws[2]]
    assert row[:4] == [1, "SC001", "Employee 1", pick] and row[4] == sel["recipientEmployeeId"]
    assert ws.max_row == 5


def test_admin_reset_selection_lets_employee_pick_again(client):
    ah = admin_headers(client)
    _open_event(client, ah)
    eh = employee_headers(client, "SC001")
    pick = next(n["number"] for n in client.get("/api/employee/numbers", headers=eh).get_json()["numbers"]
                if n["status"] == "available")
    client.post("/api/employee/select", json={"number": pick}, headers=eh)
    emp_id = next(r["id"] for r in client.get("/api/admin/assignments", headers=ah).get_json()["records"]
                  if r["employeeId"] == "SC001")
    assert client.post(f"/api/admin/selections/{emp_id}/reset", headers=ah).status_code == 200
    assert client.get("/api/employee/me", headers=eh).get_json()["selection"] is None


def test_password_reset_invalidates_existing_session(client):
    ah = admin_headers(client)
    _open_event(client, ah)
    eh = employee_headers(client, "SC004")
    emp_id = next(r["id"] for r in client.get("/api/admin/assignments", headers=ah).get_json()["records"]
                  if r["employeeId"] == "SC004")
    assert client.post(f"/api/admin/employees/{emp_id}/reset-password", headers=ah).status_code == 200
    assert client.get("/api/employee/me", headers=eh).status_code == 401
    r = client.post("/api/auth/login", json={"username": "SC004", "password": "SC004"})
    assert r.status_code == 200 and r.get_json()["mustChangePassword"] is True


def test_destructive_admin_actions_need_typed_confirmation(client):
    ah = admin_headers(client)
    _open_event(client, ah)
    assert client.post("/api/admin/selections/reset-all", json={}, headers=ah).status_code == 400
    assert client.post("/api/admin/selections/reset-all", json={"confirm": "RESET"}, headers=ah).status_code == 200
    assert client.delete("/api/admin/employees", json={"confirm": "nope"}, headers=ah).status_code == 400
    assert client.delete("/api/admin/employees", json={"confirm": "DELETE"}, headers=ah).status_code == 200
    assert client.get("/api/admin/summary", headers=ah).get_json()["total"] == 0


def test_cannot_open_event_without_employees(client):
    ah = admin_headers(client)
    r = client.post("/api/admin/event/status", json={"status": "Open"}, headers=ah)
    assert r.status_code == 409


def test_upload_accepts_xls_and_csv_and_misnamed_files(client):
    import os
    ah = admin_headers(client)
    with open(os.path.join(os.path.dirname(__file__), "fixtures", "employees.xls"), "rb") as f:
        xls = f.read()
    for data, name in [(xls, "staff.xls"), (b"S.No,Employee ID,Employee Name\n1,A1,X\n2,A2,Y\n3,A3,Z\n", "staff.csv"),
                       (make_xlsx(staff(3)), "renamed.xls")]:
        r = client.post("/api/admin/import/preview", data={"file": (io.BytesIO(data), name)},
                        headers=ah, content_type="multipart/form-data")
        assert r.status_code == 200 and r.get_json()["canImport"], (name, r.get_json())
    r = client.post("/api/admin/import/confirm", data={"file": (io.BytesIO(xls), "staff.xls")},
                    headers=ah, content_type="multipart/form-data")
    assert r.status_code == 200 and r.get_json()["imported"] == 12


def test_upload_rejects_non_spreadsheet_extensions(client):
    ah = admin_headers(client)
    r = client.post("/api/admin/import/preview", data={"file": (io.BytesIO(b"x"), "staff.pdf")},
                    headers=ah, content_type="multipart/form-data")
    assert r.status_code == 400 and ".xls" in r.get_json()["error"]


def test_admin_schedule_endpoint_and_employee_sees_it(client):
    ah = admin_headers(client)
    assert upload(client, ah, make_xlsx(staff(4))).status_code == 200
    r = client.put("/api/admin/event/schedule", json={"startsAt": "2099-01-01T09:00:00+05:30", "endsAt": "2099-01-02T18:00:00.000Z"}, headers=ah)
    assert r.status_code == 200, r.get_json()
    assert r.get_json() == {"state": "Scheduled", "startsAt": "2099-01-01T03:30:00Z", "endsAt": "2099-01-02T18:00:00Z"}

    eh = employee_headers(client, "SC001")
    ev = client.get("/api/employee/me", headers=eh).get_json()["event"]
    assert ev["status"] == "Scheduled" and ev["startsAt"] == "2099-01-01T03:30:00Z"
    assert client.post("/api/employee/select", json={"number": 1}, headers=eh).status_code == 409

    bad = client.put("/api/admin/event/schedule", json={"startsAt": "2099-01-01T09:00:00"}, headers=ah)
    assert bad.status_code == 400  # no time zone
    cleared = client.put("/api/admin/event/schedule", json={"startsAt": None, "endsAt": None}, headers=ah).get_json()
    assert cleared["state"] == "Open" and cleared["startsAt"] is None
