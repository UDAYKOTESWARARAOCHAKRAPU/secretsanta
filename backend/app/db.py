import os
import re

import pyodbc
from flask import current_app, g

pyodbc.pooling = True


def connect(conn_str: str) -> pyodbc.Connection:
    conn = pyodbc.connect(conn_str, autocommit=False, timeout=30)
    return conn


def get_conn() -> pyodbc.Connection:
    if "db" not in g:
        g.db = connect(current_app.config["DB_CONNECTION_STRING"])
    return g.db


def close_conn(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        try:
            conn.rollback()  # discard anything a failed request left open
        finally:
            conn.close()


def rows(cursor) -> list[dict]:
    cols = [c[0] for c in cursor.description]
    return [dict(zip(cols, r)) for r in cursor.fetchall()]


def query(sql: str, *params) -> list[dict]:
    cur = get_conn().cursor()
    cur.execute(sql, *params)
    return rows(cur)


def query_one(sql: str, *params) -> dict | None:
    result = query(sql, *params)
    return result[0] if result else None


def run_schema(conn: pyodbc.Connection) -> None:
    path = os.path.join(os.path.dirname(__file__), "schema.sql")
    with open(path, encoding="utf-8") as f:
        script = f.read()
    cur = conn.cursor()
    for batch in re.split(r"^\s*GO\s*$", script, flags=re.MULTILINE | re.IGNORECASE):
        if batch.strip():
            cur.execute(batch)
    conn.commit()
