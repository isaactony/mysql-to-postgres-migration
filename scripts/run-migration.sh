#!/usr/bin/env bash
# The whole migration, in order, while the app keeps running. Every step is timed into
# results/timeline.txt and marked on the Grafana dashboard.
#
#   1. app starts on MySQL (baseline)          5. sync catches up, then keeps PostgreSQL current
#   2. change capture (triggers) switched on   6. full row-by-row verification, live
#   3. bulk copy into PostgreSQL               7. cutover (cutover.py)
#   4. indexes built in PostgreSQL             8. app keeps running on PostgreSQL
#
# Run as root on the server from /root/migration after the source database is loaded.
set -u
cd /root/migration
export PYTHONPATH=/root/migration/sync PATH=/usr/lib/postgresql/17/bin:$PATH
. ./.env
GPASS=$(cat /root/grafana-admin.txt)
BASELINE=${BASELINE:-90}; STEADY=${STEADY:-60}; AFTER=${AFTER:-180}

log() { echo "== $(date +%T) $*" | tee -a results/timeline.txt; }
annotate() {
  curl -s -u "admin:$GPASS" -H 'Content-Type: application/json' -X POST http://127.0.0.1:3000/api/annotations \
    -d "{\"dashboardUID\":\"mysql-pg-migration\",\"time\":$(date +%s%3N),\"tags\":[\"migration\"],\"text\":\"$1\"}" >/dev/null
}
step() { annotate "$1"; log "$1"; }
PGA=(psql "postgresql://shop_app:$PG_APP_PW@127.0.0.1/legacy_shop" -X -q -v ON_ERROR_STOP=1)

rm -f state sync-status.json sync-stop sync-flush app-status.json results/cutover.json results/verify.json results/bulk-copy.json
rm -f results/raw/app.csv results/raw/sync.csv results/raw/app-errors.log results/raw/app.out results/raw/sync.out
mkdir -p results/raw; : > results/timeline.txt
echo mysql > state

# --- 0. empty target database ---------------------------------------------------------------------
sudo -u postgres psql -qX -c "DROP DATABASE IF EXISTS legacy_shop" -c "CREATE DATABASE legacy_shop OWNER shop_app"
sudo -u postgres psql -qX -d legacy_shop -c "CREATE EXTENSION citext"
"${PGA[@]}" -f sql/postgres/01-schema.sql
log "PostgreSQL schema created"

mysql -N -e "SELECT CONCAT('MySQL source rows: users ', (SELECT COUNT(*) FROM legacy_shop.users),
  ', products ', (SELECT COUNT(*) FROM legacy_shop.products), ', orders ', (SELECT COUNT(*) FROM legacy_shop.orders),
  ', order_items ', (SELECT COUNT(*) FROM legacy_shop.order_items))" | tee -a results/timeline.txt

# --- 1. the app, on MySQL -------------------------------------------------------------------------
python3 app/app.py 8 300 > results/raw/app.out 2>&1 &
APP=$!
step "App running on MySQL"
sleep "$BASELINE"

# --- 2. change capture ------------------------------------------------------------------------------
step "Change capture on (MySQL triggers)"
mysql < sql/mysql/03-change-capture.sql
sleep 30

# --- 3. bulk copy -------------------------------------------------------------------------------------
step "Bulk copy starts"
python3 sync/bulk_copy.py 4
step "Bulk copy done"

# --- 4. indexes ---------------------------------------------------------------------------------------
t=$(date +%s%3N); "${PGA[@]}" -f sql/postgres/03-indexes.sql
step "Indexes built in $(( ($(date +%s%3N) - t) / 1000 )) s"

# --- 5. sync ------------------------------------------------------------------------------------------
python3 sync/sync.py > results/raw/sync.out 2>&1 &
SYNC=$!
step "Sync starts"
until [ -f sync-status.json ] && python3 -c "import json,sys; sys.exit(0 if json.load(open('sync-status.json'))['backlog'] < 50 else 1)"; do
  sleep 1
done
step "Sync caught up"
sleep "$STEADY"

# --- 6. verification --------------------------------------------------------------------------------
step "Verification starts"
if ! python3 sync/verify.py; then
  step "Verification FAILED: cutover cancelled, app stays on MySQL"
  exit 1
fi
step "Verification done"
sleep 20

# --- 7. cutover -----------------------------------------------------------------------------------------
step "Cutover starts"
python3 sync/cutover.py
step "App running on PostgreSQL"
wait $SYNC

# --- 8. after -------------------------------------------------------------------------------------------
sleep "$AFTER"
echo stop > state
wait $APP
mysql -N -e "SELECT COUNT(*) FROM legacy_shop._migration_changelog" | sed 's/^/changelog rows left: /' >> results/timeline.txt
step "Done"
