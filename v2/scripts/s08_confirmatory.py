"""Step 8 - Confirmatory tests (H1 brokerage, H2 interdisciplinarity) x (T1, T2).

Pre-registered (memo s2-s3):
  measures on G_c (coupling, >= 2 shared refs, Salton weights), communities = comm_g1:
    P  participation coefficient (unweighted degrees)     isolates: P = 0
    c  Burt constraint (Salton weights)                    isolates: c = 1
    b  betweenness (unweighted, normalised)                isolates: b = 0
  Rao-Stirling diversity over 2-digit FoR divisions, d_ab = 1 - cos(x_a, x_b) from the citation graph D:
    Dref  from references of i;  Dcit  from citers of i (only if >= 3 citers with FoR)
  estimand: ATT over matched sets, tau = mean_i [Y_i - mean(Y_controls(i))]
  primary test: permutation of the treated label within matched sets, 10,000 reps, two-sided
  Holm over the 10 primary tests (all V). Giant-component version reported alongside.

Run from the project root:
    python scripts/s08_confirmatory.py

Outputs
    data/02_processed/measures.csv           paper-level P, c, b, Dref, Dcit, in_gc
    data/02_processed/for_distance.csv       d_ab matrix
    outputs/tables/s08_tests.csv             all tests
    outputs/logs/s08_summary.txt             (UPLOAD THIS)
"""
import json
from collections import defaultdict
from pathlib import Path
import numpy as np
import pandas as pd
import igraph as ig

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data/02_processed"
TAB = ROOT / "outputs/tables"
LOG = ROOT / "outputs/logs"
R_PERM, R_BOOT, SEED = 10_000, 5_000, 20261030
rng = np.random.default_rng(SEED)

N = pd.read_csv(PROC / "nodes_corpus.csv").merge(pd.read_csv(PROC / "communities.csv"), on="dim_id")
ids = list(N.dim_id)
ix = {p: i for i, p in enumerate(ids)}
n = len(ids)

# ================================================================ G_c measures
E = pd.read_csv(PROC / "edges_coupling.csv")
E = E[E.shared >= 2]
g = ig.Graph(n=n, edges=list(zip(E.u.map(ix), E.v.map(ix))), directed=False)
g.es["weight"] = E.salton.tolist()
deg = np.array(g.degree())
iso = deg == 0
comm = N.comm_g1.values

P = np.zeros(n)
for v in range(n):
    if deg[v] == 0:
        continue
    cnt = defaultdict(int)
    for u in g.neighbors(v):
        cnt[comm[u]] += 1
    P[v] = 1 - sum((k / deg[v]) ** 2 for k in cnt.values())
C = np.array(g.constraint(weights="weight"), dtype=float)
C[iso] = 1.0
B = np.array(g.betweenness(directed=False), dtype=float) / ((n - 1) * (n - 2) / 2)
cc = g.connected_components() if hasattr(g, "connected_components") else g.components()
gc = np.array(cc.membership)
giant = np.bincount(gc).argmax()
in_gc = (gc == giant) & ~iso

# ================================================================ Rao-Stirling
def divs_of(p):
    cats = p.get("category_for_2020") or p.get("category_for") or []
    out = []
    for c in cats:
        nm = c.get("name", "")
        if len(nm) >= 3 and nm[:2].isdigit() and not nm[2].isdigit():
            out.append(nm[:2])
    return out

DIV = {}
for pid, s in zip(N.dim_id, N.for_divs.fillna("")):
    DIV[pid] = [x[:2] for x in s.split("|") if x]
for line in open(PROC / "refs_meta.jsonl"):
    p = json.loads(line); DIV.setdefault(p["id"], divs_of(p))
for line in open(PROC / "citing_pubs.jsonl"):
    p = json.loads(line); DIV.setdefault(p["id"], divs_of(p))

ER = pd.read_csv(PROC / "edges_corpus_cites_ref.csv")     # corpus -> ref
EC = pd.read_csv(PROC / "edges_pub_cites_corpus.csv")     # citer -> corpus
arcs = pd.concat([ER[["corpus_id", "ref_id"]].set_axis(["src", "dst"], axis=1),
                  EC[["citing_id", "cited_id"]].set_axis(["src", "dst"], axis=1)]).drop_duplicates()
codes = sorted({d for v in DIV.values() for d in v})
cx = {c: i for i, c in enumerate(codes)}
M = np.zeros((len(codes), len(codes)))
for s, t in zip(arcs.src, arcs.dst):
    S, T = DIV.get(s) or [], DIV.get(t) or []
    if S and T:
        w = 1.0 / (len(S) * len(T))
        for a in S:
            for b in T:
                M[cx[a], cx[b]] += w
nrm = np.linalg.norm(M, axis=1, keepdims=True)
nrm[nrm == 0] = 1
cos = (M / nrm) @ (M / nrm).T
Dmat = np.clip(1 - cos, 0, 1)
np.fill_diagonal(Dmat, 0)
pd.DataFrame(Dmat, index=codes, columns=codes).round(4).to_csv(PROC / "for_distance.csv")

def rao(neigh):
    p = np.zeros(len(codes)); k = 0
    for x in neigh:
        d = DIV.get(x) or []
        if d:
            k += 1
            for a in d:
                p[cx[a]] += 1 / len(d)
    if k == 0:
        return np.nan, 0
    p /= p.sum()
    return float(p @ Dmat @ p), k

refs_of = ER.groupby("corpus_id").ref_id.apply(list).to_dict()
cit_of = EC.groupby("cited_id").citing_id.apply(list).to_dict()
Dref = np.full(n, np.nan); Dcit = np.full(n, np.nan)
for pid in ids:
    Dref[ix[pid]] = rao(refs_of.get(pid, []))[0]
    v, k = rao(cit_of.get(pid, []))
    Dcit[ix[pid]] = v if k >= 3 else np.nan

MEAS = pd.DataFrame({"dim_id": ids, "P": P, "c": C, "b": B, "Dref": Dref, "Dcit": Dcit,
                     "degree": deg, "isolate": iso.astype(int), "in_gc": in_gc.astype(int)})
MEAS.to_csv(PROC / "measures.csv", index=False)

# ================================================================ tests
pool = ((N.lib_topic == 0) & (N.lib_author == 0)).values

def att_test(y, M, restrict=None):
    sets = []
    for t, grp in M.groupby("treated"):
        ti = ix[t]
        if np.isnan(y[ti]) or (restrict is not None and not restrict[ti]):
            continue
        cs = [ix[c] for c in grp.control if not np.isnan(y[ix[c]]) and (restrict is None or restrict[ix[c]])]
        if cs:
            sets.append(np.array([y[ti]] + [y[c] for c in cs]))
    if len(sets) < 5:
        return dict(n_sets=len(sets))
    obs = np.array([v[0] - v[1:].mean() for v in sets])
    tau = obs.mean()
    perm = np.zeros(R_PERM)
    for v in sets:
        m, S = len(v), v.sum()
        alt = v - (S - v) / (m - 1)              # diff if member j were the treated one
        perm += alt[rng.integers(0, m, R_PERM)]
    perm /= len(sets)
    p = (1 + np.sum(np.abs(perm) >= abs(tau) - 1e-15)) / (1 + R_PERM)
    boot = np.array([obs[rng.integers(0, len(obs), len(obs))].mean() for _ in range(R_BOOT)])
    sd_pool = np.nanstd(y[pool & ~np.isnan(y)])
    return dict(n_sets=len(sets), n_controls=int(sum(len(v) - 1 for v in sets)),
                mean_treated=float(np.mean([v[0] for v in sets])),
                mean_controls=float(np.mean([v[1:].mean() for v in sets])),
                tau=float(tau), ci_lo=float(np.quantile(boot, .025)), ci_hi=float(np.quantile(boot, .975)),
                std_effect=float(tau / sd_pool) if sd_pool > 0 else np.nan, p_perm=float(p))

Y = {"P": P, "c": C, "b": B, "Dref": Dref, "Dcit": Dcit}
rows = []
for tr in ("T1", "T2"):
    Mt = pd.read_csv(PROC / f"matches_{tr}.csv")
    for meas, y in Y.items():
        for scope, rs in (("all_V", None), ("giant_component", in_gc)):
            r = att_test(y, Mt, rs)
            rows.append(dict(treatment=tr, measure=meas, scope=scope, **r))
T = pd.DataFrame(rows)

prim = T[T.scope == "all_V"].copy()
order = prim.p_perm.sort_values().index
m = len(order); adj = {}; run = 0
for k, i in enumerate(order):
    run = max(run, min(1, (m - k) * prim.loc[i, "p_perm"]))
    adj[i] = run
T["p_holm"] = T.index.map(adj)
T.to_csv(TAB / "s08_tests.csv", index=False)

# ================================================================ descriptive peripherality (pre-matching)
desc = []
for tr, col in (("T1", "lib_topic"), ("T2", "lib_author")):
    t = N[col].values == 1
    desc.append(f"{tr}: isolate share {iso[t].mean():.3f} vs pool {iso[pool].mean():.3f} | "
                f"in giant component {in_gc[t].mean():.3f} vs pool {in_gc[pool].mean():.3f}")

pd.set_option("display.width", 200)
show = T[["treatment", "measure", "scope", "n_sets", "mean_treated", "mean_controls", "tau",
          "ci_lo", "ci_hi", "std_effect", "p_perm", "p_holm"]]
lines = ["CONFIRMATORY TESTS (primary = all_V; Holm over 10 primary tests)",
         "direction: P, b, Dref, Dcit higher = more brokerage/diversity; c LOWER = more brokerage", "",
         show.round(4).to_string(index=False), "",
         "PERIPHERALITY (descriptive, before matching)"] + desc + [
         "", f"FoR divisions in d_ab: {len(codes)} | mean d_ab (off-diagonal) {Dmat[np.triu_indices(len(codes), 1)].mean():.3f}",
         f"Dcit defined for {int(np.isfinite(Dcit).sum())} papers | Dref for {int(np.isfinite(Dref).sum())}"]
(LOG / "s08_summary.txt").write_text("\n".join(lines))
print("\n".join(lines))
