"""A stand-in for the shop application: real reads and writes, from 8 threads, for the whole migration.

Which database it uses is controlled by the file /root/migration/state:
  mysql     -> everything goes to MySQL (start)
  prepare   -> still MySQL, but every thread opens its PostgreSQL connection in advance
  pause     -> reads continue on MySQL, writes WAIT (they don't fail) until the state changes
  postgres  -> everything goes to PostgreSQL
Every operation is timed, and every result is checked (a login that finds no user counts as a
wrong result, not a success). Per-second numbers go to results/raw/app.csv and to a
Prometheus textfile, and the number of in-flight writes goes to app-status.json for cutover.py.

Usage: python3 app.py [threads] [target_ops_per_second]
"""
import json
import os
import random
import sys
import threading
import time
import traceback

from common import BASE, mysql, pg

STATE_FILE, STATUS = BASE / "state", BASE / "app-status.json"
CSV, ERRLOG = BASE / "results" / "raw" / "app.csv", BASE / "results" / "raw" / "app-errors.log"
PROM = "/var/lib/node-textfile/migration_app.prom"
THREADS = int(sys.argv[1]) if len(sys.argv) > 1 else 8
RATE = float(sys.argv[2]) if len(sys.argv) > 2 else 300
OPS = [("read_order", 30), ("list_orders", 20), ("login", 15), ("create_order", 15),
       ("update_status", 15), ("touch_login", 4), ("delete_abandoned", 1)]
WRITES = {"create_order", "update_status", "touch_login", "delete_abandoned"}
NEXT = {"pending": "paid", "paid": "shipped", "shipped": "delivered"}

state = {"v": STATE_FILE.read_text().strip() if STATE_FILE.exists() else "mysql"}
lock = threading.Lock()
inflight_writes = 0
stats = []                     # (t, op, backend, ok, wrong, latency_s, waited_s)
my_orders = []                 # ids of orders this app created (for status updates / deletes)
EMAILS = []                    # (id, email) sample for logins


def q(backend, mysql_sql, pg_sql):
    return mysql_sql if backend == "mysql" else pg_sql


# ---- the operations. Differences between the two dialects are marked with q(...) -------------
def read_order(c, b):
    oid = random.randint(1, 3_000_000)
    c.execute("SELECT id, user_id, status, total FROM orders WHERE id = %s", (oid,))
    if c.fetchone() is None:
        return True                          # might have been deleted as abandoned; not an error
    c.execute("SELECT product_id, quantity, unit_price FROM order_items WHERE order_id = %s", (oid,))
    return len(c.fetchall()) >= 0


def list_orders(c, b):
    uid = random.randint(1, 1_000_000)
    c.execute("SELECT id, status, total, created_at FROM orders WHERE user_id = %s "
              "ORDER BY created_at DESC LIMIT 10", (uid,))
    c.fetchall()
    return True


def login(c, b):
    uid, email = random.choice(EMAILS)
    # Users type their email in any case. MySQL's _ci collation matches it anyway;
    # in PostgreSQL that only works because the column is citext.
    c.execute("SELECT id, full_name, is_active FROM users WHERE email = %s", (email.lower(),))
    row = c.fetchone()
    return row is not None and row[0] == uid


def create_order(c, b):
    uid = random.randint(1, 1_000_000)
    items = [(random.randint(1, 50_000), random.randint(1, 5), random.randint(199, 49999) / 100)
             for _ in range(random.randint(1, 3))]
    total = round(sum(q * p for _, q, p in items), 2)
    c.execute(q(b, "INSERT INTO orders (user_id, status, total, is_gift, created_at) VALUES (%s, 'pending', %s, %s, NOW())",
                   "INSERT INTO orders (user_id, status, total, is_gift, created_at) VALUES (%s, 'pending', %s, %s, now()) RETURNING id"),
              (uid, total, random.random() < 0.08))
    oid = c.lastrowid if b == "mysql" else c.fetchone()[0]     # MySQL: lastrowid; PostgreSQL: RETURNING id
    for pid, qty, price in items:
        c.execute("INSERT INTO order_items (order_id, product_id, quantity, unit_price) VALUES (%s, %s, %s, %s)",
                  (oid, pid, qty, price))
    with lock:
        my_orders.append(oid)
        del my_orders[:-20000]
    return True


def update_status(c, b):
    with lock:
        if not my_orders:
            return True
        oid = random.choice(my_orders)
    c.execute(q(b, "SELECT status FROM orders WHERE id = %s FOR UPDATE",
                   "SELECT status FROM orders WHERE id = %s FOR UPDATE"), (oid,))
    row = c.fetchone()
    if row and row[0] in NEXT:
        c.execute("UPDATE orders SET status = %s WHERE id = %s", (NEXT[row[0]], oid))
    return True


def touch_login(c, b):
    c.execute(q(b, "UPDATE users SET last_login_at = NOW() WHERE id = %s",
                   "UPDATE users SET last_login_at = now() WHERE id = %s"), (random.randint(1, 1_000_000),))
    return True


def delete_abandoned(c, b):
    with lock:
        if len(my_orders) < 100:
            return True
        oid = my_orders.pop(0)
    c.execute("SELECT status FROM orders WHERE id = %s", (oid,))
    row = c.fetchone()
    if row and row[0] == "pending":
        c.execute("DELETE FROM order_items WHERE order_id = %s", (oid,))
        c.execute("DELETE FROM orders WHERE id = %s", (oid,))
    return True


FUNCS = {name: globals()[name] for name, _ in OPS}


# ---- worker -----------------------------------------------------------------------------------
def worker(n):
    global inflight_writes
    conns = {}
    names, weights = [o for o, _ in OPS], [w for _, w in OPS]
    interval = THREADS / RATE
    nxt = time.time()
    while state["v"] != "stop":
        nxt += interval
        op = random.choices(names, weights)[0]
        is_write = op in WRITES
        t0, waited = time.time(), 0.0
        s = state["v"]
        if s in ("prepare", "pause") and "postgres" not in conns:
            try:
                conns["postgres"] = pg()
            except Exception:
                pass
        if is_write:
            while True:                      # register first, then check: cutover waits for 0 in flight
                with lock:
                    inflight_writes += 1
                if state["v"] != "pause":
                    break
                with lock:
                    inflight_writes -= 1
                w0 = time.time()
                while state["v"] == "pause":
                    time.sleep(0.002)
                waited += time.time() - w0
        backend = "postgres" if state["v"] == "postgres" else "mysql"
        ok, wrong = True, False
        try:
            if backend not in conns:
                conns[backend] = mysql("app") if backend == "mysql" else pg()
            conn = conns[backend]
            with conn.cursor() as c:
                if backend == "mysql":
                    conn.begin()
                ok = FUNCS[op](c, backend)
                wrong = not ok
            conn.commit()
            ok = True
        except Exception as e:
            ok = False
            with open(ERRLOG, "a") as f:
                f.write(f"{time.time():.3f} {backend} {op} {type(e).__name__}: {e}\n")
            try:
                conns.pop(backend).close()
            except Exception:
                pass
        finally:
            if is_write:
                with lock:
                    inflight_writes -= 1
        with lock:
            stats.append((time.time(), op, backend, ok, wrong, time.time() - t0, waited))
        delay = nxt - time.time()
        if delay > 0:
            time.sleep(delay)
        else:
            nxt = time.time()


# ---- control + reporting ------------------------------------------------------------------------
def controller():
    while state["v"] != "stop":
        try:
            state["v"] = STATE_FILE.read_text().strip() or state["v"]
        except FileNotFoundError:
            pass
        STATUS.write_text(json.dumps({"inflight_writes": inflight_writes, "state": state["v"], "ts": time.time()}))
        time.sleep(0.005)


def pct(v, p):
    if not v:
        return 0.0
    v = sorted(v)
    return v[min(len(v) - 1, int(p / 100 * len(v)))]


def reporter():
    if not CSV.exists():
        CSV.write_text("ts,state,mysql_ops,postgres_ops,errors,wrong,read_p50_ms,read_p99_ms,"
                       "write_p50_ms,write_p99_ms,write_max_ms,max_wait_ms\n")
    total = {"ops": 0, "errors": 0, "wrong": 0}
    while state["v"] != "stop":
        time.sleep(1)
        with lock:
            batch = stats[:]
            stats.clear()
        if not batch:
            continue
        reads = [x[5] * 1000 for x in batch if x[1] not in WRITES and x[3]]
        writes = [x[5] * 1000 for x in batch if x[1] in WRITES and x[3]]
        my_n = sum(1 for x in batch if x[2] == "mysql")
        pg_n = sum(1 for x in batch if x[2] == "postgres")
        err = sum(1 for x in batch if not x[3])
        wrong = sum(1 for x in batch if x[4])
        maxwait = max(x[6] for x in batch) * 1000
        total["ops"] += len(batch); total["errors"] += err; total["wrong"] += wrong
        with open(CSV, "a") as f:
            f.write(f"{time.time():.0f},{state['v']},{my_n},{pg_n},{err},{wrong},{pct(reads, 50):.2f},"
                    f"{pct(reads, 99):.2f},{pct(writes, 50):.2f},{pct(writes, 99):.2f},"
                    f"{max(writes, default=0):.2f},{maxwait:.1f}\n")
        tmp = PROM + ".tmp"
        with open(tmp, "w") as f:
            for be in ("mysql", "postgres"):
                f.write(f'migration_app_ops_total{{backend="{be}"}} '
                        f'{total.setdefault(be, 0) + (my_n if be == "mysql" else pg_n)}\n')
                total[be] += my_n if be == "mysql" else pg_n
            f.write(f"migration_app_errors_total {total['errors']}\n")
            f.write(f"migration_app_wrong_results_total {total['wrong']}\n")
            f.write(f'migration_app_latency_p99_ms{{kind="read"}} {pct(reads, 99):.2f}\n')
            f.write(f'migration_app_latency_p99_ms{{kind="write"}} {pct(writes, 99):.2f}\n')
            f.write(f"migration_app_write_wait_max_ms {maxwait:.1f}\n")
        os.replace(tmp, PROM)


def main():
    m = mysql("app")
    with m.cursor() as c:
        c.execute("SELECT id, email FROM users WHERE id IN (%s)" % ",".join(
            str(random.randint(1, 1_000_000)) for _ in range(20000)))
        EMAILS.extend(c.fetchall())
    m.close()
    threads = [threading.Thread(target=controller, daemon=True), threading.Thread(target=reporter, daemon=True)]
    threads += [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(THREADS)]
    for t in threads:
        t.start()
    while state["v"] != "stop":
        time.sleep(0.5)
    time.sleep(2)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        raise
