"""Step 8b - Pre-registered sensitivity analyses (memo s4) + post-hoc equivalence tests.

Variants (matched sets from Step 7 kept fixed):
  V1 coupling threshold >= 3
  V2 coupling >= 2 after removing Wilkinson (2016) and the 10 most-cited references
  V3 disparity-filter backbone (alpha = 0.05) of the threshold-1 coupling graph
  V4 co-citation graph (>= 1)
  V5a / V5b Leiden resolution 0.5 / 2 on the main G_c (affects P only)
  V6 articles only
  V7 T2 only: excluding papers whose only library affiliation is NLM
  V8 POST HOC: excluding off-topic communities C8 (fair exchange) and C9 (algorithmic fairness)
Robust (memo): same sign as main and p < .05 (uncorrected) in >= 4/6 (T1) or >= 5/7 (T2) analyses
(V5a and V5b together count as one analysis; it holds only if both hold).
Equivalence (POST HOC): 90% bootstrap CI of the standardised effect inside [-0.2, 0.2].

Run from the project root:
    python scripts/s08b_sensitivity.py
Outputs
    outputs/tables/s08b_sensitivity.csv, outputs/tables/s08b_equivalence.csv
    outputs/logs/s08b_summary.txt   (UPLOAD THIS)
"""
from collections import defaultdict, Counter
from pathlib import Path
import numpy as np
import pandas as pd
import scipy.sparse as sp
import igraph as ig
import leidenalg

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data/02_processed"
TAB = ROOT / "outputs/tables"
LOG = ROOT / "outputs/logs"
R_PERM, R_BOOT, SEEDS, MIN_SIZE, EQ = 10_000, 2_000, 20, 20, 0.2
rng = np.random.default_rng(20261030)

N = pd.read_csv(PROC / "nodes_corpus.csv").merge(pd.read_csv(PROC / "communities.csv"), on="dim_id")
MEAS = pd.read_csv(PROC / "measures.csv").set_index("dim_id").loc[N.dim_id]
ids = list(N.dim_id); ix = {p: i for i, p in enumerate(ids)}; n = len(ids)
pool = ((N.lib_topic == 0) & (N.lib_author == 0)).values
MATCH = {t: pd.read_csv(PROC / f"matches_{t}.csv") for t in ("T1", "T2")}

# ---------------------------------------------------------------- helpers
def graph(u, v, w):
    g = ig.Graph(n=n, edges=list(zip(u, v)), directed=False)
    g.es["weight"] = list(w)
    return g

def leiden(g, gamma=1.0):
    best = max((leidenalg.find_partition(g, leidenalg.RBConfigurationVertexPartition, weights="weight",
                                         resolution_parameter=gamma, seed=s, n_iterations=-1) for s in range(SEEDS)),
               key=lambda p: g.modularity(p.membership, weights="weight"))
    memb = np.array(best.membership); deg = np.array(g.degree())
    sizes = Counter(memb[deg > 0])
    return np.array(["isolate" if d == 0 else (str(m) if sizes[m] >= MIN_SIZE else "residual")
                     for m, d in zip(memb, deg)])

def struct_measures(g, comm):
    deg = np.array(g.degree()); iso = deg == 0
    P = np.zeros(n)
    for v in np.where(~iso)[0]:
        cnt = defaultdict(int)
        for u in g.neighbors(v):
            cnt[comm[u]] += 1
        P[v] = 1 - sum((k / deg[v]) ** 2 for k in cnt.values())
    C = np.array(g.constraint(weights="weight"), dtype=float); C[iso] = 1.0
    B = np.array(g.betweenness(directed=False), dtype=float) / ((n - 1) * (n - 2) / 2)
    return {"P": P, "c": C, "b": B}

def att(y, M, keep=None):
    sets = []
    for t, grp in M.groupby("treated"):
        ti = ix[t]
        if np.isnan(y[ti]) or (keep is not None and not keep[ti]):
            continue
        cs = [ix[c] for c in grp.control if not np.isnan(y[ix[c]]) and (keep is None or keep[ix[c]])]
        if cs:
            sets.append(np.array([y[ti]] + [y[c] for c in cs]))
    if len(sets) < 5:
        return dict(n_sets=len(sets), tau=np.nan, std_effect=np.nan, p=np.nan)
    obs = np.array([v[0] - v[1:].mean() for v in sets]); tau = obs.mean()
    perm = np.zeros(R_PERM)
    for v in sets:
        m, S = len(v), v.sum()
        perm += (v - (S - v) / (m - 1))[rng.integers(0, m, R_PERM)]
    perm /= len(sets)
    p = (1 + np.sum(np.abs(perm) >= abs(tau) - 1e-15)) / (1 + R_PERM)
    sd = np.nanstd(y[pool & ~np.isnan(y)])
    boot = np.array([obs[rng.integers(0, len(obs), len(obs))].mean() for _ in range(R_BOOT)]) / sd
    return dict(n_sets=len(sets), tau=tau, std_effect=tau / sd, p=p,
                ci90_lo=np.quantile(boot, .05), ci90_hi=np.quantile(boot, .95))

base = {k: MEAS[k].values.astype(float) for k in ("P", "c", "b", "Dref", "Dcit")}

# ---------------------------------------------------------------- build variant graphs
EC1 = pd.read_csv(PROC / "edges_coupling.csv")
variants = {}

e = EC1[EC1.shared >= 3]
g = graph(e.u.map(ix), e.v.map(ix), e.salton); variants["V1_threshold3"] = struct_measures(g, leiden(g))
print("V1 done")

ER = pd.read_csv(PROC / "edges_corpus_cites_ref.csv")
top = ER.ref_id.value_counts().index[:11].tolist()
if "pub.1005603549" not in top:
    top = ["pub.1005603549"] + top[:10]
ER2 = ER[~ER.ref_id.isin(top)]
refs = sorted(set(ER2.ref_id)); rx = {r: i for i, r in enumerate(refs)}
A = sp.csr_matrix((np.ones(len(ER2)), ([ix[c] for c in ER2.corpus_id], [rx[r] for r in ER2.ref_id])), shape=(n, len(refs)))
A.data[:] = 1
S = (A @ A.T).tocoo(); dg = np.asarray(A.sum(axis=1)).ravel()
k = (S.row < S.col) & (S.data >= 2)
g = graph(S.row[k], S.col[k], S.data[k] / np.sqrt(dg[S.row[k]] * dg[S.col[k]]))
variants["V2_no_hubs"] = struct_measures(g, leiden(g))
print("V2 done")

u, v, w = EC1.u.map(ix).values, EC1.v.map(ix).values, EC1.salton.values
s = np.bincount(u, w, n) + np.bincount(v, w, n); kd = np.bincount(u, None, n) + np.bincount(v, None, n)
pu = (1 - w / s[u]) ** (kd[u] - 1); pv = (1 - w / s[v]) ** (kd[v] - 1)
keepe = (pu < 0.05) | (pv < 0.05)
g = graph(u[keepe], v[keepe], w[keepe]); variants["V3_backbone"] = struct_measures(g, leiden(g))
print(f"V3 done (backbone edges {int(keepe.sum())})")

ECC = pd.read_csv(PROC / "edges_cocitation.csv")
g = graph(ECC.u.map(ix), ECC.v.map(ix), ECC.salton); variants["V4_cocitation"] = struct_measures(g, leiden(g))
print("V4 done")

Em = EC1[EC1.shared >= 2]
gm = graph(Em.u.map(ix), Em.v.map(ix), Em.salton)
for tag, col in (("V5a_gamma0.5", "comm_g05"), ("V5b_gamma2", "comm_g2")):
    variants[tag] = {"P": struct_measures(gm, N[col].values)["P"]}
print("V5 done")

# ---------------------------------------------------------------- run tests
rows = []
art = (N.type == "article").values
nonnlm = (N.lib_author_nonnlm == 1).values | (N.lib_author == 0).values
offtopic = N.comm_g1.isin(["C8", "C9"]).values
for tr in ("T1", "T2"):
    M = MATCH[tr]
    for meas in base:
        rows.append(dict(treatment=tr, measure=meas, variant="main", **att(base[meas], M)))
        for vn, vm in variants.items():
            y = vm.get(meas, base[meas]) if meas in ("P", "c", "b") else base[meas]
            if (vn.startswith("V5") and meas != "P") or meas in ("Dref", "Dcit"):
                continue   # graph variants do not change the diversity measures
            rows.append(dict(treatment=tr, measure=meas, variant=vn, **att(y, M)))
        rows.append(dict(treatment=tr, measure=meas, variant="V6_articles", **att(base[meas], M, art)))
        if tr == "T2":
            rows.append(dict(treatment=tr, measure=meas, variant="V7_T2_nonNLM", **att(base[meas], M, nonnlm)))
        rows.append(dict(treatment=tr, measure=meas, variant="V8_posthoc_no_C8C9", **att(base[meas], M, ~offtopic)))
R = pd.DataFrame(rows)
R.to_csv(TAB / "s08b_sensitivity.csv", index=False)

# ---------------------------------------------------------------- robustness & equivalence
summ = []
for (tr, meas), grp in R.groupby(["treatment", "measure"], sort=False):
    main = grp[grp.variant == "main"].iloc[0]
    sgn = np.sign(main.tau)
    def holds(vn):
        r = grp[grp.variant == vn]
        return bool(len(r) and np.sign(r.tau.iloc[0]) == sgn and r.p.iloc[0] < 0.05)
    an = (["V1_threshold3", "V2_no_hubs", "V3_backbone", "V4_cocitation", "V5"] if meas in ("P", "c", "b") else []) \
         + ["V6_articles"] + (["V7_T2_nonNLM"] if tr == "T2" else [])
    res = {a: (holds("V5a_gamma0.5") and holds("V5b_gamma2")) if a == "V5" and meas == "P"
           else (holds(a) if a != "V5" else None) for a in an}
    applicable = [a for a in an if res[a] is not None]
    ok = sum(res[a] for a in applicable)
    need = int(np.ceil(2 * len(applicable) / 3))
    equiv = bool(main.ci90_lo > -EQ and main.ci90_hi < EQ)
    summ.append(dict(treatment=tr, measure=meas, main_std=round(main.std_effect, 3), main_p=round(main.p, 4),
                     variants_holding=f"{ok}/{len(applicable)}", robust=ok >= need,
                     ci90_std=f"[{main.ci90_lo:.3f}, {main.ci90_hi:.3f}]", equivalent_within_0_2SD=equiv))
S2 = pd.DataFrame(summ)
S2.to_csv(TAB / "s08b_equivalence.csv", index=False)

pd.set_option("display.width", 220)
wide = R.pivot_table(index=["treatment", "measure"], columns="variant", values="std_effect", sort=False).round(3)
wp = R.pivot_table(index=["treatment", "measure"], columns="variant", values="p", sort=False).round(3)
lines = ["ROBUSTNESS (memo s4) + EQUIVALENCE (post hoc, +/-0.2 SD, 90% CI)", S2.to_string(index=False), "",
         "standardised effects by variant:", wide.to_string(), "", "p-values by variant:", wp.to_string()]
(LOG / "s08b_summary.txt").write_text("\n".join(lines))
print("\n".join(lines[:14]))
print("\nwritten: outputs/logs/s08b_summary.txt")
