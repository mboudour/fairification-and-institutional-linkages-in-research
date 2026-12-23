"""Step 11 - H5 (EXPLORATORY): hyperedge prediction on the organisation hypergraph H_O.

Memo s3 (H5):
  vertices = Dimensions research organisations; hyperedges = corpus papers (size 2..10 orgs)
  temporal split: model fitted on 2022-23 hyperedges with features from <= 2021 history,
                  evaluated on 2024-26 hyperedges with features from <= 2023 history
  only hyperedges whose organisations all appear in the history are predictable (share reported)
  negatives (1:1 each): size-matched random node sets; 'hard' clique-derived sets (random walk on the
                  clique expansion, never observed)
  scores: mean pairwise co-occurrence, generalised common neighbours, mean pairwise Adamic-Adar,
          gradient boosting on all hyperedge features;  metrics AUC, AP
  question: among top-ranked MISSING org pairs (distance 2 in the full clique expansion, never
            co-authoring), are library-linked orgs and library-infrastructure pairs over-represented?
     library-linked org = org with >= 1 library-affiliated authorship (lexicon of Step 5b)
     infrastructure org = org whose dominant community is C5 (EOSC / European infrastructures)
                          or C7 (Earth and marine data infrastructures)

Run from the project root:
    python scripts/s11_hypergraph.py
Outputs
    outputs/tables/s11_prediction.csv, s11_missing_top.csv
    outputs/logs/s11_summary.txt   (UPLOAD THIS)
"""
import json, math, random
from collections import defaultdict, Counter
from itertools import combinations
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import hypergeom
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score, average_precision_score

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data/02_processed"
TAB = ROOT / "outputs/tables"
LOG = ROOT / "outputs/logs"
SEED, MAXS, TOPK = 20261030, 10, 500
random.seed(SEED); np.random.seed(SEED)

# library lexicon: identical to Step 5b (executed from that script's header)
src = (ROOT / "scripts/s05b_lib_affil_v2.py").read_text().split("corpus = pd.read_csv")[0]
lexicon = {"__file__": str(ROOT / "scripts/s05b_lib_affil_v2.py")}
exec(src, lexicon)
classify = lexicon["classify"]

N = pd.read_csv(PROC / "nodes_corpus.csv").merge(pd.read_csv(PROC / "communities.csv")[["dim_id", "comm_g1"]], on="dim_id")
year = dict(zip(N.dim_id, N.year)); comm = dict(zip(N.dim_id, N.comm_g1))
ids = set(N.dim_id)

# ---------------------------------------------------------------- hyperedges and org flags
H, lib_org, org_comm = {}, set(), defaultdict(Counter)
for l in open(PROC / "pubs_dimensions.jsonl"):
    p = json.loads(l)
    if p["id"] not in ids or p["id"] in H:
        continue
    orgs = frozenset(o["id"] for o in (p.get("research_orgs") or []) if isinstance(o, dict) and o.get("id"))
    H[p["id"]] = orgs
    for o in orgs:
        if comm[p["id"]] != "isolate":
            org_comm[o][comm[p["id"]]] += 1 / len(orgs)
    for a in p.get("authors") or []:
        for f in a.get("affiliations") or []:
            txt = str(f.get("raw_affiliation") or f.get("name") or "")
            if f.get("id") and classify(txt)[0]:
                lib_org.add(f["id"])
        for t in a.get("raw_affiliation") or []:
            if classify(str(t))[0]:
                for f in a.get("affiliations") or []:
                    if f.get("id"):
                        lib_org.add(f["id"])
dom = {o: c.most_common(1)[0][0] for o, c in org_comm.items() if c}
infra = {o for o, c in dom.items() if c in ("C5", "C7")}

class Hist:
    """Pairwise statistics of a set of hyperedges (clique expansion)."""
    def __init__(self, edges):
        self.deg, self.nbr, self.pair = Counter(), defaultdict(set), Counter()
        self.seen = set(edges)
        for e in edges:
            for v in e:
                self.deg[v] += 1
            for a, b in combinations(sorted(e), 2):
                self.pair[(a, b)] += 1; self.nbr[a].add(b); self.nbr[b].add(a)
        self.nodes = [v for v in self.deg]
        self.cnodes = [v for v in self.nodes if self.nbr[v]]
    def aa(self, a, b):
        return sum(1 / math.log(len(self.nbr[z])) for z in self.nbr[a] & self.nbr[b] if len(self.nbr[z]) > 1)
    def feats(self, S):
        S = sorted(S); prs = list(combinations(S, 2))
        co = [self.pair.get(p, 0) for p in prs]
        cn = [len(self.nbr[a] & self.nbr[b]) for a, b in prs]
        aa = [self.aa(a, b) for a, b in prs]
        inter = set.intersection(*(self.nbr[v] for v in S)) if S else set()
        dg = [math.log1p(self.deg[v]) for v in S]
        return [len(S), np.mean(co), np.min(co), np.mean([c > 0 for c in co]), np.mean(cn), np.min(cn),
                len(inter), np.mean(aa), np.min(aa), np.mean(dg), np.min(dg)]
FEATS = ["size", "co_mean", "co_min", "pairs_seen", "cn_mean", "cn_min", "gcn", "aa_mean", "aa_min", "deg_mean", "deg_min"]

def neg_random(h, k):
    return frozenset(random.sample(h.nodes, k))

def neg_hard(h, k, tries=50):
    for _ in range(tries):
        S = {random.choice(h.cnodes)}
        while len(S) < k:
            cand = h.nbr[random.choice(list(S))] - S
            if not cand:
                break
            S.add(random.choice(list(cand)))
        S = frozenset(S)
        if len(S) == k and S not in h.seen:
            return S
    return None

def build(hist_years, target_years):
    hist = [e for p, e in H.items() if year.get(p) in hist_years and len(e) >= 2]
    h = Hist(hist)
    known = set(h.deg)
    targ = [e for p, e in H.items() if year.get(p) in target_years and 2 <= len(e) <= MAXS]
    pos = [e for e in targ if e <= known]
    rows = []
    for e in pos:
        rows.append((h.feats(e), 1, "pos"))
        rows.append((h.feats(neg_random(h, len(e))), 0, "random"))
        hn = neg_hard(h, len(e))
        if hn is not None:
            rows.append((h.feats(hn), 0, "hard"))
    X = np.array([r[0] for r in rows], float); y = np.array([r[1] for r in rows]); kind = np.array([r[2] for r in rows])
    return h, X, y, kind, len(targ), len(pos)

yrs = lambda a, b: set(range(a, b + 1))
_, Xtr, ytr, ktr, ntr_all, ntr_pos = build(yrs(1990, 2021), yrs(2022, 2023))
hte, Xte, yte, kte, nte_all, nte_pos = build(yrs(1990, 2023), yrs(2024, 2030))
clf = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, random_state=SEED).fit(Xtr, ytr)

res = []
for neg in ("random", "hard"):
    m = (kte == "pos") | (kte == neg)
    for name, score in (("co-occurrence (mean)", Xte[m, 1]), ("common neighbours (mean)", Xte[m, 4]),
                        ("generalised CN", Xte[m, 6]), ("Adamic-Adar (mean)", Xte[m, 7]),
                        ("gradient boosting", clf.predict_proba(Xte[m])[:, 1])):
        res.append(dict(negatives=neg, score=name, n_pos=int(yte[m].sum()), n_neg=int((1 - yte[m]).sum()),
                        AUC=roc_auc_score(yte[m], score), AP=average_precision_score(yte[m], score)))
R = pd.DataFrame(res)
R.to_csv(TAB / "s11_prediction.csv", index=False)

# ---------------------------------------------------------------- missing org pairs (full history)
hall = Hist([e for e in H.values() if len(e) >= 2])
clf_all = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, random_state=SEED).fit(
    np.vstack([Xtr, Xte]), np.concatenate([ytr, yte]))
core = {o for o in hall.deg if hall.deg[o] >= 3}
cands = set()
for z in hall.nodes:
    nb = sorted(v for v in hall.nbr[z] if v in core)
    for a, b in combinations(nb, 2):
        if (a, b) not in hall.pair:
            cands.add((a, b))
cands = sorted(cands)
n_cand_total = len(cands)
if len(cands) > 200_000:                      # cap for run time; uniform seeded sample
    cands = random.sample(cands, 200_000)
Xc = np.array([hall.feats(c) for c in cands], float)
sc = clf_all.predict_proba(Xc)[:, 1]
C = pd.DataFrame(cands, columns=["org_a", "org_b"]); C["score"] = sc
C["lib_any"] = C.org_a.isin(lib_org) | C.org_b.isin(lib_org)
C["lib_infra"] = (C.org_a.isin(lib_org) & C.org_b.isin(infra)) | (C.org_b.isin(lib_org) & C.org_a.isin(infra))
C["cross_comm"] = C.org_a.map(dom) != C.org_b.map(dom)
# degree of each org (number of hyperedges) for a degree-stratified baseline
C["deg_min"] = np.minimum(C.org_a.map(hall.deg), C.org_b.map(hall.deg))
C["deg_max"] = np.maximum(C.org_a.map(hall.deg), C.org_b.map(hall.deg))
C["stratum"] = (pd.qcut(C.deg_min.rank(method="first"), 5, labels=False).astype(str) + "_" +
                pd.qcut(C.deg_max.rank(method="first"), 5, labels=False).astype(str))
C["tiebreak"] = np.random.default_rng(SEED).random(len(C))
C = C.sort_values(["score", "tiebreak"], ascending=False).reset_index(drop=True)
top = C.head(TOPK)
n_tied = int((C.score >= top.score.iloc[-1] - 1e-12).sum())
C.to_csv(PROC / "missing_pairs_scored.csv", index=False)

names = {}
for l in open(PROC / "pubs_dimensions.jsonl"):
    for o in json.loads(l).get("research_orgs") or []:
        if isinstance(o, dict):
            names.setdefault(o.get("id"), o.get("name"))
top.assign(name_a=top.org_a.map(names), name_b=top.org_b.map(names),
           comm_a=top.org_a.map(dom), comm_b=top.org_b.map(dom)).to_csv(TAB / "s11_missing_top.csv", index=False)

def enrich_strat(col, reps=2000):
    """observed top count vs expectation (and permutation) holding the degree-stratum mix of the top set fixed."""
    base = C.groupby("stratum")[col].mean()
    mix = top.stratum.value_counts()
    exp = float((mix * base.reindex(mix.index)).sum())
    obs = int(top[col].sum())
    rng = np.random.default_rng(SEED)
    by = {s_: g[col].values for s_, g in C.groupby("stratum")}
    sims = np.array([sum(rng.choice(by[s_], k, replace=False).sum() for s_, k in mix.items()) for _ in range(reps)])
    p = (1 + (sims >= obs).sum()) / (1 + reps)
    return f"{col:10} degree-stratified: observed {obs} | expected {exp:.1f} | enrichment {obs / exp if exp else float('nan'):.2f} | p(upper, perm) {p:.4g}"

def enrich(col):
    Kp, n, k = int(C[col].sum()), len(C), int(top[col].sum())
    base = Kp / n
    p = hypergeom.sf(k - 1, n, Kp, TOPK)
    return f"{col:10} top-{TOPK}: {k} ({k / TOPK:.1%}) | all candidates: {Kp} ({base:.1%}) | enrichment {k / TOPK / base if base else float('nan'):.2f} | p(upper) {p:.4g}"

pd.set_option("display.width", 200)
lines = [f"orgs in H_O: {len(hall.deg)} | library-linked orgs: {len(lib_org & set(hall.deg))} | infrastructure orgs (C5, C7): {len(infra)}",
         f"train: target hyperedges {ntr_all}, predictable (all orgs in history) {ntr_pos} ({ntr_pos / max(ntr_all, 1):.1%})",
         f"test:  target hyperedges {nte_all}, predictable {nte_pos} ({nte_pos / max(nte_all, 1):.1%})",
         "", "HYPEREDGE PREDICTION (test 2024-26)", R.round(4).to_string(index=False), "",
         f"MISSING ORG PAIRS: candidates (distance 2, orgs with >= 3 papers) {n_cand_total} | scored {len(C)}",
         f"candidates tied at the top-{TOPK} cut-off score: {n_tied} (ties broken at random)",
         enrich("lib_any"), enrich("lib_infra"), enrich("cross_comm"),
         enrich_strat("lib_any"), enrich_strat("lib_infra"), enrich_strat("cross_comm"),
         "", "score distribution of candidates: " + str(C.score.describe().round(3).to_dict()), "",
         "top 15 predicted missing pairs:",
         top.head(15).assign(a=top.org_a.map(names).str[:40], b=top.org_b.map(names).str[:40])[["a", "b", "score", "lib_any", "lib_infra"]].round(3).to_string(index=False)]
(LOG / "s11_summary.txt").write_text("\n".join(lines))
print("\n".join(lines))
