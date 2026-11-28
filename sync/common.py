"""Shared settings and type conversion for the MySQL -> PostgreSQL migration tools.

Credentials come from /root/migration/.env (never committed). Every value read from MySQL
goes through to_pg(), so the bulk copy, the change sync and the verifier all convert data
the same way.
"""
import datetime as dt
import json
import os
import time
from decimal import Decimal
from pathlib import Path

import psycopg2
import pymysql

BASE = Path(os.environ.get("MIGRATION_HOME", "/root/migration"))
ENV = dict(line.strip().split("=", 1) for line in (BASE / ".env").read_text().split("\n") if "=" in line)

# Parents before children: inserts/upserts run in this order, deletes in reverse.
TABLES = {
    "users":       ["id", "email", "full_name", "is_active", "country", "last_login_at", "created_at"],
    "products":    ["id", "sku", "name", "price", "stock", "attributes"],
    "orders":      ["id", "user_id", "status", "total", "is_gift", "created_at", "updated_at"],
    "order_items": ["id", "order_id", "product_id", "quantity", "unit_price"],
}
BOOL_COLS = {("users", "is_active"), ("orders", "is_gift")}        # TINYINT(1) -> boolean
UTC_COLS = {("users", "created_at"), ("orders", "updated_at")}     # MySQL TIMESTAMP -> timestamptz
JSON_COLS = {("products", "attributes")}


def mysql(user="migrator", **kw):
    pw = ENV["MYSQL_MIGRATOR_PW"] if user == "migrator" else ENV["MYSQL_APP_PW"]
    conn = pymysql.connect(host="127.0.0.1", user=user, password=pw, database="legacy_shop",
                           charset="utf8mb4", autocommit=True, **kw)
    if user == "migrator":
        with conn.cursor() as c:
            # The migration tools read TIMESTAMP columns in UTC. With the server default
            # (SYSTEM = Europe/Berlin here) every created_at/updated_at would come out shifted
            # by one or two hours. The app keeps MySQL's default session time zone, like a real app.
            c.execute("SET time_zone = '+00:00'")
    return conn


def pg(**kw):
    conn = psycopg2.connect(host="127.0.0.1", user="shop_app", password=ENV["PG_APP_PW"],
                            dbname="legacy_shop", **kw)
    return conn


def to_pg(table, col, v):
    """Convert one MySQL value into the Python value PostgreSQL should store."""
    if v is None:
        return None
    if isinstance(v, str) and v.startswith("0000-00-00"):
        return None                                  # MySQL zero date: no PostgreSQL equivalent
    if (table, col) in BOOL_COLS:
        return bool(v)
    if (table, col) in UTC_COLS:
        return v.replace(tzinfo=dt.timezone.utc)
    return v


def copy_text(v):
    """Format a converted value for COPY ... FROM STDIN (text format)."""
    if v is None:
        return "\\N"
    if v is True:
        return "t"
    if v is False:
        return "f"
    if isinstance(v, dt.datetime):
        return v.isoformat(sep=" ")
    s = str(v)
    return s.replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r")


def normalize(table, col, v):
    """A canonical string for comparing a value read from either database (used by verify)."""
    if v is None:
        return "NULL"
    if (table, col) in JSON_COLS:
        return json.dumps(json.loads(v) if isinstance(v, str) else v, sort_keys=True)
    if isinstance(v, dt.datetime):
        if v.tzinfo is not None:
            v = v.astimezone(dt.timezone.utc).replace(tzinfo=None)
        return v.isoformat(sep=" ")
    if isinstance(v, Decimal):
        return f"{v:.2f}"
    if isinstance(v, bool):
        return "t" if v else "f"
    return str(v)


def log(msg, path=BASE / "results" / "timeline.txt"):
    line = f"== {time.strftime('%H:%M:%S')} {msg}"
    print(line, flush=True)
    with open(path, "a") as f:
        f.write(line + "\n")
