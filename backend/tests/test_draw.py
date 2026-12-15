"""Draw rules exercised directly against the database layer."""
import random
import threading

import pytest

from app import db as appdb
from app.services import santa
from app.services.importer import parse_employee_workbook
from tests.conftest import make_xlsx, staff


def test_pick_allowed_rules():
    assert not santa.pick_allowed(1, 1, {1, 2, 3}, {1, 2, 3})
    assert santa.pick_allowed(1, 2, {1, 2, 3}, {1, 2, 3})
    # Two people left (1 and 2) and 2 is still un-drawn: 1 must take 2, or 2 is stranded with themselves.
    assert not santa.pick_allowed(1, 3, {1, 2}, {2, 3})
    assert santa.pick_allowed(1, 2, {1, 2}, {2, 3})
    # Two left but 2 was already drawn: no dead end possible.
    assert santa.pick_allowed(1, 3, {1, 2}, {3, 4})


def _setup(conn, n, status="Open"):
    event = santa.current_event(conn)
    santa.import_employees(conn, event["EventId"], parse_employee_workbook(make_xlsx(staff(n)))["rows"], "test")
    santa.set_event_status(conn, event["EventId"], status, "test")
    ids = [r[0] for r in conn.cursor().execute("SELECT EmployeeId FROM dbo.Employees ORDER BY SerialNo").fetchall()]
    return event["EventId"], ids


def _assert_valid_derangement(conn, ids):
    sel = conn.cursor().execute("SELECT GiverEmployeeId, RecipientEmployeeId FROM dbo.Selections").fetchall()
    givers = [g for g, _ in sel]
    recips = [r for _, r in sel]
    assert sorted(givers) == sorted(ids)
    assert sorted(recips) == sorted(ids)
    assert all(g != r for g, r in sel)


def test_numbers_are_serials_with_hidden_random_mapping(conn):
    event_id, ids = _setup(conn, 6, "Draft")
    rows = conn.cursor().execute(
        "SELECT SantaNumber, RecipientEmployeeId FROM dbo.SantaNumbers WHERE EventId = ? ORDER BY SantaNumber", event_id
    ).fetchall()
    assert [r[0] for r in rows] == [1, 2, 3, 4, 5, 6]
    assert sorted(r[1] for r in rows) == sorted(ids)


@pytest.mark.parametrize("n", [3, 4, 5, 9])
def test_random_draws_always_complete_without_self_or_duplicates(conn, n):
    for _ in range(15 if n < 9 else 5):
        event_id, ids = _setup(conn, n)
        order = ids[:]
        random.shuffle(order)
        for emp in order:
            board = santa.number_board(conn, event_id, emp)
            available = [b["number"] for b in board if b["status"] == "available"]
            assert available, "an employee was left with no valid number"
            santa.select_number(conn, event_id, emp, random.choice(available))
        _assert_valid_derangement(conn, ids)
        santa.reset_all_selections(conn, event_id, "test")


def test_cannot_pick_own_number_or_twice_or_when_closed(conn):
    event_id, ids = _setup(conn, 4)
    me = ids[0]
    own = conn.cursor().execute("SELECT SantaNumber FROM dbo.SantaNumbers WHERE RecipientEmployeeId = ?", me).fetchone()[0]
    board = {b["number"]: b["status"] for b in santa.number_board(conn, event_id, me)}
    assert board[own] == "unavailable"
    with pytest.raises(santa.SantaError) as e:
        santa.select_number(conn, event_id, me, own)
    assert e.value.code == "NUMBER_UNAVAILABLE"

    other = next(n for n, s in board.items() if s == "available")
    santa.select_number(conn, event_id, me, other)
    with pytest.raises(santa.SantaError) as e:
        santa.select_number(conn, event_id, me, next(n for n in board if n not in (own, other)))
    assert e.value.code == "ALREADY_SELECTED"

    with pytest.raises(santa.SantaError) as e:
        santa.select_number(conn, event_id, ids[1], other)
    assert e.value.code == "NUMBER_TAKEN"

    santa.set_event_status(conn, event_id, "Closed", "test")
    with pytest.raises(santa.SantaError) as e:
        santa.select_number(conn, event_id, ids[1], 1)
    assert e.value.code == "EVENT_NOT_OPEN"


def test_simultaneous_picks_of_one_number_only_one_wins(app, conn):
    event_id, ids = _setup(conn, 12)
    # A number that is not the self-number of any of the contenders.
    contenders = ids[:8]
    target = conn.cursor().execute(
        f"SELECT TOP 1 SantaNumber FROM dbo.SantaNumbers WHERE RecipientEmployeeId NOT IN ({','.join('?' * 8)})",
        *contenders,
    ).fetchone()[0]
    results, barrier = [], threading.Barrier(len(contenders))

    def worker(emp):
        c = appdb.connect(app.config["DB_CONNECTION_STRING"])
        try:
            barrier.wait()
            santa.select_number(c, event_id, emp, target)
            results.append("ok")
        except santa.SantaError as exc:
            results.append(exc.code)
        finally:
            c.close()

    threads = [threading.Thread(target=worker, args=(e,)) for e in contenders]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results.count("ok") == 1
    assert results.count("NUMBER_TAKEN") == len(contenders) - 1
    assert conn.cursor().execute("SELECT COUNT(*) FROM dbo.Selections").fetchone()[0] == 1


def test_everyone_picking_at_once_still_yields_valid_draw(app, conn):
    event_id, ids = _setup(conn, 10)
    barrier = threading.Barrier(len(ids))

    def worker(emp):
        c = appdb.connect(app.config["DB_CONNECTION_STRING"])
        try:
            barrier.wait()
            while True:
                avail = [b["number"] for b in santa.number_board(c, event_id, emp) if b["status"] == "available"]
                try:
                    santa.select_number(c, event_id, emp, random.choice(avail))
                    return
                except santa.SantaError as exc:
                    assert exc.code in ("NUMBER_TAKEN", "NUMBER_UNAVAILABLE")
        finally:
            c.close()

    threads = [threading.Thread(target=worker, args=(e,)) for e in ids]
    [t.start() for t in threads]
    [t.join(timeout=60) for t in threads]
    _assert_valid_derangement(conn, ids)


def test_import_blocked_while_selections_exist(conn):
    event_id, ids = _setup(conn, 4)
    avail = next(b["number"] for b in santa.number_board(conn, event_id, ids[0]) if b["status"] == "available")
    santa.select_number(conn, event_id, ids[0], avail)
    with pytest.raises(santa.SantaError) as e:
        santa.import_employees(conn, event_id, parse_employee_workbook(make_xlsx(staff(5)))["rows"], "test")
    assert e.value.code == "HAS_SELECTIONS"
    with pytest.raises(santa.SantaError):
        santa.reshuffle(conn, event_id, "test")
    assert santa.reset_selection(conn, event_id, ids[0], "test") is True
    santa.reshuffle(conn, event_id, "test")


# ---------------------------------------------------------------- schedule window

from datetime import timedelta


def test_effective_status_follows_the_window():
    now = santa.utcnow()
    ev = lambda status, s=None, e=None: {"Status": status, "StartsAt": s, "EndsAt": e}
    assert santa.effective_status(ev("Draft", now - timedelta(hours=1))) == "Draft"
    assert santa.effective_status(ev("Open")) == "Open"
    assert santa.effective_status(ev("Open", now + timedelta(minutes=5))) == "Scheduled"
    assert santa.effective_status(ev("Open", now - timedelta(minutes=5), now + timedelta(minutes=5))) == "Open"
    assert santa.effective_status(ev("Open", None, now - timedelta(seconds=1))) == "Closed"
    assert santa.effective_status(ev("Closed", now - timedelta(hours=1), now + timedelta(hours=1))) == "Closed"


def test_picks_only_inside_the_scheduled_window(conn):
    event_id, ids = _setup(conn, 4, "Draft")
    now = santa.utcnow()
    santa.set_schedule(conn, event_id, now + timedelta(hours=1), now + timedelta(hours=2), "test")
    avail = lambda e: next(b["number"] for b in santa.number_board(conn, event_id, e) if b["status"] == "available")

    with pytest.raises(santa.SantaError) as e:
        santa.select_number(conn, event_id, ids[0], avail(ids[0]))
    assert e.value.code == "EVENT_NOT_OPEN" and "hasn't started" in e.value.message

    # Window now running.
    conn.cursor().execute("UPDATE dbo.Events SET StartsAt = ?, EndsAt = ?", now - timedelta(minutes=1), now + timedelta(hours=1))
    conn.commit()
    santa.select_number(conn, event_id, ids[0], avail(ids[0]))

    # Window ended.
    conn.cursor().execute("UPDATE dbo.Events SET StartsAt = ?, EndsAt = ?", now - timedelta(hours=2), now - timedelta(seconds=1))
    conn.commit()
    with pytest.raises(santa.SantaError) as e:
        santa.select_number(conn, event_id, ids[1], avail(ids[1]))
    assert "has closed" in e.value.message


def test_schedule_validation_and_open_now_override(conn):
    event_id, ids = _setup(conn, 4, "Draft")
    now = santa.utcnow()
    with pytest.raises(santa.SantaError, match="after the start"):
        santa.set_schedule(conn, event_id, now + timedelta(hours=2), now + timedelta(hours=1), "test")
    with pytest.raises(santa.SantaError, match="in the future"):
        santa.set_schedule(conn, event_id, None, now - timedelta(hours=1), "test")

    ev = santa.set_schedule(conn, event_id, now + timedelta(days=1), now + timedelta(days=2), "test")
    assert ev["Status"] == "Open" and santa.effective_status(ev) == "Scheduled"
    ev = santa.set_event_status(conn, event_id, "Open", "test")  # "Open now" pulls the start forward, keeps the end
    assert santa.effective_status(ev) == "Open" and ev["EndsAt"] is not None
    ev = santa.set_event_status(conn, event_id, "Closed", "test")
    assert santa.effective_status(ev) == "Closed"
    assert ev["EndsAt"] <= santa.utcnow()  # "Close now" ends the window now, not at the planned time

    # Closing while still only scheduled drops the future start instead of breaking start < end.
    santa.set_schedule(conn, event_id, now + timedelta(days=1), now + timedelta(days=2), "test")
    ev = santa.set_event_status(conn, event_id, "Closed", "test")
    assert ev["StartsAt"] is None and santa.effective_status(ev) == "Closed"
