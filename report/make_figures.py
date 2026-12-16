"""Figure 3 of the report: kill probability vs budget, planted mutants (H2) and LLM faults (H3).
Computed from the audit reruns, where a denied request's error is logged at once
(audit/results-h2, audit/results-h3; see audit/rerun_fix.py). Cohorts are passed in H2/H3 below.
  python report/make_figures.py   -> report/fig_kill.pdf
"""
import csv
import json
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
B = [10, 20, 40, 80, 160, 320]
COL = {"AWARE": "#257de0", "CONC": "#f47230", "EXH": "#00b894", "SEQ": "#f2a600"}
MK = {"AWARE": "o", "CONC": "s", "EXH": "^", "SEQ": "D"}
COH = json.loads((ROOT / "audit" / "cohorts.json").read_text(encoding="utf-8"))


def curves(d, units):
    kills = defaultdict(list)
    for p in d.glob("*__*.csv"):
        for r in csv.DictReader(p.open(encoding="utf-8")):
            if r["unit"] in units:
                kills[(r["unit"], r["gen"])].append(int(r["first_kill"]) if r["first_kill"] else None)
    # SEQ finishes every call before the next request, so the audit fix cannot change it;
    # where a SEQ rerun is missing, reuse the original Phase 6 SEQ runs
    for u in units:
        if not kills[(u, "SEQ")]:
            p = ROOT / "phase6" / "results" / f"{u}__SEQ.csv"
            kills[(u, "SEQ")] = [int(r["first_kill"]) if r["first_kill"] else None
                                 for r in csv.DictReader(p.open(encoding="utf-8")) if r["unit"] == u]
    return {g: [st.mean(sum(k is not None and k <= b for k in kills[(u, g)]) / len(kills[(u, g)]) for u in units)
                for b in B] for g in ["AWARE", "CONC", "EXH", "SEQ"]}


h2 = curves(ROOT / "audit" / "results-h2", COH["h2"])
h3 = curves(ROOT / "audit" / "results-h3", COH["h3"])

plt.rcParams.update({"font.size": 8, "font.family": "serif", "axes.edgecolor": "#9c9c9c",
                     "axes.labelcolor": "#222", "xtick.color": "#555", "ytick.color": "#555"})
fig, axes = plt.subplots(1, 2, figsize=(6.7, 1.72), sharey=True)
titles = [f"(a) {len(COH['h2'])} planted overlap-only bugs (H2)", f"(b) {len(COH['h3'])} overlap-only LLM faults (H3)"]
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
