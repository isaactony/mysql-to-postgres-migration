"""Switch the application from MySQL to PostgreSQL without failing a single request.

  1. prepare : app threads open PostgreSQL connections while still using MySQL
  2. pause   : new writes wait (reads carry on); wait until no write is in flight
  3. drain   : wait until sync.py has applied every change logged up to that moment
  4. finish  : in one PostgreSQL transaction, fix the sequences, add the updated_at trigger,
               and add the foreign keys as NOT VALID
  5. switch  : app moves to PostgreSQL; waiting writes continue there
Then the foreign keys are validated online and the sync process is stopped.
Every step is timed into results/cutover.json.   Usage: python3 cutover.py
"""
import json
import time

from common import BASE, mysql, pg, log

SQL = BASE / "sql" / "postgres"


def state(v):
    (BASE / "state").write_text(v)


def app_status():
    return json.loads((BASE / "app-status.json").read_text())


def main():
    steps = {}
    log("cutover: prepare (open PostgreSQL connections)")
    state("prepare")
    time.sleep(3)

    t_pause = time.time()
    state("pause")
    log("cutover: writes paused")
    zeros = 0
    while zeros < 3:                                   # 3 fresh readings in a row with nothing in flight
        st = app_status()
        zeros = zeros + 1 if (st["inflight_writes"] == 0 and st["state"] == "pause" and st["ts"] > t_pause) else 0
        time.sleep(0.005)
    steps["wait_for_inflight_writes_s"] = time.time() - t_pause

    t = time.time()
    my = mysql()
    with my.cursor() as c:
        c.execute("SELECT COALESCE(MAX(seq), 0) FROM _migration_changelog")
        target = int(c.fetchone()[0])
    # No write is in flight, so any seq still missing below `target` belongs to a rolled-back
    # transaction. Tell sync.py to stop waiting for those, then wait until it has caught up.
    (BASE / "sync-flush").write_text(str(target))
    while json.loads((BASE / "sync-status.json").read_text())["last_seq"] < target:
        time.sleep(0.005)
    steps["drain_change_log_s"] = time.time() - t
    steps["last_seq"] = target

    t = time.time()
    p = pg()
    with p.cursor() as c:
        c.execute((SQL / "06-sequences.sql").read_text())
        c.execute((SQL / "05-updated-at-trigger.sql").read_text())
        c.execute((SQL / "04-constraints.sql").read_text())
    p.commit()
    steps["sequences_trigger_fks_s"] = time.time() - t

    state("postgres")
    t_resume = time.time()
    steps["write_pause_total_s"] = t_resume - t_pause
    log(f"cutover: switched to PostgreSQL, writes paused for {steps['write_pause_total_s'] * 1000:.0f} ms "
        f"(in-flight {steps['wait_for_inflight_writes_s'] * 1000:.0f} ms, drain {steps['drain_change_log_s'] * 1000:.0f} ms, "
        f"sequences+trigger+FKs {steps['sequences_trigger_fks_s'] * 1000:.0f} ms)")

    (BASE / "sync-stop").touch()
    time.sleep(1)
    t = time.time()
    p.autocommit = True
    with p.cursor() as c:
        for table, fk in (("orders", "fk_orders_user"), ("order_items", "fk_items_order"),
                          ("order_items", "fk_items_product")):
            t1 = time.time()
            c.execute(f"ALTER TABLE {table} VALIDATE CONSTRAINT {fk}")
            log(f"cutover: validated {fk} in {time.time() - t1:.1f} s (online)")
    steps["validate_fks_s"] = time.time() - t
    steps["t_pause"], steps["t_resume"] = t_pause, t_resume
    (BASE / "results" / "cutover.json").write_text(json.dumps(steps, indent=1))


if __name__ == "__main__":
    main()
