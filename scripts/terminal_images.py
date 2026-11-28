"""Render results/terminal-output/*.txt as terminal-style PNGs in images/terminal/."""
import pathlib, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "images" / "terminal"; OUT.mkdir(parents=True, exist_ok=True)
BG, FG, PROMPT, COMMENT = "#1e1f22", "#e6e6e3", "#7fd17f", "#8a8a85"
for f in sorted((ROOT / "results" / "terminal-output").glob("*.txt")):
    lines = f.read_text().rstrip("\n").expandtabs(4).split("\n")
    width = max(len(l) for l in lines)
    fig = plt.figure(figsize=(max(6, width * 0.085 + 0.6), len(lines) * 0.22 + 0.7), dpi=160)
    fig.patch.set_facecolor(BG)
    for i, (x, c) in enumerate([(0.02, "#ff5f57"), (0.045, "#febc2e"), (0.07, "#28c840")]):
        fig.text(x if width > 60 else x * 1.3, 1 - 0.18 / (len(lines) * 0.22 + 0.7), "●", color=c, fontsize=10, va="center")
    y0 = 1 - 0.45 / (len(lines) * 0.22 + 0.7); dy = 0.22 / (len(lines) * 0.22 + 0.7)
    for i, line in enumerate(lines):
        color = FG
        if line.startswith("$ "):
            cmd, _, comment = line.partition("   #")
            fig.text(0.02, y0 - i * dy, "$", color=PROMPT, family="monospace", fontsize=9, va="top")
            fig.text(0.02, y0 - i * dy, "  " + cmd[2:] + ("" if not comment else ""), color=FG, family="monospace", fontsize=9, va="top", fontweight="bold")
            if comment:
                fig.text(0.02, y0 - i * dy, " " * (len(cmd) + 3) + "#" + comment, color=COMMENT, family="monospace", fontsize=9, va="top")
            continue
        if "FATAL" in line or "Error" in line or "error" in line: color = "#ff8f8f"
        fig.text(0.02, y0 - i * dy, line, color=color, family="monospace", fontsize=9, va="top")
    fig.savefig(OUT / (f.stem + ".png"), facecolor=BG); plt.close(fig)
    print(OUT / (f.stem + ".png"))
