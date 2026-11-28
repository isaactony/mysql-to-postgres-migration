"""Build the article charts from results/ (app.csv, sync.csv, timeline.txt, cutover.json).

Usage: python scripts/charts.py   -> images/*.png and results/summary.md
"""
import csv, json, re, statistics as st, datetime as dt
from pathlib import Path
from zoneinfo import ZoneInfo
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

ROOT = Path(__file__).resolve().parent.parent
RES, IMG = ROOT / "results", ROOT / "images"
IMG.mkdir(exist_ok=True)
TZ = ZoneInfo("Europe/Berlin")
DAY = dt.date(2026, 11, 28)
SURFACE, INK, INK2, GRID = "#fcfcfb", "#1f1f1e", "#5f5e58", "#e6e5e0"
MYSQL, PG, YELLOW, RED, GREY = "#eb6834", "#2a78d6", "#e8b931", "#e0443e", "#b9b7ae"
NOTE = "Contabo Cloud VPS Plus 4 (4 vCPU, 8 GB) · MySQL 8.0.46 → PostgreSQL 17.12 · app: 8 threads, ~300 requests/s"


def style(ax, title, ylabel=None, xlabel=None):
    ax.figure.patch.set_facecolor(SURFACE); ax.set_facecolor(SURFACE)
    ax.set_title(title, loc="left", color=INK, fontsize=14, fontweight="bold", pad=14)
    if ylabel: ax.set_ylabel(ylabel, color=INK2, fontsize=10)
    if xlabel: ax.set_xlabel(xlabel, color=INK2, fontsize=10)
    for s in ("top", "right"): ax.spines[s].set_visible(False)
    for s in ("left", "bottom"): ax.spines[s].set_color(GRID)
    ax.tick_params(colors=INK2, length=0)
    ax.yaxis.grid(True, color=GRID, lw=0.8); ax.set_axisbelow(True)


def save(fig, name):
    fig.text(0.01, 0.012, NOTE, color=INK2, fontsize=7.5)
    fig.tight_layout(rect=(0, 0.035, 1, 1))
    fig.savefig(IMG / name, facecolor=SURFACE); plt.close(fig)
    print("wrote images/" + name)


def epoch(hms):
    h, m, s = map(int, hms.split(":"))
    return dt.datetime.combine(DAY, dt.time(h, m, s), TZ).timestamp()


timeline = (RES / "timeline.txt").read_text()
ev = {msg: epoch(t) for t, msg in re.findall(r"== (\d\d:\d\d:\d\d) (.+)", timeline)}
def at(prefix):
    return next(v for k, v in ev.items() if k.startswith(prefix))

app = [r for r in csv.DictReader(open(RES / "raw" / "app.csv"))]
for r in app:
    r["t"] = float(r["ts"])
sync = [r for r in csv.DictReader(open(RES / "raw" / "sync.csv"))]
cut = json.loads((RES / "cutover.json").read_text())
T0 = app[0]["t"]
m = lambda t: (t - T0) / 60

# ------------------------------------------------------------------ 1. the whole run
fig, ax = plt.subplots(figsize=(11, 5), dpi=160)
xs = [m(r["t"]) for r in app]
my_ops = [int(r["mysql_ops"]) for r in app]; pg_ops = [int(r["postgres_ops"]) for r in app]
ax.stackplot(xs, my_ops, pg_ops, colors=[MYSQL, PG], alpha=0.9, labels=["Served by MySQL", "Served by PostgreSQL"], zorder=2)
spans = [("Bulk copy", at("Bulk copy starts"), at("Bulk copy done"), YELLOW),
         ("Sync down (bug)", at("Sync starts"), at("sync crashed"), GREY),
         ("Verify\nevery row", at("Verification starts"), at("Verification done"), YELLOW)]
for label, a, b, c in spans:
    ax.axvspan(m(a), m(b), ymin=0.76, color=c, alpha=0.55, lw=0, zorder=1)
    ax.text((m(a) + m(b)) / 2, 392, label, ha="center", va="top", fontsize=8.5, color=INK)
for label, t in (("Change capture on", at("Change capture on")), ("Cutover", cut["t_pause"])):
    ax.axvline(m(t), color=INK, lw=1, ls=(0, (4, 3)))
    ax.text(m(t) + 0.15, 330 if label == "Cutover" else 360, label, fontsize=8.5, color=INK, fontweight="bold")
ax.set_ylim(0, 400); ax.set_xlim(0, xs[-1])
errs = sum(int(r["errors"]) for r in app); wrong = sum(int(r["wrong"]) for r in app)
total = sum(my_ops) + sum(pg_ops)
ax.text(0.99, 0.04, f"{total:,} requests · {errs} failed · {wrong} wrong answers", transform=ax.transAxes,
        ha="right", fontsize=10, fontweight="bold", color=INK, bbox=dict(fc=SURFACE, ec=GRID, pad=5))
ax.legend(loc="lower left", frameon=False, labelcolor=INK)
style(ax, "Application requests per second during the whole migration", "Requests per second", "Minutes")
save(fig, "01-traffic-timeline.png")

# ------------------------------------------------------------------ 2. cutover close-up
win = [r for r in app if cut["t_pause"] - 12 <= r["t"] <= cut["t_pause"] + 12]
fig, ax = plt.subplots(figsize=(10, 5), dpi=160)
xs = [r["t"] - cut["t_pause"] for r in win]
ax.bar(xs, [int(r["mysql_ops"]) for r in win], 0.8, color=MYSQL, label="Requests served by MySQL")
ax.bar(xs, [int(r["postgres_ops"]) for r in win], 0.8, bottom=[int(r["mysql_ops"]) for r in win], color=PG,
       label="Requests served by PostgreSQL")
ax.set_ylim(0, 480); ax.set_ylabel("Requests in that second", color=INK2)
ax2 = ax.twinx()
ax2.plot(xs, [float(r["write_max_ms"]) for r in win], color=RED, lw=2, marker="o", ms=4, label="Slowest write in that second")
ax2.set_ylabel("Slowest write (ms)", color=RED); ax2.set_ylim(0, 130); ax2.tick_params(colors=RED, length=0)
for s in ("top",): ax2.spines[s].set_visible(False)
pk = max(win, key=lambda r: float(r["write_max_ms"]))
ax2.annotate(f"Writes held for {cut['write_pause_total_s'] * 1000:.0f} ms\nslowest write {float(pk['write_max_ms']):.0f} ms",
             (pk["t"] - cut["t_pause"], float(pk["write_max_ms"])), xytext=(3.5, 118), fontsize=9, color=INK,
             arrowprops=dict(arrowstyle="->", color=INK2))
h1, l1 = ax.get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels()
ax.legend(h1 + h2, l1 + l2, loc="upper left", frameon=False, labelcolor=INK, fontsize=9, ncol=1)
style(ax, "The cutover, second by second", xlabel="Seconds from the start of the write pause")
ax2.spines["right"].set_color(GRID)
save(fig, "02-cutover-closeup.png")

# ------------------------------------------------------------------ 3. sync catching up
fig, ax = plt.subplots(figsize=(10, 4.6), dpi=160)
s0 = float(sync[0]["ts"])
end = cut["t_pause"]
xs = [float(r["ts"]) - s0 for r in sync if float(r["ts"]) <= end]
ys = [max(int(r["backlog"]), 0.8) for r in sync if float(r["ts"]) <= end]
ax.plot(xs, ys, color=PG, lw=2)
ax.fill_between(xs, ys, 0.8, color=PG, alpha=0.12)
ax.set_yscale("log"); ax.set_ylim(0.8, 500000)
ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}" if v >= 1 else "0"))
caught = next(float(r["ts"]) - s0 for r in sync if int(r["backlog"]) < 50)
ax.annotate(f"{int(sync[0]['backlog']):,} changes waiting\n(sync had been down for 18 minutes)",
            (xs[0], ys[0]), xytext=(40, 120000), fontsize=9, color=INK, arrowprops=dict(arrowstyle="->", color=INK2))
ax.annotate(f"caught up after {caught:.0f} s", (caught, 40), xytext=(caught + 40, 2000), fontsize=9, color=INK,
            arrowprops=dict(arrowstyle="->", color=INK2))
ax.axvspan(at("Verification starts") - s0, at("Verification done") - s0, color=YELLOW, alpha=0.25, lw=0)
ax.text((at("Verification starts") + at("Verification done")) / 2 - s0, 150000, "verification", ha="center",
        fontsize=8.5, color=INK)
style(ax, "Changes waiting to reach PostgreSQL", "Changes waiting (log scale)", "Seconds after sync (re)started")
save(fig, "03-sync-backlog.png")

# ------------------------------------------------------------------ 4. latency before/after
def med(rows, col):
    return st.median(float(r[col]) for r in rows)
phases = {
    "MySQL, before\nchange capture": [r for r in app if r["t"] < at("Change capture on") - 2],
    "MySQL, triggers on,\nduring bulk copy": [r for r in app if at("Bulk copy starts") + 2 < r["t"] < at("Bulk copy done") - 2],
    "MySQL, triggers on,\nsync running": [r for r in app if at("Sync caught up") + 2 < r["t"] < at("Verification starts") - 2],
    "PostgreSQL,\nafter cutover": [r for r in app if r["t"] > cut["t_resume"] + 5],
}
fig, ax = plt.subplots(figsize=(10, 4.8), dpi=160)
w = 0.2
for i, (col, label, c) in enumerate((("read_p50_ms", "Read, median", "#9cc3ee"), ("read_p99_ms", "Read, p99", PG),
                                     ("write_p50_ms", "Write, median", "#f3b48e"), ("write_p99_ms", "Write, p99", MYSQL))):
    for j, rows in enumerate(phases.values()):
        v = med(rows, col)
        ax.bar(j + (i - 1.5) * w, v, w * 0.92, color=c, label=label if j == 0 else None)
        ax.text(j + (i - 1.5) * w, v + 0.2, f"{v:.1f}", ha="center", va="bottom", fontsize=7.5, color=INK)
ax.set_xticks(range(len(phases)), list(phases))
ax.legend(frameon=False, labelcolor=INK, ncol=4, loc="upper left", fontsize=9)
ax.set_ylim(0, max(med(rows, "write_p99_ms") for rows in phases.values()) * 1.35)
style(ax, "What the application felt: response times in each phase", "Milliseconds (median of per-second values)")
save(fig, "04-latency-by-phase.png")

# ------------------------------------------------------------------ summary
lines = ["| Phase | Seconds | Read p50 | Read p99 | Write p50 | Write p99 |", "|---|---|---|---|---|---|"]
for k, rows in phases.items():
    lines.append(f"| {k.replace(chr(10), ' ')} | {len(rows)} | {med(rows, 'read_p50_ms'):.2f} | {med(rows, 'read_p99_ms'):.2f} | "
                 f"{med(rows, 'write_p50_ms'):.2f} | {med(rows, 'write_p99_ms'):.2f} |")
lines += ["", f"Requests: {total:,} ({sum(my_ops):,} MySQL, {sum(pg_ops):,} PostgreSQL), failed {errs}, wrong {wrong}",
          f"Cutover write pause: {cut['write_pause_total_s'] * 1000:.0f} ms; slowest write in that second {float(pk['write_max_ms']):.0f} ms",
          f"Sync caught up {int(sync[0]['backlog']):,} changes in {caught:.0f} s"]
(RES / "summary.md").write_text("\n".join(lines) + "\n")
print("\n".join(lines))
