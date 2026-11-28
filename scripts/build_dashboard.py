"""Generate the "MySQL -> PostgreSQL migration" Grafana dashboard.

Usage: python3 scripts/build_dashboard.py  -> grafana/dashboards/migration.json
Uses the app and sync metrics written to node_exporter's textfile collector, plus
mysqld_exporter and postgres_exporter.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "grafana" / "dashboards" / "migration.json"
DS = {"type": "prometheus", "uid": "prometheus"}
RI = "$__rate_interval"
MYSQL, PG, RED, YELLOW, GREEN, GREY, PURPLE = "#eb6834", "#2a78d6", "#e0443e", "#e8b931", "#3fa45b", "#8e8e8e", "#8c63c9"
_id = 0


def nid():
    global _id
    _id += 1
    return _id


def target(expr, legend="", ref="A"):
    return {"datasource": DS, "expr": expr, "legendFormat": legend, "refId": ref, "range": True}


def color(name, c, extra=None):
    return {"matcher": {"id": "byName", "options": name},
            "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": c}}] + (extra or [])}


def stat(title, expr, x, unit="none", c=PG, decimals=0, steps=None, desc=""):
    fc = {"unit": unit, "decimals": decimals}
    fc["color"] = {"mode": "thresholds"} if steps else {"mode": "fixed", "fixedColor": c}
    if steps:
        fc["thresholds"] = {"mode": "absolute", "steps": steps}
    return {"id": nid(), "type": "stat", "title": title, "description": desc, "datasource": DS,
            "gridPos": {"x": x, "y": 0, "w": 4, "h": 5}, "targets": [target(expr)],
            "options": {"colorMode": "background", "graphMode": "area", "justifyMode": "center",
                        "textMode": "value", "reduceOptions": {"calcs": ["lastNotNull"]}},
            "fieldConfig": {"defaults": fc, "overrides": []}}


def ts(title, targets, x, y, w=12, h=8, unit="short", stack=False, overrides=None, desc="", minv=0, log=False):
    custom = {"lineWidth": 2, "fillOpacity": 30 if stack else 10, "showPoints": "never", "spanNulls": True,
              "stacking": {"mode": "normal" if stack else "none"}, "gradientMode": "opacity"}
    if log:
        custom["scaleDistribution"] = {"type": "log", "log": 10}
    d = {"unit": unit, "custom": custom, "color": {"mode": "palette-classic"}}
    if minv is not None:
        d["min"] = minv
    return {"id": nid(), "type": "timeseries", "title": title, "description": desc, "datasource": DS,
            "gridPos": {"x": x, "y": y, "w": w, "h": h}, "targets": targets,
            "options": {"legend": {"displayMode": "list", "placement": "bottom", "showLegend": True},
                        "tooltip": {"mode": "multi", "sort": "desc"}},
            "fieldConfig": {"defaults": d, "overrides": overrides or []}}


def row(title, y):
    return {"id": nid(), "type": "row", "title": title, "collapsed": False,
            "gridPos": {"x": 0, "y": y, "w": 24, "h": 1}, "panels": []}


panels = [
    stat("App requests / s on MySQL", f'sum(rate(migration_app_ops_total{{backend="mysql"}}[{RI}]))', 0, c=MYSQL),
    stat("App requests / s on PostgreSQL", f'sum(rate(migration_app_ops_total{{backend="postgres"}}[{RI}]))', 4, c=PG),
    stat("Failed requests (total)", "max(migration_app_errors_total)", 8,
         steps=[{"color": GREEN, "value": None}, {"color": RED, "value": 1}],
         desc="Requests that raised an error since the app started."),
    stat("Wrong results (total)", "max(migration_app_wrong_results_total)", 12,
         steps=[{"color": GREEN, "value": None}, {"color": RED, "value": 1}],
         desc="Requests that succeeded but returned the wrong answer, e.g. a login that found no user."),
    stat("Changes waiting to sync", "max(migration_sync_backlog)", 16, c=YELLOW,
         desc="Rows changed in MySQL that PostgreSQL hasn't received yet."),
    stat("Sync lag", "max(migration_sync_lag_seconds)", 20, unit="s", decimals=2, c=PURPLE,
         desc="Age of the oldest change PostgreSQL hasn't received yet."),

    row("Where the application's traffic goes", 5),
    ts("App requests per second, by database",
       [target(f"sum by (backend) (rate(migration_app_ops_total[{RI}]))", "{{backend}}")],
       0, 6, stack=True, overrides=[color("mysql", MYSQL), color("postgres", PG)]),
    ts("App response time (p99, per second)",
       [target('max by (kind) (migration_app_latency_p99_ms)', "{{kind}} p99"),
        target("max(migration_app_write_wait_max_ms)", "longest write wait (cutover)", "B")],
       12, 6, unit="ms", log=True, minv=None,
       overrides=[color("read p99", PG), color("write p99", MYSQL), color("longest write wait (cutover)", RED)]),

    row("Keeping PostgreSQL in step", 14),
    ts("Changes waiting to sync",
       [target("max(migration_sync_backlog)", "rows changed in MySQL, not yet in PostgreSQL")],
       0, 15, overrides=[color("rows changed in MySQL, not yet in PostgreSQL", YELLOW)]),
    ts("Sync lag", [target("max(migration_sync_lag_seconds)", "oldest unsynced change")],
       12, 15, unit="s", overrides=[color("oldest unsynced change", PURPLE)]),

    row("The databases", 23),
    ts("Database work per second",
       [target(f"sum(rate(mysql_global_status_queries[{RI}]))", "MySQL queries/s"),
        target(f'sum(rate(pg_stat_database_xact_commit{{datname="legacy_shop"}}[{RI}]))', "PostgreSQL transactions/s", "B")],
       0, 24, log=True, minv=None, overrides=[color("MySQL queries/s", MYSQL), color("PostgreSQL transactions/s", PG)]),
    ts("CPU by mode",
       [target(f'sum by (mode) (rate(node_cpu_seconds_total{{mode=~"user|system|iowait"}}[{RI}]))'
               ' / scalar(count(node_cpu_seconds_total{mode="idle"}))', "{{mode}}")],
       12, 24, unit="percentunit", stack=True,
       overrides=[color("user", PG), color("system", MYSQL), color("iowait", YELLOW)]),
]
dash = {"uid": "mysql-pg-migration", "title": "MySQL to PostgreSQL migration", "tags": ["migration"],
        "timezone": "browser", "schemaVersion": 39, "version": 1, "refresh": "5s",
        "time": {"from": "now-30m", "to": "now"}, "graphTooltip": 1, "panels": panels}
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(dash, indent=2) + "\n")
print(f"wrote {OUT.relative_to(ROOT)} ({len(panels)} panels)")
