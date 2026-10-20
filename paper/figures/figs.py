"""Figures 2 (prevalence) and 3 (waste) of the paper. Run from anywhere: python paper/figures/figs.py
The prevalence values are the output of summarize.py (RQ1); the waste figure reads rq4/savings.csv.
"""
import csv, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
plt.rcParams.update({"font.family": "Liberation Serif", "font.size": 7.5, "axes.linewidth": 0.5,
                     "pdf.fonttype": 42})
INK, MUTED, GRID = "#0b0b0b", "#52514e", "#dcdcd8"
BLUE, ORANGE = "#2a78d6", "#eb6834"
import os
SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")   # repository root (reads rq4/savings.csv)

# Fig 2: prevalence per smell (values from summarize.py, Table 4)
smells = ["S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8"]
repo = [94.9, 73.7, 75.9, 93.0, 54.5, 17.0, 54.6, 45.8]
files = [73.9, 22.1, 31.6, 34.8, 14.8, 4.3, 15.4, 10.1]
fig, ax = plt.subplots(figsize=(3.45, 2.15), dpi=300)
w, x = 0.38, range(len(smells))
b1 = ax.bar([i - w / 2 - 0.01 for i in x], repo, w, color=BLUE, label="Repositories (n = 817)")
b2 = ax.bar([i + w / 2 + 0.01 for i in x], files, w, color=ORANGE, hatch="////", edgecolor="white", linewidth=0,
            label="Workflow files (n = 8,941)")
for bars in (b1, b2):
    for r in bars:
        ax.text(r.get_x() + r.get_width() / 2, r.get_height() + 1.2, f"{r.get_height():.0f}", ha="center",
                va="bottom", fontsize=6, color=INK)
ax.set_xticks(list(x)); ax.set_xticklabels(smells, color=INK)
ax.set_ylim(0, 112); ax.set_yticks([0, 25, 50, 75, 100])
ax.set_ylabel("Share with the smell (percent)", color=INK)
ax.yaxis.grid(True, color=GRID, linewidth=0.5); ax.set_axisbelow(True)
for s in ("top", "right"): ax.spines[s].set_visible(False)
ax.spines["left"].set_color(MUTED); ax.spines["bottom"].set_color(MUTED)
ax.tick_params(colors=MUTED, length=2)
ax.legend(frameon=False, fontsize=6.8, loc="upper right", ncol=1, bbox_to_anchor=(1.0, 1.08))
fig.tight_layout(pad=0.3); fig.savefig("fig_prevalence.pdf"); plt.close(fig)

# Fig 3: waste per repository (RQ4, smells_unchanged, multiplier 1.5)
rows = [r for r in csv.DictReader(open(f"{SRC}/rq4/savings.csv"))
        if r["filter"] == "smells_unchanged" and r["multiplier"] == "1.5"]
rows = [r for r in rows if float(r["waste_minutes"]) > 0]
rows.sort(key=lambda r: float(r["waste_pct"]))
names = [r["repo"].split("/")[1] for r in rows]; vals = [float(r["waste_pct"]) for r in rows]
mins = [float(r["waste_minutes"]) for r in rows]
fig, ax = plt.subplots(figsize=(3.45, 1.9), dpi=300)
bars = ax.barh(names, vals, color=BLUE, height=0.62)
for r, v, m in zip(bars, vals, mins):
    ax.text(v + 0.6, r.get_y() + r.get_height() / 2, f"{v:.1f}  ({m:.0f} min)", va="center", fontsize=6.5, color=INK)
ax.set_xlim(0, 46); ax.set_xlabel("Share of the repository's job minutes (percent)", color=INK)
ax.xaxis.grid(True, color=GRID, linewidth=0.5); ax.set_axisbelow(True)
for s in ("top", "right"): ax.spines[s].set_visible(False)
ax.spines["left"].set_color(MUTED); ax.spines["bottom"].set_color(MUTED)
ax.tick_params(colors=MUTED, length=2); ax.tick_params(axis="y", colors=INK)
fig.tight_layout(pad=0.3); fig.savefig("fig_waste.pdf"); plt.close(fig)
print(len(rows), "repos with waste")
