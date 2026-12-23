"""Step 7 - Matched controls for T1 (topic) and T2 (library-affiliated author).

Pre-registered (memo s3): k = 5 controls without replacement; exact strata = year band x
Dimensions type x (primary FoR 46 vs other); Mahalanobis nearest neighbour on
(log(1+degree in G_c), log(1+|R_i|)) with caliper 0.25 SD on each coordinate.
Control pool = papers in neither L1 nor L2.

Run from the project root:
    python scripts/s07_matching.py

Outputs
    data/02_processed/matches_T1.csv, matches_T2.csv   treated, control, rank, distance, stratum
    outputs/tables/s07_balance.csv                     standardised mean differences
    outputs/logs/s07_summary.txt                       (UPLOAD THIS)
"""
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data/02_processed"
TAB = ROOT / "outputs/tables"
LOG = ROOT / "outputs/logs"
K, CAL = 5, 0.25

N = pd.read_csv(PROC / "nodes_corpus.csv").merge(pd.read_csv(PROC / "communities.csv"), on="dim_id")
N["ldeg"] = np.log1p(N.degree)
N["lrefs"] = np.log1p(N.n_refs)
N["yband"] = pd.cut(N.year, [0, 2018, 2020, 2022, 2024, 2100], labels=["<=2018", "19-20", "21-22", "23-24", "25+"]).astype(str)
N["for46"] = N.for_primary.fillna("").str.startswith("46").map({True: "46", False: "other"})
N["stratum"] = N.yband + "|" + N.type.astype(str) + "|" + N.for46
X = ["ldeg", "lrefs"]
sd = N[X].std().values
VI = np.linalg.inv(np.cov(N[X].values.T))
pool_mask = (N.lib_topic == 0) & (N.lib_author == 0)

def match(treat_col):
    T = N[N[treat_col] == 1]
    Cp = N[pool_mask]
    used, rows, unmatched = set(), [], []
    # hardest first: fewest eligible controls within stratum and caliper
    def eligible(t):
        c = Cp[(Cp.stratum == t.stratum)]
        ok = (np.abs(c[X].values - t[X].values.astype(float)) <= CAL * sd).all(axis=1)
        return c[ok]
    order = sorted(T.itertuples(), key=lambda t: len(eligible(N.loc[t.Index])))
    for t in order:
        t = N.loc[t.Index]
        c = eligible(t)
        c = c[~c.dim_id.isin(used)]
        if c.empty:
            unmatched.append(t.dim_id); continue
        diff = c[X].values - t[X].values.astype(float)
        dist = np.sqrt(np.einsum("ij,jk,ik->i", diff, VI, diff))
        top = np.argsort(dist)[:K]
        for r, j in enumerate(top, 1):
            cid = c.dim_id.iloc[j]
            used.add(cid)
            rows.append((t.dim_id, cid, r, round(float(dist[j]), 4), t.stratum))
    M = pd.DataFrame(rows, columns=["treated", "control", "rank", "distance", "stratum"])
    return M, unmatched

def smd(a, b):
    s = np.sqrt((a.var() + b.var()) / 2)
    return (a.mean() - b.mean()) / s if s > 0 else 0.0

bal_vars = {"log(1+degree)": "ldeg", "log(1+refs)": "lrefs", "year": "year", "n_authors": "n_authors",
            "n_countries": "n_countries", "funded": "funded", "isolate": None, "FoR 46": None}
N["isolate"] = (N.degree == 0).astype(int)
N["FoR 46"] = (N.for46 == "46").astype(int)
lines, bal = [], []
for tc, name in (("lib_topic", "T1"), ("lib_author", "T2")):
    M, um = match(tc)
    M.to_csv(PROC / f"matches_{name}.csv", index=False)
    nt = int(N[tc].sum())
    per = M.groupby("treated").size()
    T = N[N.dim_id.isin(M.treated)]
    w = M.groupby("control").size()  # each control used once
    Cm = N[N.dim_id.isin(M.control)]
    Cp = N[pool_mask]
    for lab, v in bal_vars.items():
        v = v or lab
        bal.append(dict(treatment=name, variable=lab,
                        mean_treated=N.loc[N[tc] == 1, v].mean(), mean_pool=Cp[v].mean(), mean_matched=Cm[v].mean(),
                        smd_before=smd(N.loc[N[tc] == 1, v], Cp[v]), smd_after=smd(T[v], Cm[v])))
    lines += [f"{name}: treated {nt} | matched {per.size} | unmatched {len(um)} | "
              f"with 5 controls {int((per == K).sum())} | 1-4 controls {int((per < K).sum())} | controls used {len(M)}",
              f"   unmatched by stratum: {N[N.dim_id.isin(um)].stratum.value_counts().to_dict()}"]
B = pd.DataFrame(bal)
B.to_csv(TAB / "s07_balance.csv", index=False)
lines += ["", f"control pool (neither T1 nor T2): {int(pool_mask.sum())}", "",
          "balance (|SMD| < 0.1 good, < 0.25 acceptable):",
          B.round(3).to_string(index=False)]
(LOG / "s07_summary.txt").write_text("\n".join(lines))
print("\n".join(lines))
