# Zero-Downtime MySQL → PostgreSQL Migration, Measured

A complete, reproducible migration of a live MySQL 8 database (10.4 million rows) to PostgreSQL 17 while a test application sends ~300 requests per second, with trigger-based change capture, a live row-by-row verification and a cutover that holds writes for under 100 ms.

![Application requests per second during the whole migration](images/01-traffic-timeline.png)

## Results

| | |
|---|---|
| Rows at start | 10,377,277 (1M users, 50k products, 3.1M orders, 6.2M order items) |
| Bulk copy | 10,393,629 rows in 66.7 s (~156,000 rows/s), 4 processes, while the app ran |
| Index build afterwards | 16 s |
| Sync catch-up | 221,889 changes in 18 s; then within a few changes / milliseconds of MySQL |
| Verification (live) | 10,584,744 rows compared in 262 s; 129 differed at first look (in flight), **0** after re-check |
| Cutover write pause | **87 ms** (in-flight 21 ms + drain 31 ms + sequences/trigger/FKs 34 ms) |
| FK validation (online, after switch) | 2.7 s, 3.9 s, 0.9 s |
| App requests | 546,361 (489,784 MySQL, 56,577 PostgreSQL), **0 failed, 0 wrong results** |

Median latency per phase (from the app's per-second log):

| Phase | Read p50 | Read p99 | Write p50 | Write p99 |
|---|---|---|---|---|
| MySQL, before change capture | 1.04 ms | 3.89 ms | 2.59 ms | 6.71 ms |
| MySQL, triggers on, during bulk copy | 1.77 ms | 12.16 ms | 4.69 ms | 17.66 ms |
| MySQL, triggers on, sync running | 0.87 ms | 1.74 ms | 2.51 ms | 6.47 ms |
| PostgreSQL, after cutover | 0.72 ms | 1.26 ms | 1.22 ms | 6.59 ms |

**Attempt 1 failed**, and its logs are kept in `results/attempt-1/`. Its sync advanced past change-log entries whose transactions hadn't committed yet (AUTO_INCREMENT order ≠ commit order) and silently lost 93 orders. Foreign-key validation exposed only 10 of them. `sync/sync.py` now tracks gaps in the sequence. See the article for details.

## Environment

Contabo Cloud VPS Plus 4 (4 shared vCPU, 8 GB RAM), Ubuntu 24.04, MySQL 8.0.46, PostgreSQL 17.12, Python 3.12 with `python3-pymysql` and `python3-psycopg2` (Ubuntu packages). Everything ran on one server.

## Repository layout

```
.
├── sql/
│   ├── mysql/01-schema.sql               # the "legacy" source schema
│   ├── mysql/02-load.sql                 # LOAD DATA for the generated TSV files
│   ├── mysql/03-change-capture.sql       # change log table + 12 triggers
│   ├── mysql/99-remove-change-capture.sql
│   ├── postgres/01-schema.sql            # hand-written target schema (type decisions explained)
│   ├── postgres/03-indexes.sql           # built after the bulk copy
│   ├── postgres/04-constraints.sql       # foreign keys, NOT VALID, at cutover
│   ├── postgres/05-updated-at-trigger.sql# replaces ON UPDATE CURRENT_TIMESTAMP
│   └── postgres/06-sequences.sql         # setval() after copying ids
├── sync/
│   ├── common.py                         # connections and MySQL -> PostgreSQL value conversion
│   ├── bulk_copy.py                      # keyset-paged MySQL reads -> COPY, in parallel ranges
│   ├── sync.py                           # change-log replay with gap tracking
│   ├── verify.py                         # chunk hashes + row-level re-check, live
│   └── cutover.py                        # prepare -> pause -> drain -> finish -> switch
├── app/app.py                            # the test application (8 threads, ~300 req/s, checks answers)
├── scripts/
│   ├── generate_data.py                  # 10,000,000 rows of awkward data
│   ├── run-migration.sh                  # the whole migration, timed and annotated
│   ├── gotchas.sh                        # behaviour differences, run against both databases
│   ├── charts.py / build_dashboard.py / terminal_images.py
├── pgloader/rehearsal.load.example       # the pgloader attempt that failed (and why)
├── grafana/dashboards/migration.json
├── results/                              # timeline, app and sync logs, verify/cutover JSON, attempt 1
└── images/                               # charts, Grafana screenshots, terminal captures
```

## Reproduce it

On a server with MySQL 8.0, PostgreSQL 17 and the two Python packages:

```bash
# MySQL: lab settings, then the source database
sudo cp <this repo> /root/migration && cd /root/migration
printf 'MYSQL_APP_PW=%s\nMYSQL_MIGRATOR_PW=%s\nPG_APP_PW=%s\n' $(openssl rand -hex 16) $(openssl rand -hex 16) $(openssl rand -hex 16) > .env
chmod 600 .env
mysql < sql/mysql/01-schema.sql
#   create MySQL users app and migrator, and PostgreSQL role shop_app (see the article)
python3 scripts/generate_data.py data
mysql --local-infile=1 < sql/mysql/02-load.sql

# The migration (about 15 minutes)
sudo ./scripts/run-migration.sh
sudo ./scripts/gotchas.sh
```

`run-migration.sh` refuses to cut over if `verify.py` finds any row that still differs.

## Gotchas found (real output in `results/terminal-output/`)

- **pgloader 3.6.10** (PGDG package) couldn't migrate from MySQL 8.0.46. It fails on `caching_sha2_password` (fixable by making `mysql_native_password` the server default, which needs a restart), then on collation 76 (`utf8mb3_tolower_ci`).
- **`utf8mb4_0900_ai_ci` ignores accents as well as case.** `citext` restores case-insensitivity but not accent-insensitivity.
- **Zero dates** (`'0000-00-00'`) become NULL, and strict-mode MySQL can't even query for them by literal.
- **`TIMESTAMP` vs `DATETIME`.** Read MySQL in UTC for migration tools, but don't change the app's session time zone.
- **`MAX()` of a `BIGINT UNSIGNED` column comes back from PyMySQL as `Decimal`.** This crashed sync and verify in testing.
- **Identity sequences** must be reset after copying ids, or the first insert fails.
- **`ON UPDATE CURRENT_TIMESTAMP`** needs a trigger in PostgreSQL.
- **SQL differences:** `5/2`, `'a' || 'b'`, `IFNULL`, backticks, `LIMIT x, y`, `lastrowid` vs `RETURNING`.
- **PostgreSQL used ~1.3 GB** for what MySQL stored in ~1.1 GB.

## Limitations

There's no reverse replication, so no way back after the switch. The app was built with a switchable control file. It's one shared-CPU server. Triggers suit modest write rates; use binlog-based CDC (e.g. Debezium) at high volume. Stored procedures, views and events weren't covered.
