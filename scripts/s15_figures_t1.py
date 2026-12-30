"""Step 15 - Figures 3 and 4 with T1 = library-related papers (74) and T2 = library-authored papers.

Fig. 3 (confirmatory forest): standardised effects and 90% bootstrap CIs, read from
    T1: outputs/tables/s14_t1_sense_tests.csv   (group 'T1i institutional')
    T2: outputs/tables/s08b_sensitivity.csv     (variant 'main', treatment 'T2')
Fig. 4 (citation, funding, isolation): ratios and 95% CIs from outputs/tables/s14_t1_sense_models.csv
    (terms T1i and T2; isolation with the additional controls, marked with a dagger).
The numbers are the same as in Tables 1 and 2 of the manuscript.

Run from the project root (after s14):
    PYTHONHASHSEED=0 python scripts/s15_figures_t1.py
Output: outputs/figures/fig3_confirmatory_forest.pdf, fig4_secondary_forest.pdf
"""
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FixedLocator, NullLocator, FormatStrFormatter

ROOT = Path(__file__).resolve().parents[1]
TAB, FIG = ROOT / "outputs/tables", ROOT / "outputs/figures"
plt.rcParams.update({"font.family": "sans-serif", "font.size": 9, "axes.spines.top": False, "axes.spines.right": False})
COL = {"T1": "#4477AA", "T2": "#EE6677"}
NAME = {"T1": "T1 library-related", "T2": "T2 library-authored"}
MNAME = {"P": "Participation coefficient", "c": "Brokerage (−constraint)", "b": "Betweenness",
         "Dref": "Diversity of references", "Dcit": "Diversity of citing papers"}

# ------------------------------------------------------------------ Fig. 3
t1 = pd.read_csv(TAB / "s14_t1_sense_tests.csv")
t1 = t1[t1.group == "T1i institutional"].set_index("measure")
t2 = pd.read_csv(TAB / "s08b_sensitivity.csv")
t2 = t2[(t2.variant == "main") & (t2.treatment == "T2")].set_index("measure")
fig, ax = plt.subplots(figsize=(6.4, 4.0))
yt, yl, y = [], [], 0
for g, d in (("T1", t1), ("T2", t2)):
    for m in ("P", "c", "b", "Dref", "Dcit"):
        r = d.loc[m]
        s = -1 if m == "c" else 1
        est, lo, hi = s * r.std_effect, s * r.ci90_lo, s * r.ci90_hi
        lo, hi = min(lo, hi), max(lo, hi)
        ax.plot([lo, hi], [y, y], color=COL[g], lw=3, solid_capstyle="butt")
        ax.plot(est, y, "o", color="white", mec=COL[g], ms=5, zorder=3)
        yl.append(f"{NAME[g]} · {MNAME[m]}" + ("  ≡" if (lo > -0.2 and hi < 0.2) else ""))
        yt.append(y); y -= 1
    y -= 0.6
ax.axvspan(-0.2, 0.2, color="#00000010", lw=0)
ax.axvline(0, color="black", lw=0.6)
ax.set_yticks(yt); ax.set_yticklabels(yl)
ax.set_xlabel("Standardised difference (SD): library papers − comparison papers")
fig.tight_layout(); fig.savefig(FIG / "fig3_confirmatory_forest.pdf", bbox_inches="tight"); plt.close(fig)

# ------------------------------------------------------------------ Fig. 4
M = pd.read_csv(TAB / "s14_t1_sense_models.csv")
pick = [("citations (NB, rate ratio)", "Citations (rate ratio)"), ("funded (logit, odds ratio)", "Funded (odds ratio)"),
        ("grants (NB, rate ratio)", "Number of grants (rate ratio)"),
        ("isolated + shares (logit, odds ratio)", "Isolated in G_c (odds ratio)†")]
fig, ax = plt.subplots(figsize=(6.4, 3.0))
yt, yl, y = [], [], 0
for mod, nm in pick:
    for g, term, dy in (("T1", "T1i", 0.18), ("T2", "T2", -0.18)):
        r = M[(M.model == mod) & (M.term == term)].iloc[0]
        ax.plot([r.lo, r.hi], [y + dy, y + dy], color=COL[g], lw=2)
        ax.plot(r.ratio, y + dy, "o", color="white", mec=COL[g], ms=5, zorder=3)
    yt.append(y); yl.append(nm); y -= 1
ax.set_xscale("log"); ax.axvline(1, color="black", lw=0.6)
ax.xaxis.set_major_locator(FixedLocator([0.1, 0.2, 0.3, 0.5, 0.75, 1, 1.5, 2, 3, 5]))
ax.xaxis.set_minor_locator(NullLocator()); ax.xaxis.set_major_formatter(FormatStrFormatter("%g"))
ax.set_yticks(yt); ax.set_yticklabels(yl)
for g in ("T1", "T2"):
    ax.plot([], [], color=COL[g], lw=2, label=NAME[g])
ax.legend(frameon=False, fontsize=8, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2)
ax.set_xlabel("Ratio (95% CI), log scale; † with additional controls")
fig.tight_layout(); fig.savefig(FIG / "fig4_secondary_forest.pdf", bbox_inches="tight"); plt.close(fig)
print("written: fig3_confirmatory_forest.pdf, fig4_secondary_forest.pdf")
