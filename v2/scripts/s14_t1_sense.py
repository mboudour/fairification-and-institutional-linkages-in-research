"""Step 14 - Re-run the T1 analyses by sense of 'library' (institutional vs. other).

T1 (the 'library-related' subset of Papachristopoulos et al.) is keyword-defined: 'library'
or 'libraries' in title, abstract or keywords. data/00_input/t1_library_sense.csv classifies
the 149 T1 papers:  institutional (74) | non-institutional (64: software, spectral, gene,
data libraries ...) | no substantive library mention (11: Scopus index keyword only).
T1i = institutional; T1o = the other 75.

Re-run on existing outputs (no new matching; the T1 matched sets are restricted to T1i / T1o):
  1. confirmatory measures (P, c, b, Dref, Dcit): mean difference, permutation p, 90% CI, equivalence
  2. isolation share
  3. models of s09 with indicators T1i, T1o, T2: citations (NB), funded (logit), grants (NB), isolate (logit)

Run from the project root:
    PYTHONHASHSEED=0 python scripts/s14_t1_sense.py
Output: outputs/tables/s14_t1_sense_tests.csv, s14_t1_sense_models.csv
        outputs/logs/s14_summary.txt   (UPLOAD THIS)
"""
from pathlib import Path
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

ROOT = Path(__file__).resolve().parents[1]
PROC, TAB, LOG = ROOT / "data/02_processed", ROOT / "outputs/tables", ROOT / "outputs/logs"
rng = np.random.default_rng(20261030)
R_PERM, R_BOOT, EQ = 10_000, 2_000, 0.2

S = pd.read_csv(ROOT / "data/00_input/t1_library_sense.csv")
inst = set(S.dim_id[S.sense == "institutional"])
other = set(S.dim_id[S.sense != "institutional"])

N = pd.read_csv(PROC / "paper_secondary.csv")
M = pd.read_csv(PROC / "measures.csv")
N = N.merge(M[["dim_id", "P", "c", "b", "Dref", "Dcit"]], on="dim_id", how="left", suffixes=("", "_m"))
for col in ("P", "c", "b", "Dref", "Dcit"):
    if col + "_m" in N:
        N[col] = N[col + "_m"]
N["T1i"] = N.dim_id.isin(inst).astype(int)
N["T1o"] = N.dim_id.isin(other).astype(int)
ids = list(N.dim_id); ix = {p: i for i, p in enumerate(ids)}
pool = ((N.lib_topic == 0) & (N.lib_author == 0)).values
MT = pd.read_csv(PROC / "matches_T1.csv")

def att(y, M_):
    sets = []
    for t, grp in M_.groupby("treated"):
        if np.isnan(y[ix[t]]):
            continue
        cs = [ix[c] for c in grp.control if not np.isnan(y[ix[c]])]
        if cs:
            sets.append(np.array([y[ix[t]]] + [y[c] for c in cs]))
    if len(sets) < 5:
        return dict(n_sets=len(sets))
    obs = np.array([v[0] - v[1:].mean() for v in sets]); tau = obs.mean()
    perm = np.zeros(R_PERM)
    for v in sets:
        m, s_ = len(v), v.sum()
        perm += (v - (s_ - v) / (m - 1))[rng.integers(0, m, R_PERM)]
    perm /= len(sets)
    sd = np.nanstd(y[pool & ~np.isnan(y)])
    boot = np.array([obs[rng.integers(0, len(obs), len(obs))].mean() for _ in range(R_BOOT)]) / sd
    lo, hi = np.quantile(boot, [.05, .95])
    return dict(n_sets=len(sets), std_effect=tau / sd, p_perm=(1 + np.sum(np.abs(perm) >= abs(tau) - 1e-15)) / (1 + R_PERM),
                ci90_lo=lo, ci90_hi=hi, equivalent=bool(lo > -EQ and hi < EQ))

rows = []
for name, sub in (("T1 all", inst | other), ("T1i institutional", inst), ("T1o other", other)):
    Ms = MT[MT.treated.isin(sub)]
    for meas in ("P", "c", "b", "Dref", "Dcit"):
        rows.append(dict(group=name, measure=meas, **att(N[meas].values.astype(float), Ms)))
T = pd.DataFrame(rows)
T.to_csv(TAB / "s14_t1_sense_tests.csv", index=False)

ctrl = "C(yband) + C(type) + for46"
models = {
    "citations (NB, rate ratio)": (smf.negativebinomial, f"n_cit_fetched ~ T1i + T1o + T2 + {ctrl} + lrefs", dict(offset=np.log(N.exposure))),
    "funded (logit, odds ratio)": (smf.logit, f"funded ~ T1i + T1o + T2 + {ctrl} + lrefs", {}),
    "grants (NB, rate ratio)": (smf.negativebinomial, f"n_grants ~ T1i + T1o + T2 + {ctrl} + lrefs", {}),
    "isolated (logit, odds ratio)": (smf.logit, f"isolate ~ T1i + T1o + T2 + {ctrl} + lrefs", {}),
    "isolated + shares (logit, odds ratio)": (smf.logit, f"isolate ~ T1i + T1o + T2 + {ctrl} + lrefs + canon_share + lis_ref_share", {}),
}
mrows, err = [], []
for name, (fn, f, kw) in models.items():
    try:
        res = (fn(f, N, offset=kw["offset"]) if kw else fn(f, N)).fit(disp=0, maxiter=200)
    except Exception as e:
        err.append(f"{name}: {e}"); continue
    for term in ("T1i", "T1o", "T2"):
        lo, hi = res.conf_int().loc[term]
        mrows.append(dict(model=name, term=term, ratio=np.exp(res.params[term]), lo=np.exp(lo), hi=np.exp(hi), p=res.pvalues[term]))
MD = pd.DataFrame(mrows)
MD.to_csv(TAB / "s14_t1_sense_models.csv", index=False)

iso = lambda m: f"{N.loc[m, 'isolate'].mean():.3f}"
pd.set_option("display.width", 200)
lines = [f"T1 classification: institutional {len(inst)} | other {len(other)}",
         f"isolate share: T1i {iso(N.T1i == 1)} | T1o {iso(N.T1o == 1)} | T2 {iso(N.lib_author == 1)} | non-library {iso(pool)}",
         "", "CONFIRMATORY MEASURES (T1 matched sets restricted to each subgroup)",
         T.round(4).to_string(index=False), "", "MODELS (ratios, 95% CI)", MD.round(4).to_string(index=False)] + err
(LOG / "s14_summary.txt").write_text("\n".join(lines))
print("\n".join(lines))
