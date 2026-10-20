"""Figure 1 (architecture) of the paper, drawn with matplotlib: python paper/figures/fig_arch.py -> fig_arch.pdf"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
plt.rcParams.update({"font.family": "Liberation Serif", "font.size": 7.5, "pdf.fonttype": 42})
INK, MUTED, FILL = "#0b0b0b", "#52514e", "#e6eefb"
W, H = 7.1, 2.05
fig = plt.figure(figsize=(W, H), dpi=300)
ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, W); ax.set_ylim(0, H); ax.axis("off")
bw, bh, gap = 1.0, 0.62, 0.2
def box(i, y, text, shaded=False):
    x = 0.05 + i * (bw + gap)
    ax.add_patch(FancyBboxPatch((x + 0.04, y - bh / 2 + 0.04), bw - 0.08, bh - 0.08,
                 boxstyle="round,pad=0.04,rounding_size=0.08", fc=FILL if shaded else "white", ec=MUTED, lw=0.7))
    ax.text(x + bw / 2, y, text, ha="center", va="center", color=INK, linespacing=1.15)
    return x
def arrow(x1, y1, x2, y2, head=True, **kw):
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                arrowprops=dict(arrowstyle="-|>" if head else "-", color=MUTED, lw=0.7, shrinkA=0, shrinkB=0,
                                mutation_scale=7, **kw))
yt, yb = 1.50, 0.45
top = ["GitHub REST API\n(workflow files,\nrun history)", "Fetch module\n(retry, rate-limit\nwait)", "Detector\nrules for S1 to S8\n(parsed YAML)",
       "Repair engine\n(round-trip edit,\nminimal diff)", "Safety checks\n(parse, smell gone,\nsteps same, actionlint)", "Repaired YAML\nand diff"]
xs = [box(i, yt, t, shaded=i in (0, 5)) for i, t in enumerate(top)]
sav = box(4, yb, "Savings estimator\n(S1 timeouts, S2\noverlaps, union)")
res = box(5, yb, "Minutes\nand cost", shaded=True)
for i in range(5):
    arrow(xs[i] + bw - 0.0, yt, xs[i + 1] + 0.0, yt)
arrow(xs[4] + bw, yb, xs[5], yb)                       # savings -> result
# fetch -> down -> right to savings; detector joins the line
fx, dx = xs[1] + bw / 2, xs[2] + bw / 2
arrow(fx, yt - bh / 2 + 0.04, fx, yb, head=False)
arrow(fx, yb, xs[4], yb)
arrow(dx, yt - bh / 2 + 0.04, dx, yb, head=False)
ax.text(fx + 0.05, 0.95, "runs, jobs", ha="left", va="center", fontsize=6.8, color=MUTED)
ax.text(dx + 0.05, 0.95, "findings", ha="left", va="center", fontsize=6.8, color=MUTED)
ax.text(xs[4] + bw + gap / 2, yt + 0.11, "pass", ha="center", va="center", fontsize=6.3, color=MUTED)
fig.savefig("fig_arch.pdf"); plt.close(fig)
