"""Step 6 - Leiden communities on the coupling graph G_c (>= 2 shared references).

Pre-registered (memo s3): modularity objective, gamma = 1, 100 seeds, best modularity kept,
stability = ARI across runs, communities < 20 nodes pooled into 'residual'. Isolates labelled
'isolate'. gamma = 0.5 and 2 computed for sensitivity analysis 5.

Run from the project root:
    python scripts/s06_communities.py

Outputs
    data/02_processed/communities.csv          dim_id + community labels (g1, g05, g2)
    outputs/tables/s06_communities.csv         community profiles (size, FoR, keywords, journals)
    outputs/figures/s06_community_graph.pdf    community-level graph (networkx + pygraphviz)
    outputs/logs/s06_summary.txt               (UPLOAD THIS, plus the table)
"""
import re
from collections import Counter
from itertools import combinations
from pathlib import Path
import numpy as np
import pandas as pd
import igraph as ig
import leidenalg
import networkx as nx
from sklearn.metrics import adjusted_rand_score

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data/02_processed"
TAB = ROOT / "outputs/tables"
FIG = ROOT / "outputs/figures"
LOG = ROOT / "outputs/logs"
for d in (TAB, FIG, LOG):
    d.mkdir(parents=True, exist_ok=True)
SEEDS, MIN_SIZE, THRESH = 100, 20, 2

N = pd.read_csv(PROC / "nodes_corpus.csv")
ids = list(N.dim_id)
ix = {p: i for i, p in enumerate(ids)}
E = pd.read_csv(PROC / "edges_coupling.csv")
E = E[E.shared >= THRESH]
g = ig.Graph(n=len(ids), edges=list(zip(E.u.map(ix), E.v.map(ix))), directed=False)
g.es["weight"] = E.salton.tolist()
deg = np.array(g.degree())
iso = deg == 0
print(f"G_c: {g.vcount()} nodes, {g.ecount()} edges, isolates {iso.sum()}")

def run(gamma):
    parts = []
    for s in range(SEEDS):
        p = leidenalg.find_partition(g, leidenalg.RBConfigurationVertexPartition, weights="weight",
                                     resolution_parameter=gamma, seed=s, n_iterations=-1)
        parts.append((g.modularity(p.membership, weights="weight"), list(p.membership)))
    parts.sort(key=lambda t: -t[0])
    best_q, best = parts[0]
    nz = ~iso   # stability on non-isolates
    aris = [adjusted_rand_score(np.array(a[1])[nz], np.array(b[1])[nz]) for a, b in combinations(parts, 2)]
    return best_q, np.array(best), float(np.mean(aris)), float(np.min(aris))

def pool(memb):
    """relabel by size (C1 largest); communities < MIN_SIZE -> 'residual'; isolates -> 'isolate'."""
    lab = np.array(memb, dtype=object)
    sizes = Counter(m for m, z in zip(memb, iso) if not z)
    order = [m for m, c in sizes.most_common() if c >= MIN_SIZE]
    ren = {m: f"C{k + 1}" for k, m in enumerate(order)}
    out = []
    for m, z in zip(memb, iso):
        out.append("isolate" if z else ren.get(m, "residual"))
    return np.array(out)

res = {}
for gamma, tag in ((1.0, "g1"), (0.5, "g05"), (2.0, "g2")):
    q, memb, ari, ari_min = run(gamma)
    res[tag] = dict(q=q, memb=memb, ari=ari, ari_min=ari_min, lab=pool(memb),
                    n_raw=len(set(memb[~iso])))
    print(f"gamma {gamma}: Q {q:.4f} | raw communities {res[tag]['n_raw']} | mean ARI {ari:.3f}")

C = pd.DataFrame({"dim_id": ids, "comm_g1": res["g1"]["lab"], "comm_g05": res["g05"]["lab"],
                  "comm_g2": res["g2"]["lab"], "comm_g1_raw": res["g1"]["memb"], "degree": deg})
C.to_csv(PROC / "communities.csv", index=False)

# ---------------------------------------------------------------- community profiles
full = pd.read_csv(ROOT / "data/00_input/full_dataset.csv", usecols=["EID", "Author Keywords"])
kw = N[["dim_id", "EID"]].merge(full, on="EID", how="left")
kw["kws"] = kw["Author Keywords"].fillna("").map(
    lambda s: {re.sub(r"\s+", " ", k.strip().lower()) for k in s.split(";") if k.strip()})
kw = kw.set_index("dim_id").kws
KWALL = Counter(k for s in kw for k in s)
generic = {"fair", "fair principles", "fair data", "fair data principles", "fair guiding principles"}

D = N.merge(C, on="dim_id")
rows = []
labs = [f"C{k}" for k in range(1, 1 + sum(1 for x in set(res["g1"]["lab"]) if x.startswith("C")))] + ["residual", "isolate"]
for c in labs:
    sub = D[D.comm_g1 == c]
    if sub.empty:
        continue
    kc = Counter(k for i in sub.dim_id for k in kw.get(i, set()))
    lift = sorted(((kc[k] / len(sub)) / (KWALL[k] / len(N)), k) for k in kc if kc[k] >= 4 and k not in generic)[::-1]
    fors = sub.for_primary.fillna("NA").value_counts(normalize=True).head(3)
    rows.append(dict(
        community=c, size=len(sub),
        top_for="; ".join(f"{k[:2]} {v:.0%}" for k, v in fors.items()),
        top_keywords="; ".join(k for _, k in lift[:8]),
        frequent_keywords="; ".join(k for k, _ in kc.most_common(12) if k not in generic)[:200],
        top_journals="; ".join(sub.journal.dropna().value_counts().head(3).index),
        median_year=sub.year.median(), median_degree=sub.degree.median(),
        n_T1=int(sub.lib_topic.sum()), n_T2=int(sub.lib_author.sum()),
    ))
P = pd.DataFrame(rows)
P.to_csv(TAB / "s06_communities.csv", index=False)

# ---------------------------------------------------------------- community graph (pygraphviz)
lab = res["g1"]["lab"]
W = Counter()
for (u, v), w in zip(g.get_edgelist(), g.es["weight"]):
    a, b = lab[u], lab[v]
    if a != b and a.startswith("C") and b.startswith("C"):
        W[tuple(sorted((a, b)))] += w
H = nx.Graph()
size = {c: n for c, n in zip(P.community, P["size"]) if c.startswith("C")}
for c in size:
    if True:
        H.add_node(c, label=f"{c}\nn={size[c]}", width=f"{0.4 + 1.6 * np.sqrt(size[c] / max(size.values())):.2f}",
                   shape="circle", style="filled", fillcolor="#dfe6ee", fontsize="11", fontname="Helvetica",
                   fixedsize="true")
wmax = max(W.values()) if W else 1
for (a, b), w in W.items():
    if w / wmax >= 0.03:
        H.add_edge(a, b, penwidth=f"{0.4 + 6 * w / wmax:.2f}", color="#7a8899")
A = nx.nx_agraph.to_agraph(H)
A.graph_attr.update(overlap="false", splines="true", sep="+12", outputorder="edgesfirst", bgcolor="white")
A.layout(prog="neato")
A.draw(str(FIG / "s06_community_graph.pdf"))

# ---------------------------------------------------------------- summary
lines = []
for tag, gm in (("g1", 1.0), ("g05", 0.5), ("g2", 2.0)):
    r = res[tag]
    vc = pd.Series(r["lab"]).value_counts()
    lines.append(f"gamma {gm}: modularity {r['q']:.4f} | raw communities {r['n_raw']} | "
                 f"pooled C* {sum(1 for x in vc.index if x.startswith('C'))} | residual {vc.get('residual', 0)} | "
                 f"isolates {vc.get('isolate', 0)} | ARI mean {r['ari']:.3f} min {r['ari_min']:.3f}")
lines += ["", f"ARI between gamma=1 and 0.5: {adjusted_rand_score(res['g1']['memb'][~iso], res['g05']['memb'][~iso]):.3f}",
          f"ARI between gamma=1 and 2:   {adjusted_rand_score(res['g1']['memb'][~iso], res['g2']['memb'][~iso]):.3f}",
          "", "community profiles (gamma = 1):",
          P.drop(columns=["frequent_keywords"]).to_string(index=False, max_colwidth=70)]
(LOG / "s06_summary.txt").write_text("\n".join(lines))
print("\n".join(lines[:3]))
print("\nwritten: outputs/logs/s06_summary.txt, outputs/tables/s06_communities.csv, outputs/figures/s06_community_graph.pdf")
