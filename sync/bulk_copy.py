"""Copy every table from MySQL to PostgreSQL with COPY, while the application keeps running.

Each table is split into primary-key ranges, and each range is read in pages of PAGE rows
(WHERE id > last ORDER BY id LIMIT PAGE), so no MySQL transaction stays open for long.
Rows that change while the copy runs are picked up later by sync.py from the change log,
which must be enabled BEFORE this script starts.

Usage: python3 bulk_copy.py [workers]
"""
import io
import json
import sys
import time
from multiprocessing import Pool

from common import TABLES, BASE, mysql, pg, to_pg, copy_text, log

PAGE = 20_000
SPLITS = {"users": 1, "products": 1, "orders": 2, "order_items": 3}


def copy_range(task):
    table, lo, hi = task
    cols = TABLES[table]
    my, pgc = mysql(), pg()
    cur, rows, last, t0 = my.cursor(), 0, lo, time.time()
    while True:
        cur.execute(f"SELECT {', '.join(cols)} FROM {table} WHERE id > %s AND id <= %s ORDER BY id LIMIT %s",
                    (last, hi, PAGE))
        batch = cur.fetchall()
        if not batch:
            break
        buf = io.StringIO()
        for r in batch:
            buf.write("\t".join(copy_text(to_pg(table, c, v)) for c, v in zip(cols, r)) + "\n")
        buf.seek(0)
        with pgc.cursor() as pc:
            pc.copy_expert(f"COPY {table} ({', '.join(cols)}) FROM STDIN", buf)
        pgc.commit()
        rows += len(batch)
        last = batch[-1][0]
    my.close(); pgc.close()
    return table, lo, hi, rows, time.time() - t0


def main():
    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    my = mysql()
    tasks = []
    with my.cursor() as c:
        for table, n in SPLITS.items():
            c.execute(f"SELECT COALESCE(MAX(id), 0) FROM {table}")
            top = c.fetchone()[0]
            step = -(-top // n)
            tasks += [(table, i * step, min((i + 1) * step, top)) for i in range(n)]
    my.close()
    log(f"bulk copy start: {len(tasks)} ranges, {workers} workers")
    t0 = time.time()
    totals = {}
    with Pool(workers) as p:
        for table, lo, hi, rows, secs in p.imap_unordered(copy_range, tasks):
            totals[table] = totals.get(table, 0) + rows
            log(f"  copied {table} ids {lo + 1}-{hi}: {rows:,} rows in {secs:.1f} s ({rows / secs:,.0f} rows/s)")
    secs = time.time() - t0
    n = sum(totals.values())
    log(f"bulk copy done: {n:,} rows in {secs:.1f} s ({n / secs:,.0f} rows/s)")
    (BASE / "results" / "bulk-copy.json").write_text(json.dumps({"rows": totals, "seconds": secs}, indent=1))


if __name__ == "__main__":
    main()
