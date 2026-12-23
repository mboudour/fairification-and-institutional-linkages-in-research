"""Step 9 - Secondary hypotheses H3 (diffusion), H4 (funding) + POST HOC peripherality.

H3 (memo): share of citers outside FoR 46 and outside the paper's primary division (matched ATT,
    permutation as in Step 8); negative binomial for citation counts with offset log(exposure);
    entropy of corpus-citers' communities (papers with >= 3 corpus citers).
H4 (memo): logit funded; OLS log fractional real USD among funded; NB for number of grants.
POST HOC (labelled): why are T1 papers isolated in G_c?
    logit isolate ~ T1 + T2 + controls, then adding mechanism variables:
    canon_share  = share of references cited by >= 5 corpus papers
    lis_ref_share = share of references in FoR 4610 Library and Information Studies
All regressions on the full corpus with both indicators (T1, T2) and controls:
    year band, Dimensions type, FoR 46, log(1+refs) (log(1+refs) omitted where it is the outcome's driver).

Run from the project root:
    python scripts/s09_secondary.py
Outputs
    data/02_processed/paper_secondary.csv
    outputs/tables/s09_matched.csv, s09_models.csv
    outputs/logs/s09_summary.txt   (UPLOAD THIS)
"""
import json
from collections import Counter
from pathlib import Path
import numpy as np
import pandas as pd
import statsmodels.api as sm
import statsmodels.formula.api as smf

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data/02_processed"
TAB = ROOT / "outputs/tables"
LOG = ROOT / "outputs/logs"
rng = np.random.default_rng(20261030)
R_PERM, R_BOOT = 10_000, 2_000

N = (pd.read_csv(PROC / "nodes_corpus.csv").merge(pd.read_csv(PROC / "communities.csv"), on="dim_id")
       .merge(pd.read_csv(PROC / "measures.csv")[["dim_id", "isolate", "in_gc"]], on="dim_id"))
ids = list(N.dim_id); ix = {p: i for i, p in enumerate(ids)}; n = len(ids)
pool = ((N.lib_topic == 0) & (N.lib_author == 0)).values

def divs(p, four=False):
    cats = p.get("category_for_2020") or p.get("category_for") or []
    out = []
    for c in cats:
        nm = c.get("name", "")
        if four and len(nm) >= 5 and nm[:4].isdigit() and not nm[4].isdigit():
            out.append(nm[:4])
        if not four and len(nm) >= 3 and nm[:2].isdigit() and not nm[2].isdigit():
            out.append(nm[:2])
    return out

# ---------------------------------------------------------------- H3 measures
citer_div = {}
for l in open(PROC / "citing_pubs.jsonl"):
    p = json.loads(l); citer_div[p["id"]] = divs(p)
EC = pd.read_csv(PROC / "edges_pub_cites_corpus.csv")
prim = dict(zip(N.dim_id, N.for_primary.fillna("").str[:2]))
comm = dict(zip(N.dim_id, N.comm_g1))
out46 = np.full(n, np.nan); outown = np.full(n, np.nan); cent = np.full(n, np.nan)
for pid, grp in EC.groupby("cited_id"):
    if pid not in ix:
        continue
    w46 = wown = tot = 0.0
    for c in grp.citing_id:
        d = citer_div.get(c) or []
        if not d:
            continue
        tot += 1
        w46 += sum(x != "46" for x in d) / len(d)
        if prim[pid]:
            wown += sum(x != prim[pid] for x in d) / len(d)
    if tot:
        out46[ix[pid]] = w46 / tot
        outown[ix[pid]] = wown / tot if prim[pid] else np.nan
    cc = [comm[c] for c in grp.citing_id if c in comm and comm[c] not in ("isolate",)]
    if len(cc) >= 3:
        f = np.array(list(Counter(cc).values()), float); f /= f.sum()
        cent[ix[pid]] = float(-(f * np.log(f)).sum())

# ---------------------------------------------------------------- POST HOC mechanism variables
ref_div4 = {}
for l in open(PROC / "refs_meta.jsonl"):
    p = json.loads(l); ref_div4[p["id"]] = divs(p, four=True)
ER = pd.read_csv(PROC / "edges_corpus_cites_ref.csv")
indeg = ER.ref_id.value_counts()
ER["canon"] = (ER.ref_id.map(indeg) >= 5).astype(float)
ER["lis"] = ER.ref_id.map(lambda r: float("4610" in (ref_div4.get(r) or [])) if r in ref_div4 else np.nan)
agg = ER.groupby("corpus_id").agg(canon_share=("canon", "mean"), lis_ref_share=("lis", "mean"))
N = N.merge(agg, left_on="dim_id", right_index=True, how="left")

N["share_cit_out46"] = out46; N["share_cit_outown"] = outown; N["citer_comm_entropy"] = cent
N["exposure"] = np.clip(2026.5 - N.year, 0.5, None)
N["yband"] = pd.cut(N.year, [0, 2018, 2020, 2022, 2024, 2100], labels=["le2018", "y1920", "y2122", "y2324", "y25p"]).astype(str)
N["for46"] = N.for_primary.fillna("").str.startswith("46").astype(int)
N["lrefs"] = np.log1p(N.n_refs)
N["T1"] = N.lib_topic; N["T2"] = N.lib_author
N.to_csv(PROC / "paper_secondary.csv", index=False)

# ---------------------------------------------------------------- matched ATT (as Step 8)
def att(y, M):
    sets = []
    for t, grp in M.groupby("treated"):
        ti = ix[t]
        if np.isnan(y[ti]):
            continue
        cs = [ix[c] for c in grp.control if not np.isnan(y[ix[c]])]
        if cs:
            sets.append(np.array([y[ti]] + [y[c] for c in cs]))
    if len(sets) < 5:
        return dict(n_sets=len(sets))
    obs = np.array([v[0] - v[1:].mean() for v in sets]); tau = obs.mean()
    perm = np.zeros(R_PERM)
    for v in sets:
        m, S = len(v), v.sum()
        perm += (v - (S - v) / (m - 1))[rng.integers(0, m, R_PERM)]
    perm /= len(sets)
    boot = np.array([obs[rng.integers(0, len(obs), len(obs))].mean() for _ in range(R_BOOT)])
    sd = np.nanstd(y[pool & ~np.isnan(y)])
    return dict(n_sets=len(sets), mean_treated=np.mean([v[0] for v in sets]), mean_controls=np.mean([v[1:].mean() for v in sets]),
                tau=tau, ci_lo=np.quantile(boot, .025), ci_hi=np.quantile(boot, .975), std_effect=tau / sd,
                p_perm=(1 + np.sum(np.abs(perm) >= abs(tau) - 1e-15)) / (1 + R_PERM))

rows = []
for tr in ("T1", "T2"):
    M = pd.read_csv(PROC / f"matches_{tr}.csv")
    for col, hyp in (("share_cit_out46", "H3"), ("share_cit_outown", "H3"), ("citer_comm_entropy", "H3"),
                     ("funded", "H4"), ("log_usd_real_frac", "H4"),
                     ("canon_share", "POSTHOC"), ("lis_ref_share", "POSTHOC")):
        rows.append(dict(hypothesis=hyp, treatment=tr, outcome=col, **att(N[col].values.astype(float), M)))
MT = pd.DataFrame(rows)
MT.to_csv(TAB / "s09_matched.csv", index=False)

# ---------------------------------------------------------------- models
ctrl = "C(yband) + C(type) + for46"
models = {
    "H3 NB citations": (smf.negativebinomial, f"n_cit_fetched ~ T1 + T2 + {ctrl} + lrefs", N, dict(offset=np.log(N.exposure))),
    "H4 logit funded": (smf.logit, f"funded ~ T1 + T2 + {ctrl} + lrefs", N, {}),
    "H4 OLS log real USD (funded)": (smf.ols, f"log_usd_real_frac ~ T1 + T2 + {ctrl} + lrefs", N[N.funded == 1], {}),
    "H4 NB n_grants": (smf.negativebinomial, f"n_grants ~ T1 + T2 + {ctrl} + lrefs", N, {}),
    "POSTHOC logit isolate (base)": (smf.logit, f"isolate ~ T1 + T2 + {ctrl}", N, {}),
    "POSTHOC logit isolate (+refs)": (smf.logit, f"isolate ~ T1 + T2 + {ctrl} + lrefs", N, {}),
    "POSTHOC logit isolate (+refs+canon+lis)": (smf.logit, f"isolate ~ T1 + T2 + {ctrl} + lrefs + canon_share + lis_ref_share", N, {}),
}
mrows, txt = [], []
for name, (fn, f, d, kw) in models.items():
    d = d.copy()
    try:
        if "offset" in kw:
            res = fn(f, d, offset=kw["offset"].loc[d.index]).fit(disp=0, maxiter=200)
        else:
            res = fn(f, d).fit(disp=0, maxiter=200) if fn is not smf.ols else fn(f, d).fit(cov_type="HC1")
    except Exception as e:
        txt.append(f"{name}: FAILED {e}"); continue
    for term in [t for t in res.params.index if t in ("T1", "T2", "lrefs", "canon_share", "lis_ref_share")]:
        b, se, p = res.params[term], res.bse[term], res.pvalues[term]
        eff = np.exp(b) if fn is not smf.ols else b
        lo, hi = res.conf_int().loc[term]
        mrows.append(dict(model=name, term=term, coef=b, se=se, p=p,
                          effect=eff, effect_lo=np.exp(lo) if fn is not smf.ols else lo,
                          effect_hi=np.exp(hi) if fn is not smf.ols else hi, n=int(res.nobs)))
MD = pd.DataFrame(mrows)
MD.to_csv(TAB / "s09_models.csv", index=False)

pd.set_option("display.width", 200)
lines = ["MATCHED ATT (permutation within matched sets; H3/H4 secondary, POSTHOC labelled)",
         MT.round(4).to_string(index=False), "",
         "MODELS (effect = odds ratio for logit, rate ratio for NB, coefficient for OLS)",
         MD.round(4).to_string(index=False)] + txt + ["",
         "DESCRIPTIVE MEANS (T1 / T2 / pool):"]
for col in ("share_cit_out46", "share_cit_outown", "canon_share", "lis_ref_share", "isolate", "funded"):
    lines.append(f"  {col:20} {N.loc[N.T1 == 1, col].mean():.3f} / {N.loc[N.T2 == 1, col].mean():.3f} / {N.loc[pool, col].mean():.3f}")
(LOG / "s09_summary.txt").write_text("\n".join(lines))
print("\n".join(lines))
