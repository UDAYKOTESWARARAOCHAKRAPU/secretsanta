from flask import Blueprint, g, jsonify, request

from ..auth import login_required
from ..db import get_conn, query_one
from ..services import santa

bp = Blueprint("employee", __name__, url_prefix="/api/employee")


def _event():
    return query_one("SELECT EventId, Name, Status, StartsAt, EndsAt FROM dbo.Events WHERE EventId = ?", g.employee["EventId"])


def _iso(dt):
    return dt.isoformat() + "Z" if dt else None


def _selection_json(sel):
    if not sel:
        return None
    return {
        "number": sel["number"],
        "recipientEmployeeId": sel["recipientEmployeeId"],
        "recipientName": sel["recipientName"],
        "selectedAt": sel["selectedAt"].isoformat() + "Z" if sel["selectedAt"] else None,
    }


@bp.get("/me")
@login_required("employee")
def me():
    event = _event()
    e = g.employee
    return jsonify(
        name=e["FullName"],
        employeeId=e["EmpCode"],
        event={
            "name": event["Name"],
            "status": santa.effective_status(event),
            "startsAt": _iso(event["StartsAt"]),
            "endsAt": _iso(event["EndsAt"]),
            "serverTime": _iso(santa.utcnow()),
        },
        selection=_selection_json(santa.my_selection(get_conn(), e["EmployeeId"])),
    )


@bp.get("/numbers")
@login_required("employee")
def numbers():
    board = santa.number_board(get_conn(), g.employee["EventId"], g.employee["EmployeeId"])
    return jsonify(
        numbers=board,
        availableCount=sum(1 for n in board if n["status"] == "available"),
        takenCount=sum(1 for n in board if n["status"] == "taken"),
    )


@bp.post("/select")
@login_required("employee")
def select():
    body = request.get_json(silent=True) or {}
    number = body.get("number")
    if isinstance(number, bool) or not isinstance(number, int):
        return jsonify(error="Choose a valid number."), 400
    sel = santa.select_number(get_conn(), g.employee["EventId"], g.employee["EmployeeId"], number)
    return jsonify(selection=_selection_json(sel))
