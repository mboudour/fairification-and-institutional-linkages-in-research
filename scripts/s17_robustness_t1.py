"""Step 17 - Two robustness checks for library-related papers (T1).
  A. Isolation in the bibliographic coupling graph at thresholds of 1, 2 and 3 shared references:
     isolation shares and the logit of s14 (T1i, T1o, T2 + controls + log refs) for each threshold.
  B. The s14 models (citations, funded, grants, isolated) with T1 defined by the rule-based
     classification of s05c instead of the reading-based one.
Run from the project root, after s05c and s14:
    PYTHONHASHSEED=0 python scripts/s17_robustness_t1.py
Output: outputs/tables/s17_robustness_t1.csv, outputs/logs/s17_summary.txt   (UPLOAD THIS)
"""
from pathlib import Path
import numpy as np
import pandas as pd
import scipy.sparse as sp
import statsmodels.formula.api as smf

ROOT = Path(__file__).resolve().parents[1]
PROC, TAB, LOG = ROOT / "data/02_processed", ROOT / "outputs/tables", ROOT / "outputs/logs"

N = pd.read_csv(PROC / "paper_secondary.csv")
S = pd.read_csv(ROOT / "data/00_input/t1_library_sense.csv")
R = pd.read_csv(TAB / "s05c_library_sense_check.csv")
N["T1i"] = N.dim_id.isin(S.dim_id[S.sense == "institutional"]).astype(int)
N["T1o"] = N.dim_id.isin(S.dim_id[S.sense != "institutional"]).astype(int)
N["T1r"] = N.dim_id.isin(R.dim_id[R.rule_sense == "institutional"]).astype(int)
N["T1ro"] = N.dim_id.isin(R.dim_id[R.rule_sense != "institutional"]).astype(int)
N["T2"] = N.lib_author
pool = (N.lib_topic == 0) & (N.lib_author == 0)

# A. shared-reference counts between corpus papers
ER = pd.read_csv(PROC / "edges_corpus_cites_ref.csv")[["corpus_id", "ref_id"]].drop_duplicates()
ER = ER[ER.corpus_id.isin(N.dim_id)]
pi = {p: i for i, p in enumerate(N.dim_id)}
ri = {r: i for i, r in enumerate(ER.ref_id.unique())}
A = sp.csr_matrix((np.ones(len(ER)), (ER.corpus_id.map(pi), ER.ref_id.map(ri))), shape=(len(N), len(ri)))
U = sp.triu(A @ A.T, k=1).tocoo()          # shared references, each pair once, no self-pairs
maxshare = np.zeros(len(N))
np.maximum.at(maxshare, U.row, U.data)
np.maximum.at(maxshare, U.col, U.data)
ctrl = "C(yband) + C(type) + for46 + lrefs"
rows, lines = [], []
for th in (1, 2, 3):
    col = f"iso{th}"; N[col] = (maxshare < th).astype(int)
    sh = {g: N.loc[m, col].mean() for g, m in (("T1i", N.T1i == 1), ("T1o", N.T1o == 1), ("T2", N.lib_author == 1), ("non-library", pool))}
    res = smf.logit(f"{col} ~ T1i + T1o + T2 + {ctrl}", N).fit(disp=0, maxiter=200)
    lines.append(f"threshold {th}: isolated share " + " | ".join(f"{g} {v:.3f}" for g, v in sh.items()))
    for t in ("T1i", "T1o", "T2"):
        lo, hi = res.conf_int().loc[t]
        rows.append(dict(check=f"isolated, threshold {th} (logit, odds ratio)", term=t, ratio=np.exp(res.params[t]),
                         lo=np.exp(lo), hi=np.exp(hi), p=res.pvalues[t]))

# B. models with the rule-based T1
models = {
    "citations (NB, rate ratio)": (smf.negativebinomial, "n_cit_fetched", dict(offset=np.log(N.exposure))),
    "funded (logit, odds ratio)": (smf.logit, "funded", {}),
    "grants (NB, rate ratio)": (smf.negativebinomial, "n_grants", {}),
    "isolated (logit, odds ratio)": (smf.logit, "iso2", {}),
}
for name, (fn, y, kw) in models.items():
    f = f"{y} ~ T1r + T1ro + T2 + {ctrl}"
    res = (fn(f, N, offset=kw["offset"]) if kw else fn(f, N)).fit(disp=0, maxiter=200)
    for t in ("T1r", "T1ro", "T2"):
        lo, hi = res.conf_int().loc[t]
        rows.append(dict(check=f"rule-based T1: {name}", term=t, ratio=np.exp(res.params[t]),
                         lo=np.exp(lo), hi=np.exp(hi), p=res.pvalues[t]))
T = pd.DataFrame(rows)
T.to_csv(TAB / "s17_robustness_t1.csv", index=False)
pd.set_option("display.width", 200)
out = [f"rule-based T1: {N.T1r.sum()} papers ({(N.T1r & N.T1i).sum()} also reading-based T1)",
       f"threshold 2 reproduces measures.csv isolates: {int((N.iso2 == N.isolate).all())} (isolates {N.iso2.sum()} vs {N.isolate.sum()})",
       ""] + lines + ["", T.round(4).to_string(index=False)]
(LOG / "s17_summary.txt").write_text("\n".join(out) + "\n")
print("\n".join(out))
