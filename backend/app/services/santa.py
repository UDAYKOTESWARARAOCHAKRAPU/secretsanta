"""Secret Santa domain logic. Every function takes an open pyodbc connection and
commits its own transaction, so it can be used from Flask routes and from tests."""
import secrets
from datetime import datetime, timezone

import pyodbc

from ..db import rows

_rng = secrets.SystemRandom()


class SantaError(Exception):
    def __init__(self, message: str, status: int = 400, code: str = "BAD_REQUEST"):
        super().__init__(message)
        self.message, self.status, self.code = message, status, code


def _fetch(conn, sql, *params):
    cur = conn.cursor()
    cur.execute(sql, *params)
    return rows(cur)


def _fetch_one(conn, sql, *params):
    result = _fetch(conn, sql, *params)
    return result[0] if result else None


def audit(conn, actor: str, action: str, details: str | None = None) -> None:
    conn.cursor().execute(
        "INSERT INTO dbo.AuditLog (Actor, Action, Details) VALUES (?, ?, ?)", actor, action, (details or "")[:500]
    )


# ---------------------------------------------------------------- event

def current_event(conn, default_name: str = "SCERT Secret Santa") -> dict:
    event = _fetch_one(conn, "SELECT TOP 1 * FROM dbo.Events ORDER BY EventId")
    if event is None:
        conn.cursor().execute("INSERT INTO dbo.Events (Name) VALUES (?)", default_name)
        conn.commit()
        event = _fetch_one(conn, "SELECT TOP 1 * FROM dbo.Events ORDER BY EventId")
    return event


def _lock_event(conn, event_id: int) -> dict:
    """Take an exclusive lock on the event row for the rest of the transaction.
    Every state-changing operation goes through this, so picks are fully serialized."""
    event = _fetch_one(conn, "SELECT * FROM dbo.Events WITH (UPDLOCK, HOLDLOCK) WHERE EventId = ?", event_id)
    if event is None:
        raise SantaError("Event not found.", 404, "NOT_FOUND")
    return event


def utcnow() -> datetime:
    """Naive UTC 'now', matching how DATETIME2 values are stored."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def effective_status(event: dict, now: datetime | None = None) -> str:
    """What employees actually experience right now:
    Draft (not enabled) · Scheduled (enabled, start time not reached) · Open · Closed (closed by admin or end time passed)."""
    now = now or utcnow()
    if event["Status"] == "Draft":
        return "Draft"
    if event["Status"] == "Closed":
        return "Closed"
    if event.get("StartsAt") and now < event["StartsAt"]:
        return "Scheduled"
    if event.get("EndsAt") and now >= event["EndsAt"]:
        return "Closed"
    return "Open"


def _require_employees(conn, event_id):
    count = _fetch_one(conn, "SELECT COUNT(*) AS n FROM dbo.SantaNumbers WHERE EventId = ?", event_id)["n"]
    if count < 3:
        raise SantaError("Upload at least 3 employees first.", 409, "NO_EMPLOYEES")


def set_event_status(conn, event_id: int, status: str, actor: str) -> dict:
    """Admin override. 'Open' = open right now (moves a future start to now and clears an end time
    that has already passed); 'Closed' = close right now (a later end time is moved to now); 'Draft' = disable."""
    if status not in ("Draft", "Open", "Closed"):
        raise SantaError("Invalid status.")
    try:
        event = _lock_event(conn, event_id)
        now = utcnow().replace(microsecond=0)  # stored as DATETIME2(0): avoid rounding up
        starts, ends = event.get("StartsAt"), event.get("EndsAt")
        if status == "Open":
            _require_employees(conn, event_id)
            if starts and starts > now:
                starts = now
            if ends and ends <= now:
                ends = None
        elif status == "Closed":
            # Closing early: the window ends now (a start that hadn't come yet is dropped).
            if ends and ends > now:
                ends = now
            if starts and (starts > now or (ends and starts >= ends)):
                starts = None
        conn.cursor().execute(
            """UPDATE dbo.Events SET Status = ?, StartsAt = ?, EndsAt = ?,
                   OpenedAt = CASE WHEN ? = N'Open' THEN SYSUTCDATETIME() ELSE OpenedAt END,
                   ClosedAt = CASE WHEN ? = N'Closed' THEN SYSUTCDATETIME() ELSE ClosedAt END
               WHERE EventId = ?""",
            status, starts, ends, status, status, event_id,
        )
        audit(conn, actor, "EVENT_STATUS", f"Event status set to {status}")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return _fetch_one(conn, "SELECT * FROM dbo.Events WHERE EventId = ?", event_id)


def set_schedule(conn, event_id: int, starts_at: datetime | None, ends_at: datetime | None, actor: str) -> dict:
    """Save the selection window (naive UTC). Saving a window also enables the event, so it
    opens and closes by itself; clearing both dates leaves the current status unchanged."""
    if starts_at and ends_at and ends_at <= starts_at:
        raise SantaError("The end date must be after the start date.", 400, "BAD_WINDOW")
    if ends_at and ends_at <= utcnow():
        raise SantaError("The end date must be in the future.", 400, "BAD_WINDOW")
    try:
        _lock_event(conn, event_id)
        enable = starts_at is not None or ends_at is not None
        if enable:
            _require_employees(conn, event_id)
        conn.cursor().execute(
            """UPDATE dbo.Events SET StartsAt = ?, EndsAt = ?,
                   Status = CASE WHEN ? = 1 THEN N'Open' ELSE Status END
               WHERE EventId = ?""",
            starts_at, ends_at, 1 if enable else 0, event_id,
        )
        fmt = lambda d: d.strftime("%Y-%m-%d %H:%M UTC") if d else "—"
        audit(conn, actor, "EVENT_SCHEDULE", f"Window {fmt(starts_at)} → {fmt(ends_at)}")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return _fetch_one(conn, "SELECT * FROM dbo.Events WHERE EventId = ?", event_id)


def rename_event(conn, event_id: int, name: str, actor: str) -> None:
    name = (name or "").strip()
    if not name or len(name) > 150:
        raise SantaError("Event name must be 1–150 characters.")
    conn.cursor().execute("UPDATE dbo.Events SET Name = ? WHERE EventId = ?", name, event_id)
    audit(conn, actor, "EVENT_RENAME", name)
    conn.commit()


# ---------------------------------------------------------------- import & numbers

def _selection_count(conn, event_id):
    return _fetch_one(conn, "SELECT COUNT(*) AS n FROM dbo.Selections WHERE EventId = ?", event_id)["n"]


def _delete_event_people(conn, event_id):
    cur = conn.cursor()
    cur.execute("DELETE FROM dbo.Selections WHERE EventId = ?", event_id)
    cur.execute("DELETE FROM dbo.SantaNumbers WHERE EventId = ?", event_id)
    cur.execute(
        "DELETE c FROM dbo.EmployeeCredentials c JOIN dbo.Employees e ON e.EmployeeId = c.EmployeeId WHERE e.EventId = ?",
        event_id,
    )
    cur.execute("DELETE FROM dbo.Employees WHERE EventId = ?", event_id)


def _generate_numbers(conn, event_id):
    """Santa numbers are the uploaded serial numbers; which employee each one points to is a
    secret random permutation (Option A), so the sheet's serial order reveals nothing."""
    employees = _fetch(conn, "SELECT EmployeeId, SerialNo FROM dbo.Employees WHERE EventId = ?", event_id)
    numbers = sorted(e["SerialNo"] for e in employees)
    recipients = [e["EmployeeId"] for e in employees]
    _rng.shuffle(recipients)
    conn.cursor().executemany(
        "INSERT INTO dbo.SantaNumbers (EventId, SantaNumber, RecipientEmployeeId) VALUES (?, ?, ?)",
        [(event_id, n, r) for n, r in zip(numbers, recipients)],
    )


def import_employees(conn, event_id: int, parsed_rows: list[dict], actor: str) -> int:
    try:
        event = _lock_event(conn, event_id)
        if _selection_count(conn, event_id):
            raise SantaError(
                "Employees have already picked numbers. Reset all selections before importing a new list.",
                409, "HAS_SELECTIONS",
            )
        _delete_event_people(conn, event_id)
        cur = conn.cursor()
        cur.fast_executemany = True
        cur.executemany(
            "INSERT INTO dbo.Employees (EventId, EmpCode, FullName, SerialNo) VALUES (?, ?, ?, ?)",
            [(event_id, r["employeeId"], r["name"], r["serialNo"]) for r in parsed_rows],
        )
        cur.execute(
            "INSERT INTO dbo.EmployeeCredentials (EmployeeId) SELECT EmployeeId FROM dbo.Employees WHERE EventId = ?",
            event_id,
        )
        _generate_numbers(conn, event_id)
        if event["Status"] == "Closed":
            cur.execute("UPDATE dbo.Events SET Status = N'Draft' WHERE EventId = ?", event_id)
        audit(conn, actor, "IMPORT", f"Imported {len(parsed_rows)} employees")
        conn.commit()
    except pyodbc.IntegrityError as exc:
        conn.rollback()
        raise SantaError("Import failed: an Employee ID or serial number is duplicated.", 409, "DUPLICATE") from exc
    except Exception:
        conn.rollback()
        raise
    return len(parsed_rows)


def reshuffle(conn, event_id: int, actor: str) -> None:
    try:
        _lock_event(conn, event_id)
        if _selection_count(conn, event_id):
            raise SantaError("Numbers can only be reshuffled before anyone has picked.", 409, "HAS_SELECTIONS")
        conn.cursor().execute("DELETE FROM dbo.SantaNumbers WHERE EventId = ?", event_id)
        _generate_numbers(conn, event_id)
        audit(conn, actor, "RESHUFFLE", "Number-to-recipient mapping regenerated")
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def wipe_employees(conn, event_id: int, actor: str) -> None:
    try:
        _lock_event(conn, event_id)
        _delete_event_people(conn, event_id)
        conn.cursor().execute("UPDATE dbo.Events SET Status = N'Draft', OpenedAt = NULL, ClosedAt = NULL, StartsAt = NULL, EndsAt = NULL WHERE EventId = ?", event_id)
        audit(conn, actor, "WIPE", "All employees, numbers and selections deleted")
        conn.commit()
    except Exception:
        conn.rollback()
        raise


# ---------------------------------------------------------------- picking

def pick_allowed(giver: int, recipient: int, pending_givers: set, open_recipients: set) -> bool:
    """A pick is allowed unless it is a self-pick, or it would strand the last remaining
    employee with only themselves left to draw. (For k >= 2 remaining people, a self-free
    assignment always exists, so this is the only dead end.)"""
    if giver == recipient:
        return False
    remaining_givers = pending_givers - {giver}
    remaining_recipients = open_recipients - {recipient}
    if len(remaining_givers) == 1 and remaining_givers == remaining_recipients:
        return False
    return True


def _pool(conn, event_id):
    pending = {r["EmployeeId"] for r in _fetch(
        conn,
        """SELECT e.EmployeeId FROM dbo.Employees e
           WHERE e.EventId = ? AND NOT EXISTS (SELECT 1 FROM dbo.Selections s WHERE s.GiverEmployeeId = e.EmployeeId)""",
        event_id,
    )}
    numbers = _fetch(
        conn,
        """SELECT n.NumberId, n.SantaNumber, n.RecipientEmployeeId,
                  CASE WHEN s.SelectionId IS NULL THEN 0 ELSE 1 END AS Taken
           FROM dbo.SantaNumbers n LEFT JOIN dbo.Selections s ON s.NumberId = n.NumberId
           WHERE n.EventId = ? ORDER BY n.SantaNumber""",
        event_id,
    )
    open_recipients = {n["RecipientEmployeeId"] for n in numbers if not n["Taken"]}
    return pending, numbers, open_recipients


def number_board(conn, event_id: int, employee_id: int) -> list[dict]:
    """Every number with only 'available' / 'taken' / 'unavailable'. Never exposes recipients."""
    pending, numbers, open_recipients = _pool(conn, event_id)
    board = []
    for n in numbers:
        if n["Taken"]:
            state = "taken"
        elif employee_id in pending and pick_allowed(employee_id, n["RecipientEmployeeId"], pending, open_recipients):
            state = "available"
        else:
            state = "unavailable"
        board.append({"number": n["SantaNumber"], "status": state})
    return board


def my_selection(conn, employee_id: int) -> dict | None:
    return _fetch_one(
        conn,
        """SELECT n.SantaNumber AS number, r.EmpCode AS recipientEmployeeId, r.FullName AS recipientName,
                  s.SelectedAt AS selectedAt
           FROM dbo.Selections s
           JOIN dbo.SantaNumbers n ON n.NumberId = s.NumberId
           JOIN dbo.Employees r ON r.EmployeeId = s.RecipientEmployeeId
           WHERE s.GiverEmployeeId = ?""",
        employee_id,
    )


def select_number(conn, event_id: int, employee_id: int, number: int) -> dict:
    try:
        event = _lock_event(conn, event_id)  # serializes all concurrent picks
        state = effective_status(event)
        if state != "Open":
            msg = {
                "Scheduled": "Number selection hasn't started yet.",
                "Closed": "Number selection has closed.",
            }.get(state, "Number selection is not open right now.")
            raise SantaError(msg, 409, "EVENT_NOT_OPEN")
        if _fetch_one(conn, "SELECT 1 AS x FROM dbo.Selections WHERE GiverEmployeeId = ?", employee_id):
            raise SantaError("You have already picked your number.", 409, "ALREADY_SELECTED")

        pending, numbers, open_recipients = _pool(conn, event_id)
        target = next((n for n in numbers if n["SantaNumber"] == number), None)
        if target is None:
            raise SantaError("That number does not exist.", 404, "NO_SUCH_NUMBER")
        if target["Taken"]:
            raise SantaError("Sorry, someone just picked that number. Please choose another.", 409, "NUMBER_TAKEN")
        if not pick_allowed(employee_id, target["RecipientEmployeeId"], pending, open_recipients):
            raise SantaError("That number is not available to you. Please choose another.", 409, "NUMBER_UNAVAILABLE")

        conn.cursor().execute(
            "INSERT INTO dbo.Selections (EventId, GiverEmployeeId, NumberId, RecipientEmployeeId) VALUES (?, ?, ?, ?)",
            event_id, employee_id, target["NumberId"], target["RecipientEmployeeId"],
        )
        # Audit deliberately omits the recipient to keep assignments confidential.
        audit(conn, f"employee:{employee_id}", "SELECT", f"Picked number {number}")
        conn.commit()
    except pyodbc.IntegrityError as exc:
        conn.rollback()
        raise SantaError("Sorry, that number was just taken. Please choose another.", 409, "NUMBER_TAKEN") from exc
    except Exception:
        conn.rollback()
        raise
    return my_selection(conn, employee_id)


def reset_selection(conn, event_id: int, employee_id: int, actor: str) -> bool:
    try:
        _lock_event(conn, event_id)
        cur = conn.cursor()
        cur.execute("DELETE FROM dbo.Selections WHERE EventId = ? AND GiverEmployeeId = ?", event_id, employee_id)
        deleted = cur.rowcount > 0
        if deleted:
            audit(conn, actor, "RESET_SELECTION", f"Selection cleared for employee #{employee_id}")
        conn.commit()
        return deleted
    except Exception:
        conn.rollback()
        raise


def reset_all_selections(conn, event_id: int, actor: str, reshuffle_numbers: bool = True) -> int:
    try:
        _lock_event(conn, event_id)
        cur = conn.cursor()
        cur.execute("DELETE FROM dbo.Selections WHERE EventId = ?", event_id)
        count = cur.rowcount
        if reshuffle_numbers:
            cur.execute("DELETE FROM dbo.SantaNumbers WHERE EventId = ?", event_id)
            _generate_numbers(conn, event_id)
        audit(conn, actor, "RESET_ALL", f"Cleared {count} selections; reshuffled={reshuffle_numbers}")
        conn.commit()
        return count
    except Exception:
        conn.rollback()
        raise


# ---------------------------------------------------------------- reporting (admin only)

def summary(conn, event_id: int) -> dict:
    s = _fetch_one(
        conn,
        """SELECT (SELECT COUNT(*) FROM dbo.Employees WHERE EventId = ?) AS total,
                  (SELECT COUNT(*) FROM dbo.Selections WHERE EventId = ?) AS completed,
                  (SELECT COUNT(*) FROM dbo.EmployeeCredentials c JOIN dbo.Employees e ON e.EmployeeId = c.EmployeeId
                    WHERE e.EventId = ? AND c.LastLoginAt IS NOT NULL) AS loggedIn""",
        event_id, event_id, event_id,
    )
    s["pending"] = s["total"] - s["completed"]
    return s


def assignments(conn, event_id: int) -> list[dict]:
    return _fetch(
        conn,
        """SELECT e.EmployeeId AS id, e.SerialNo AS serialNo, e.EmpCode AS employeeId, e.FullName AS name,
                  n.SantaNumber AS selectedNumber, r.EmpCode AS recipientEmployeeId, r.FullName AS recipientName,
                  s.SelectedAt AS selectedAt, c.LastLoginAt AS lastLoginAt,
                  CAST(c.MustChangePassword AS BIT) AS mustChangePassword
           FROM dbo.Employees e
           JOIN dbo.EmployeeCredentials c ON c.EmployeeId = e.EmployeeId
           LEFT JOIN dbo.Selections s ON s.GiverEmployeeId = e.EmployeeId
           LEFT JOIN dbo.SantaNumbers n ON n.NumberId = s.NumberId
           LEFT JOIN dbo.Employees r ON r.EmployeeId = s.RecipientEmployeeId
           WHERE e.EventId = ?
           ORDER BY e.SerialNo""",
        event_id,
    )
