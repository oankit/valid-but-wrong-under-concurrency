"""Figure 1 of the report: kill probability vs budget, seeded mutants (H2) and LLM faults (H3).
Numbers are read from phase6/analysis.txt (section 3c) and phase7/h3/analysis.txt (consistent mode).
  python report/make_figures.py   -> report/fig_kill.pdf
"""
import re
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
B = [10, 20, 40, 80, 160, 320]
COL = {"AWARE": "#257de0", "CONC": "#f47230", "EXH": "#00b894", "SEQ": "#f2a600"}
MK = {"AWARE": "o", "CONC": "s", "EXH": "^", "SEQ": "D"}


def block(text, start, n=4):
    i = text.index(start)
    out = {}
    for line in text[i:].splitlines()[1:1 + n]:
        g = line.split()[0]
        out[g] = [float(x) for x in re.findall(r"B\d+: ([0-9.]+)", line)]
    return out


p6 = (ROOT / "phase6/analysis.txt").read_text(encoding="utf-8")
p6 = p6[p6.index("3c."):]
h2 = block(p6, "pre-registered set")
h3txt = (ROOT / "phase7/h3/analysis.txt").read_text(encoding="utf-8")
h3txt = h3txt[h3txt.index("mode: consistent"):]
h3 = block(h3txt, "concurrency-only LLM faults (")

plt.rcParams.update({"font.size": 8, "font.family": "serif", "axes.edgecolor": "#9c9c9c",
                     "axes.labelcolor": "#222", "xtick.color": "#555", "ytick.color": "#555"})
fig, axes = plt.subplots(1, 2, figsize=(6.7, 1.72), sharey=True)
titles = ["(a) 13 seeded concurrency-only mutants (H2)", "(b) 23 LLM-written concurrency-only faults (H3)"]
for ax, data, t in zip(axes, (h2, h3), titles):
    for g in ["AWARE", "CONC", "EXH", "SEQ"]:
        ax.plot(B, data[g], color=COL[g], lw=2, marker=MK[g], ms=4.5, mec="white", mew=0.8, label=g)
    for g in ["AWARE", "CONC"]:  # direct labels for the two separated lines; legend has all four
        ax.annotate(g, (320, data[g][-1]), xytext=(5, 0), textcoords="offset points",
                    fontsize=7, color="#222", va="center")
    ax.set_xscale("log")
    ax.set_xticks(B, [str(b) for b in B])
    ax.minorticks_off()
    ax.set_xlim(8.5, 520)
    ax.set_ylim(-0.02, 0.7)
    ax.grid(axis="y", color="#e6e6e6", lw=0.6)
    ax.spines[["top", "right"]].set_visible(False)
    ax.set_title(t, fontsize=8, loc="left")
    ax.set_xlabel("budget (policy decisions per run)")
axes[0].set_ylabel("mean kill probability")
axes[0].legend(frameon=False, loc="upper left", fontsize=7)
fig.tight_layout(pad=0.3, w_pad=1.2)
fig.savefig(Path(__file__).with_name("fig_kill.pdf"))

print(h2["AWARE"][-1], h3["AWARE"][-1])
