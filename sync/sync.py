"""Keep PostgreSQL in step with MySQL by replaying the trigger-based change log.

For every (table, id) in the log it re-reads the row's CURRENT state from MySQL:
  - row exists  -> upsert into PostgreSQL (INSERT ... ON CONFLICT (id) DO UPDATE)
  - row missing -> delete from PostgreSQL
So the result only depends on MySQL's latest state, and applying an entry twice is harmless.
Each batch is applied in one PostgreSQL transaction: deletes children-first, upserts parents-first.

GAPS. Log entries get their seq number when the trigger fires, but only become visible when the
transaction commits, and transactions commit out of order. So "everything after the last seq I saw"
silently skips any entry whose transaction was still open. (The first version of this script did
exactly that and lost 93 orders.) This version tracks:
  high       - highest seq processed so far; new work is read from here
  gaps       - seq numbers below `high` that haven't appeared yet; re-checked on every loop
  watermark  - every seq <= watermark is processed or known to be a rolled-back transaction
A gap is only given up on after GAP_TIMEOUT seconds (a rolled-back transaction leaves a permanent
hole), or immediately at cutover, when cutover.py has confirmed that no write is in flight and
writes the 'sync-flush' file.

Writes progress to sync-status.json (read by cutover.py) and a Prometheus textfile.
Stops when the file 'sync-stop' appears.   Usage: python3 sync.py
"""
import json
import os
import time

from psycopg2.extras import execute_values

from common import TABLES, BASE, mysql, pg, to_pg, log

BATCH = 5000
GAP_TIMEOUT = 30          # must be longer than the longest write transaction in the application
STATUS, FLUSH = BASE / "sync-status.json", BASE / "sync-flush"
PROM = "/var/lib/node-textfile/migration_sync.prom"
CSV = BASE / "results" / "raw" / "sync.csv"


def upsert_sql(table):
    cols = TABLES[table]
    sets = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c != "id")
    return f"INSERT INTO {table} ({', '.join(cols)}) VALUES %s ON CONFLICT (id) DO UPDATE SET {sets}"


def write_status(st):
    STATUS.write_text(json.dumps(st))
    tmp = PROM + ".tmp"
    with open(tmp, "w") as f:
        f.write(f"migration_sync_backlog {st['backlog']}\n")
        f.write(f"migration_sync_lag_seconds {st['lag_s']:.3f}\n")
        f.write(f"migration_sync_applied_total {st['applied_total']}\n")
        f.write(f"migration_sync_open_gaps {st['open_gaps']}\n")
    os.replace(tmp, PROM)


def apply(mc, pgc, entries):
    pks = {t: set() for t in TABLES}
    for _, t, pk in entries:
        pks[t].add(int(pk))
    upserts, deletes = {}, {}
    for t, ids in pks.items():
        if not ids:
            continue
        cols = TABLES[t]
        mc.execute(f"SELECT {', '.join(cols)} FROM {t} WHERE id IN ({','.join(['%s'] * len(ids))})", list(ids))
        rows = mc.fetchall()
        upserts[t] = [tuple(to_pg(t, c, v) for c, v in zip(cols, r)) for r in rows]
        deletes[t] = list(ids - {int(r[0]) for r in rows})
    with pgc.cursor() as pc:
        for t in reversed(TABLES):                       # children first
            if deletes.get(t):
                pc.execute(f"DELETE FROM {t} WHERE id = ANY(%s)", (deletes[t],))
        for t in TABLES:                                 # parents first
            if upserts.get(t):
                execute_values(pc, upsert_sql(t), upserts[t], page_size=1000)
    pgc.commit()


def main():
    my, pgc = mysql(), pg()
    mc = my.cursor()
    high = watermark = 0
    gaps = {}                                            # seq -> time first noticed
    applied_total, gaps_filled, gaps_given_up = 0, 0, 0
    last_purge, last_csv = time.time(), 0
    if not CSV.exists():
        CSV.write_text("ts,backlog,lag_s,applied_total,batch,open_gaps,gaps_filled,gaps_given_up\n")
    log("sync start")
    while not (BASE / "sync-stop").exists():
        now = time.time()
        # 1. entries for gaps we're still waiting on
        found = []
        if gaps:
            ids = list(gaps)[:5000]
            mc.execute(f"SELECT seq, table_name, pk FROM _migration_changelog WHERE seq IN ({','.join(['%s'] * len(ids))})", ids)
            found = list(mc.fetchall())
            for s, _, _ in found:
                gaps.pop(int(s), None)
            gaps_filled += len(found)
        # 2. new entries
        mc.execute("SELECT seq, table_name, pk FROM _migration_changelog WHERE seq > %s ORDER BY seq LIMIT %s",
                   (high, BATCH))
        new = list(mc.fetchall())
        expected = high + 1
        for s, _, _ in new:
            s = int(s)
            for missing in range(expected, s):           # holes between consecutive entries
                gaps.setdefault(missing, now)
            expected = s + 1
        if new:
            high = int(new[-1][0])
        if found or new:
            apply(mc, pgc, found + new)
            applied_total += len(found) + len(new)
        # 3. give up on gaps that are rolled-back transactions
        flush_to = int(FLUSH.read_text()) if FLUSH.exists() else 0
        for s in [s for s, t0 in gaps.items() if s <= flush_to or now - t0 > GAP_TIMEOUT]:
            del gaps[s]
            gaps_given_up += 1
        watermark = (min(gaps) - 1) if gaps else high
        # 4. progress
        mc.execute("SELECT COALESCE(MAX(seq), 0), "
                   "COALESCE(TIMESTAMPDIFF(MICROSECOND, MIN(changed_at), UTC_TIMESTAMP(6)) / 1e6, 0) "
                   "FROM _migration_changelog WHERE seq > %s", (high,))
        max_seq, lag = mc.fetchone()
        max_seq = max(int(max_seq), high)                # MAX() of BIGINT UNSIGNED comes back as Decimal
        oldest_gap = (now - min(gaps.values())) if gaps else 0
        st = {"last_seq": watermark, "high": high, "max_seq": max_seq, "backlog": max_seq - high + len(gaps),
              "lag_s": max(float(lag), oldest_gap), "open_gaps": len(gaps), "applied_total": applied_total,
              "gaps_filled": gaps_filled, "gaps_given_up": gaps_given_up, "ts": now}
        write_status(st)
        if now - last_csv >= 1:
            with open(CSV, "a") as f:
                f.write(f"{now:.3f},{st['backlog']},{st['lag_s']:.3f},{applied_total},{len(new)},"
                        f"{len(gaps)},{gaps_filled},{gaps_given_up}\n")
            last_csv = now
        if now - last_purge > 30:                        # keep the change log small
            mc.execute("DELETE FROM _migration_changelog WHERE seq <= %s", (watermark,))
            last_purge = now
        if len(new) < BATCH:
            time.sleep(0.05)
    log(f"sync stopped: watermark {watermark}, {applied_total:,} changes applied, "
        f"{gaps_filled:,} late commits picked up, {gaps_given_up} gaps given up (rolled back or flushed)")


if __name__ == "__main__":
    main()
