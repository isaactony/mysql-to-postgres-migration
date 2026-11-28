"""Compare every row in MySQL and PostgreSQL while the application is still writing.

Each table is compared in chunks of CHUNK primary keys: a hash of the normalized rows from each
side. Chunks that differ are compared row by row. Because the app is still writing, a few rows
can differ simply because sync.py hasn't applied them yet, so mismatching ids are re-checked
after a short wait. A real difference survives every re-check.   Usage: python3 verify.py
"""
import hashlib
import json
import time

from common import TABLES, BASE, mysql, pg, to_pg, normalize, log

CHUNK = 50_000


def rows_mysql(c, table, lo, hi, ids=None):
    cols = TABLES[table]
    if ids is None:
        c.execute(f"SELECT {', '.join(cols)} FROM {table} WHERE id > %s AND id <= %s ORDER BY id", (lo, hi))
    else:
        c.execute(f"SELECT {', '.join(cols)} FROM {table} WHERE id IN ({','.join(['%s'] * len(ids))})", list(ids))
    return {r[0]: "|".join(normalize(table, k, to_pg(table, k, v)) for k, v in zip(cols, r)) for r in c.fetchall()}


def rows_pg(c, table, lo, hi, ids=None):
    cols = TABLES[table]
    if ids is None:
        c.execute(f"SELECT {', '.join(cols)} FROM {table} WHERE id > %s AND id <= %s ORDER BY id", (lo, hi))
    else:
        c.execute(f"SELECT {', '.join(cols)} FROM {table} WHERE id = ANY(%s)", (list(ids),))
    return {r[0]: "|".join(normalize(table, k, v) for k, v in zip(cols, r)) for r in c.fetchall()}


def digest(rows):
    h = hashlib.sha1()
    for k in sorted(rows):
        h.update(rows[k].encode())
    return h.hexdigest()


def main():
    my, p = mysql(), pg()
    p.autocommit = True
    mc, pc = my.cursor(), p.cursor()
    report, t0 = {}, time.time()
    log("verify start")
    for table in TABLES:
        mc.execute(f"SELECT COALESCE(MAX(id), 0) FROM {table}")
        top = int(mc.fetchone()[0])          # BIGINT UNSIGNED comes back as Decimal
        compared, chunks, suspects, sample = 0, 0, set(), {}
        for lo in range(0, top, CHUNK):
            a, b = rows_mysql(mc, table, lo, lo + CHUNK), rows_pg(pc, table, lo, lo + CHUNK)
            compared += len(a); chunks += 1
            if digest(a) != digest(b):
                bad = {k for k in a.keys() | b.keys() if a.get(k) != b.get(k)}
                suspects |= bad
                for k in list(bad)[:2]:
                    sample[k] = {"mysql": a.get(k), "postgres": b.get(k)}
        initial = len(suspects)
        for _ in range(5):                         # give sync.py a moment, then look again
            if not suspects:
                break
            time.sleep(2)
            ids = list(suspects)
            a, b = rows_mysql(mc, table, 0, 0, ids), rows_pg(pc, table, 0, 0, ids)
            suspects = {k for k in ids if a.get(k) != b.get(k)}
        report[table] = {"rows_compared": compared, "chunks": chunks, "differed_at_first_look": initial,
                         "still_different": len(suspects), "examples_at_first_look": sample}
        log(f"verify {table}: {compared:,} rows in {chunks} chunks, {initial} differed at first look "
            f"(in flight), {len(suspects)} still different")
    report["seconds"] = time.time() - t0
    (BASE / "results" / "verify.json").write_text(json.dumps(report, indent=1, default=str))
    log(f"verify done in {report['seconds']:.0f} s")
    if any(v["still_different"] for k, v in report.items() if isinstance(v, dict)):
        raise SystemExit(1)                    # run-migration.sh refuses to cut over


if __name__ == "__main__":
    main()
