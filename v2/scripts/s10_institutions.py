"""Step 10 - H7 (secondary): institutions = Dimensions research organisations of the authors.

Memo s3 (H7): institutions with >= 3 corpus papers.
 (a) fractional (1/|O_i|) averages of paper-level P, c, Dref, Dcit; community profile pi_os and its entropy
 (b) institution coupling graph: w_oo' = sum_{i in o, j in o'} w_ij / (|O_i||O_j|), over G_c edges;
     P (strength-based, institution community = dominant community of its papers), Burt constraint,
     betweenness (distance = 1/weight)
 treatment: library intensity = share of an institution's papers in L1 (int_T1) or in L2 (int_T2)
 tests: Spearman rho, and WLS (weights = fractional paper count, HC1 SE):
        Y ~ intensity + log(n_papers) + country (top 10 countries, rest pooled)

Run from the project root:
    python scripts/s10_institutions.py
Outputs
    data/02_processed/institutions.csv, edges_institutions.csv
    outputs/tables/s10_tests.csv
    outputs/logs/s10_summary.txt   (UPLOAD THIS)
"""
import json
from collections import defaultdict, Counter
from pathlib import Path
import numpy as np
import pandas as pd
import igraph as ig
import statsmodels.formula.api as smf
from scipy.stats import spearmanr

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data/02_processed"
TAB = ROOT / "outputs/tables"
LOG = ROOT / "outputs/logs"
MIN_PAPERS = 3

N = (pd.read_csv(PROC / "nodes_corpus.csv").merge(pd.read_csv(PROC / "communities.csv")[["dim_id", "comm_g1"]], on="dim_id")
       .merge(pd.read_csv(PROC / "measures.csv"), on="dim_id"))
ids = set(N.dim_id)
row = N.set_index("dim_id")

# ---------------------------------------------------------------- paper -> orgs, org metadata
O, meta = {}, {}
for l in open(PROC / "pubs_dimensions.jsonl"):
    p = json.loads(l)
    if p["id"] not in ids or p["id"] in O:
        continue
    orgs = [o for o in (p.get("research_orgs") or []) if isinstance(o, dict) and o.get("id")]
    O[p["id"]] = sorted({o["id"] for o in orgs})
    for o in orgs:
        meta.setdefault(o["id"], dict(name=o.get("name"), country=o.get("country_name"),
                                      types="|".join(o.get("types") or [])))
papers_of = defaultdict(list)
for pid, os_ in O.items():
    for o in os_:
        papers_of[o].append(pid)
keep = sorted(o for o, ps in papers_of.items() if len(ps) >= MIN_PAPERS)
kset = set(keep)
print(f"orgs total {len(papers_of)} | with >= {MIN_PAPERS} papers {len(keep)}")

# ---------------------------------------------------------------- (a) aggregated scores
rows = []
for o in keep:
    ps = papers_of[o]
    w = np.array([1 / len(O[p]) for p in ps])
    def wmean(col):
        v = row.loc[ps, col].values.astype(float); m = ~np.isnan(v)
        return float(np.average(v[m], weights=w[m])) if m.any() else np.nan
    cm = Counter()
    for p, wi in zip(ps, w):
        c = row.at[p, "comm_g1"]
        if c != "isolate":
            cm[c] += wi
    tot = sum(cm.values())
    ent = float(-sum((v / tot) * np.log(v / tot) for v in cm.values())) if tot else np.nan
    rows.append(dict(org_id=o, **meta[o], n_papers=len(ps), n_frac=float(w.sum()),
                     int_T1=float(row.loc[ps, "lib_topic"].mean()), int_T2=float(row.loc[ps, "lib_author"].mean()),
                     share_isolate=float(row.loc[ps, "isolate"].mean()),
                     agg_P=wmean("P"), agg_c=wmean("c"), agg_Dref=wmean("Dref"), agg_Dcit=wmean("Dcit"),
                     comm_entropy=ent, dom_comm=(cm.most_common(1)[0][0] if cm else "isolate")))
I = pd.DataFrame(rows)

# ---------------------------------------------------------------- (b) institution coupling graph
E = pd.read_csv(PROC / "edges_coupling.csv")
E = E[E.shared >= 2]
W = defaultdict(float)
for u, v, w in zip(E.u, E.v, E.salton):
    ou = [o for o in O.get(u, []) if o in kset]; ov = [o for o in O.get(v, []) if o in kset]
    if not ou or not ov:
        continue
    f = w / (len(O[u]) * len(O[v]))
    for a in ou:
        for b in ov:
            if a != b:
                W[(a, b) if a < b else (b, a)] += f
EI = pd.DataFrame([(a, b, w) for (a, b), w in W.items()], columns=["u", "v", "weight"])
EI.to_csv(PROC / "edges_institutions.csv", index=False)
k = {o: i for i, o in enumerate(keep)}
g = ig.Graph(n=len(keep), edges=list(zip(EI.u.map(k), EI.v.map(k))), directed=False)
g.es["weight"] = EI.weight.tolist()
g.es["dist"] = (1 / EI.weight).tolist()
strength = np.array(g.strength(weights="weight"))
dom = I.set_index("org_id").loc[keep, "dom_comm"].values
Pn = np.zeros(len(keep))
for vtx in range(len(keep)):
    if strength[vtx] == 0:
        continue
    s = defaultdict(float)
    for e in g.incident(vtx):
        ed = g.es[e]
        other = ed.target if ed.source == vtx else ed.source
        s[dom[other]] += ed["weight"]
    Pn[vtx] = 1 - sum((x / strength[vtx]) ** 2 for x in s.values())
Cn = np.array(g.constraint(weights="weight"), float); Cn[strength == 0] = 1.0
Bn = np.array(g.betweenness(directed=False, weights="dist"), float)
nn = len(keep); Bn /= ((nn - 1) * (nn - 2) / 2)
I["net_P"], I["net_c"], I["net_b"], I["net_degree"] = Pn, Cn, Bn, g.degree()
top_c = I.country.value_counts().index[:10]
I["country_g"] = np.where(I.country.isin(top_c), I.country, "other")
I["log_n"] = np.log(I.n_papers)
I.to_csv(PROC / "institutions.csv", index=False)

# ---------------------------------------------------------------- tests
outs = ["agg_P", "agg_c", "agg_Dref", "agg_Dcit", "comm_entropy", "share_isolate", "net_P", "net_c", "net_b"]
res = []
for t in ("int_T1", "int_T2"):
    for y in outs:
        d = I[[y, t, "log_n", "country_g", "n_frac"]].dropna()
        rho, prho = spearmanr(d[t], d[y])
        m = smf.wls(f"{y} ~ {t} + log_n + C(country_g)", d, weights=d.n_frac).fit(cov_type="HC1")
        sd_y, sd_t = d[y].std(), d[t].std()
        res.append(dict(intensity=t, outcome=y, n_orgs=len(d), orgs_with_any=int((d[t] > 0).sum()),
                        spearman=rho, p_spearman=prho, beta=m.params[t], se=m.bse[t], p_wls=m.pvalues[t],
                        std_beta=m.params[t] * sd_t / sd_y if sd_y > 0 else np.nan))
T = pd.DataFrame(res)
order = T.p_wls.sort_values().index; mtests = len(order); run = 0; adj = {}
for j, i in enumerate(order):
    run = max(run, min(1, (mtests - j) * T.loc[i, "p_wls"])); adj[i] = run
T["p_wls_holm_info"] = T.index.map(adj)
T.to_csv(TAB / "s10_tests.csv", index=False)

pd.set_option("display.width", 220)
libby = I.sort_values("int_T2", ascending=False)
lines = [f"institutions with >= {MIN_PAPERS} papers: {len(I)} | institution graph edges {len(EI)} | "
         f"isolated institutions {int((strength == 0).sum())}",
         f"institutions with any T1 paper {int((I.int_T1 > 0).sum())} | any T2 paper {int((I.int_T2 > 0).sum())}",
         "", "H7 TESTS (secondary; Holm shown for information only)",
         T.round(4).to_string(index=False), "",
         "top institutions by T2 intensity (>= 3 papers):",
         libby[["name", "country", "n_papers", "int_T1", "int_T2", "net_P", "net_b", "dom_comm"]].head(20).round(3).to_string(index=False),
         "", "top institutions by betweenness:",
         I.sort_values("net_b", ascending=False)[["name", "country", "n_papers", "int_T1", "int_T2", "net_P", "net_b"]].head(15).round(3).to_string(index=False)]
(LOG / "s10_summary.txt").write_text("\n".join(lines))
print("\n".join(lines[:6]))
print("\nwritten: outputs/logs/s10_summary.txt")
