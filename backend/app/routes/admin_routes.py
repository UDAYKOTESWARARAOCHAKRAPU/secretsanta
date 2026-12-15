import os
import re
from datetime import datetime, timezone

from flask import Blueprint, Response, current_app, g, jsonify, request

from ..auth import login_required
from ..db import get_conn, query, query_one
from ..services import santa
from ..services.exporter import build_export
from ..services.importer import SUPPORTED_EXTENSIONS, ImportFileError, parse_employee_workbook

bp = Blueprint("admin", __name__, url_prefix="/api/admin")


def _actor():
    return f"admin:{g.admin['Username']}"


def _event():
    return santa.current_event(get_conn(), current_app.config["DEFAULT_EVENT_NAME"])


def _iso(dt):
    return dt.isoformat() + "Z" if dt else None


def _uploaded_workbook() -> bytes:
    f = request.files.get("file")
    if f is None or not f.filename:
        raise ImportFileError("Choose an Excel or CSV file to upload.")
    if os.path.splitext(f.filename)[1].lower() not in SUPPORTED_EXTENSIONS:
        raise ImportFileError("Upload an Excel file (.xlsx, .xls, .xlsm, .xlsb) or a .csv file.")
    data = f.read()
    if not data:
        raise ImportFileError("The uploaded file is empty.")
    return data


@bp.errorhandler(ImportFileError)
def _import_error(exc):
    return jsonify(error=str(exc)), 400


@bp.get("/summary")
@login_required("admin")
def summary():
    event = _event()
    s = santa.summary(get_conn(), event["EventId"])
    return jsonify(
        event={
            "name": event["Name"], "status": event["Status"], "state": santa.effective_status(event),
            "openedAt": _iso(event["OpenedAt"]), "closedAt": _iso(event["ClosedAt"]),
            "startsAt": _iso(event["StartsAt"]), "endsAt": _iso(event["EndsAt"]),
            "serverTime": _iso(santa.utcnow()),
        },
        **s,
    )


@bp.get("/assignments")
@login_required("admin")
def assignments():
    records = santa.assignments(get_conn(), _event()["EventId"])
    for r in records:
        r["selectedAt"] = _iso(r["selectedAt"])
        r["lastLoginAt"] = _iso(r["lastLoginAt"])
        r["mustChangePassword"] = bool(r["mustChangePassword"])
    return jsonify(records=records)


@bp.post("/import/preview")
@login_required("admin")
def import_preview():
    result = parse_employee_workbook(_uploaded_workbook())
    has_selections = santa.summary(get_conn(), _event()["EventId"])["completed"] > 0
    result["blockedBySelections"] = has_selections
    return jsonify(result)


@bp.post("/import/confirm")
@login_required("admin")
def import_confirm():
    result = parse_employee_workbook(_uploaded_workbook())
    if not result["canImport"]:
        return jsonify(error="The file has validation errors. Fix them and upload again.", preview=result), 400
    count = santa.import_employees(get_conn(), _event()["EventId"], result["rows"], _actor())
    return jsonify(imported=count, message=f"{count} employee accounts created.")


@bp.post("/event/status")
@login_required("admin")
def event_status():
    status = (request.get_json(silent=True) or {}).get("status")
    event = santa.set_event_status(get_conn(), _event()["EventId"], status, _actor())
    return jsonify(status=event["Status"], state=santa.effective_status(event))


def _parse_when(value, label):
    """ISO-8601 from the browser (with Z or offset) -> naive UTC; empty -> None."""
    if value in (None, ""):
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        raise santa.SantaError(f"The {label} is not a valid date and time.")
    if dt.tzinfo is None:
        raise santa.SantaError(f"The {label} must include a time zone.")
    return dt.astimezone(timezone.utc).replace(tzinfo=None, microsecond=0)


@bp.put("/event/schedule")
@login_required("admin")
def event_schedule():
    body = request.get_json(silent=True) or {}
    starts = _parse_when(body.get("startsAt"), "start date")
    ends = _parse_when(body.get("endsAt"), "end date")
    event = santa.set_schedule(get_conn(), _event()["EventId"], starts, ends, _actor())
    return jsonify(state=santa.effective_status(event), startsAt=_iso(event["StartsAt"]), endsAt=_iso(event["EndsAt"]))


@bp.put("/event")
@login_required("admin")
def event_rename():
    name = (request.get_json(silent=True) or {}).get("name", "")
    santa.rename_event(get_conn(), _event()["EventId"], str(name), _actor())
    return jsonify(message="Event renamed.")


@bp.post("/selections/<int:employee_id>/reset")
@login_required("admin")
def reset_one(employee_id):
    if not santa.reset_selection(get_conn(), _event()["EventId"], employee_id, _actor()):
        return jsonify(error="That employee has no selection to reset."), 404
    return jsonify(message="Selection reset. The employee can pick again.")


def _confirmed(word):
    return (request.get_json(silent=True) or {}).get("confirm") == word


@bp.post("/selections/reset-all")
@login_required("admin")
def reset_all():
    if not _confirmed("RESET"):
        return jsonify(error="Type RESET to confirm."), 400
    count = santa.reset_all_selections(get_conn(), _event()["EventId"], _actor(), reshuffle_numbers=True)
    return jsonify(message=f"Cleared {count} selections and reshuffled the numbers.")


@bp.post("/reshuffle")
@login_required("admin")
def reshuffle():
    santa.reshuffle(get_conn(), _event()["EventId"], _actor())
    return jsonify(message="Numbers reshuffled.")


@bp.post("/employees/<int:employee_id>/reset-password")
@login_required("admin")
def reset_password(employee_id):
    conn = get_conn()
    emp = query_one("SELECT EmpCode FROM dbo.Employees WHERE EmployeeId = ?", employee_id)
    if not emp:
        return jsonify(error="Employee not found."), 404
    conn.cursor().execute(
        """UPDATE dbo.EmployeeCredentials SET PasswordHash = NULL, MustChangePassword = 1,
               TokenVersion = TokenVersion + 1 WHERE EmployeeId = ?""",
        employee_id,
    )
    santa.audit(conn, _actor(), "RESET_PASSWORD", f"Password reset for {emp['EmpCode']}")
    conn.commit()
    return jsonify(message=f"Password reset. {emp['EmpCode']} can sign in with their Employee ID as the password.")


@bp.delete("/employees")
@login_required("admin")
def wipe():
    if not _confirmed("DELETE"):
        return jsonify(error="Type DELETE to confirm."), 400
    santa.wipe_employees(get_conn(), _event()["EventId"], _actor())
    return jsonify(message="All employee data deleted.")


@bp.get("/audit")
@login_required("admin")
def audit_log():
    records = query("SELECT TOP 100 Actor, Action, Details, CreatedAt FROM dbo.AuditLog ORDER BY AuditId DESC")
    return jsonify(records=[
        {"actor": r["Actor"], "action": r["Action"], "details": r["Details"], "at": _iso(r["CreatedAt"])} for r in records
    ])


@bp.get("/export")
@login_required("admin")
def export():
    event = _event()
    data = build_export(event["Name"], santa.assignments(get_conn(), event["EventId"]))
    slug = re.sub(r"[^A-Za-z0-9]+", "_", event["Name"]).strip("_") or "SecretSanta"
    filename = f"{slug}_{datetime.now():%Y%m%d_%H%M}.xlsx"
    santa.audit(get_conn(), _actor(), "EXPORT", filename)
    get_conn().commit()
    return Response(
        data,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
