"""Step 16 - Figure for the predictability section (H5, H6), from existing outputs.

(a) H5 hyperedge prediction: AUC of each score against random and neighbour-built negatives
    (outputs/tables/s11_prediction.csv)
(b) H6 predictability of library status from network position: observed cross-validated AUC and
    the label-permutation null (mean to 95th percentile) (outputs/tables/s12_ml.csv)
(c) H6 feature attribution: mean |SHAP| of the gradient-boosting model, by feature and group
    (outputs/tables/s12_importance.csv)
In s12, the group labelled 'T1' is the keyword subset K of the manuscript.

Run from the project root:
    PYTHONHASHSEED=0 python scripts/s16_predictability_figure.py
Output: outputs/figures/fig6_predictability.pdf
"""
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
TAB, FIG = ROOT / "outputs/tables", ROOT / "outputs/figures"
plt.rcParams.update({"font.family": "sans-serif", "font.size": 8.5, "axes.spines.top": False, "axes.spines.right": False})
C_RAND, C_HARD = "#4477AA", "#CC6677"
C_GRP = {"T1": "#999933", "T2": "#EE6677"}
G_NAME = {"T1": "K: keyword subset", "T2": "T2: library-authored"}
FEAT = {"log_degree": "log(1+degree)", "P": "Participation coefficient", "c": "Constraint", "b": "Betweenness",
        "Dref": "Diversity of references", "Dcit": "Diversity of citing papers"}
SCORE = {"gradient boosting": "Gradient boosting", "Adamic-Adar (mean)": "Adamic–Adar",
         "common neighbours (mean)": "Common neighbours", "generalised CN": "Generalised common neighbours",
         "co-occurrence (mean)": "Past co-occurrence"}

H5 = pd.read_csv(TAB / "s11_prediction.csv")
H6 = pd.read_csv(TAB / "s12_ml.csv")
IMP = pd.read_csv(TAB / "s12_importance.csv")

fig = plt.figure(figsize=(7.0, 7.4))
gs = fig.add_gridspec(2, 2, height_ratios=[1, 1.15], hspace=0.45, wspace=0.55)

# ---------------------------------------------------------------- (a)
ax = fig.add_subplot(gs[0, 0])
order = [k for k in SCORE if k in set(H5.score)]
for j, sc in enumerate(order):
    for neg, col, dy in (("random", C_RAND, 0.15), ("hard", C_HARD, -0.15)):
        r = H5[(H5.score == sc) & (H5.negatives == neg)]
        if len(r):
            ax.plot(r.AUC.iloc[0], -j + dy, "o", color=col, ms=5)
ax.axvline(0.5, color="black", lw=0.6, ls=":")
ax.set_yticks([-j for j in range(len(order))]); ax.set_yticklabels([SCORE[k] for k in order])
ax.set_xlim(0, 1); ax.set_xlabel("AUC (2024–26 hyperedges)")
ax.plot([], [], "o", color=C_RAND, label="random sets"); ax.plot([], [], "o", color=C_HARD, label="neighbour-built sets")
ax.legend(frameon=False, fontsize=7.5, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=1)
ax.set_title("(a) Hyperedge prediction", loc="left", fontsize=9, pad=28)

# ---------------------------------------------------------------- (b)
ax = fig.add_subplot(gs[0, 1])
rows = [(g, m) for g in ("T1", "T2") for m in ("gradient boosting", "logistic")]
for j, (g, m) in enumerate(rows):
    r = H6[(H6.treatment == g) & (H6.model == m)]
    if not len(r):
        continue
    r = r.iloc[0]
    ax.plot([r.null_mean, r.null_95], [-j, -j], color="#BBBBBB", lw=5, solid_capstyle="butt")
    ax.plot(r.auc_mean, -j, "o", color=C_GRP[g], ms=6, zorder=3)
ax.axvline(0.5, color="black", lw=0.6, ls=":")
ax.set_yticks([-j for j in range(len(rows))])
ax.set_yticklabels([f"{G_NAME[g].split(':')[0]} · {'GB' if m.startswith('gradient') else 'logistic'}" for g, m in rows])
ax.set_xlim(0.45, 0.70); ax.set_xlabel("Cross-validated AUC")
ax.plot([], [], color="#BBBBBB", lw=5, label="permutation null (mean–95th pct.)")
ax.plot([], [], "o", color="#555555", label="observed")
ax.legend(frameon=False, fontsize=7.5, loc="lower left", bbox_to_anchor=(0, 1.0))
ax.set_title("(b) Library status from network position", loc="left", fontsize=9, pad=28)

# ---------------------------------------------------------------- (c)
ax = fig.add_subplot(gs[1, :])
IMP["name"] = IMP.feature.map(lambda f: FEAT.get(f, f.replace("comm_", "Community ").replace("residual", "small communities")))
tot = IMP.groupby("name").importance.sum().sort_values(ascending=False)
top = list(tot.index[:10])[::-1]
h = 0.38
for k, g in enumerate(("T1", "T2")):
    d = IMP[IMP.treatment == g].set_index("name").importance.reindex(top).fillna(0)
    ax.barh(np.arange(len(top)) + (h / 2 if g == "T1" else -h / 2), d.values, height=h, color=C_GRP[g], label=G_NAME[g])
ax.set_yticks(np.arange(len(top))); ax.set_yticklabels(top)
method = IMP.method.iloc[0] if "method" in IMP else "importance"
ax.set_xlabel(f"{method} (gradient boosting)")
ax.legend(frameon=False, fontsize=7.5, loc="lower right")
ax.set_title("(c) Features predicting library status", loc="left", fontsize=9)

fig.savefig(FIG / "fig6_predictability.pdf", bbox_inches="tight")
print("written: outputs/figures/fig6_predictability.pdf")
