"""Step 4 - Build node table, networks and hypergraphs (no API calls).

Run from the project root:
    python scripts/s04_build_networks.py

Outputs (data/02_processed/)
    nodes_corpus.csv            one row per corpus paper (attributes, funding, flags)
    grants_clean.csv            grants with real-USD amounts and programme flag
    author_funding.csv          fractional grant USD allocated to matched investigator-authors
    edges_internal_citation.csv corpus -> corpus (directed)
    edges_coupling.csv          bibliographic coupling among corpus (shared refs, Salton cosine)
    edges_cocitation.csv        co-citation among corpus (co-citing papers, Salton cosine)
    edges_extended.csv          refs <- corpus <- citers (directed, all node types)
    hyper_authors.json          paper -> list of author keys (hyperedges)
    hyper_orgs.json             paper -> list of organisation ids (hyperedges)
outputs/logs/s04_summary.txt   (UPLOAD THIS)
"""
import json, math
from collections import Counter
from pathlib import Path
import numpy as np
import pandas as pd
import scipy.sparse as sp
import networkx as nx

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data/02_processed"
LOG = ROOT / "outputs/logs"
PROGRAMME_CAP = 1e9      # grants above 1 billion USD are programme-level records -> amount set missing
BASE_YEAR = 2024

# BLS CPI-U, U.S. city average, annual average (1982-84 = 100)
CPI = {1990: 130.7, 1991: 136.2, 1992: 140.3, 1993: 144.5, 1994: 148.2, 1995: 152.4, 1996: 156.9,
       1997: 160.5, 1998: 163.0, 1999: 166.6, 2000: 172.2, 2001: 177.1, 2002: 179.9, 2003: 184.0,
       2004: 188.9, 2005: 195.3, 2006: 201.6, 2007: 207.342, 2008: 215.303, 2009: 214.537,
       2010: 218.056, 2011: 224.939, 2012: 229.594, 2013: 232.957, 2014: 236.736, 2015: 237.017,
       2016: 240.007, 2017: 245.120, 2018: 251.107, 2019: 255.657, 2020: 258.811, 2021: 270.970,
       2022: 292.655, 2023: 304.702, 2024: 313.689}
def deflator(y):
    if y is None or (isinstance(y, float) and math.isnan(y)):
        return np.nan
    y = int(min(max(y, 1990), BASE_YEAR))
    return CPI[BASE_YEAR] / CPI[y]

def jl(name):
    return [json.loads(l) for l in open(PROC / name)]

def for_div(p):
    """2-digit FoR divisions of a record (ANZSRC 2020 preferred)."""
    cats = p.get("category_for_2020") or p.get("category_for") or []
    out = []
    for c in cats:
        n = c.get("name", "")
        if len(n) >= 3 and n[:2].isdigit() and not n[2].isdigit():
            out.append(n)
    return out

# ================================================================ corpus nodes
corpus = pd.read_csv(PROC / "corpus.csv")
cm = corpus.dropna(subset=["dim_id"]).groupby("dim_id").agg(
    EID=("EID", "first"), is_library=("is_library", "max"), scopus_type=("Document Type", "first"),
    match_method=("match_method", "first"), source_title=("Source title", "first")).reset_index()
cset = set(cm.dim_id)
lib = set(cm.loc[cm.is_library == 1, "dim_id"])
cpubs = {}
for p in jl("pubs_dimensions.jsonl"):
    if p["id"] in cset:
        cpubs[p["id"]] = p

# ================================================================ grants
graw = {g["id"]: g for g in jl("grants.jsonl")}
G = pd.read_csv(PROC / "grants.csv")
def funder_name(g):
    if g.get("funding_org_name"):
        return g["funding_org_name"]
    f = g.get("funders")
    if isinstance(f, list) and f and isinstance(f[0], dict):
        return f[0].get("name")
    return None
G["funder"] = G.grant_id.map(lambda i: funder_name(graw.get(i, {})))
G["programme_flag"] = (G.funding_usd > PROGRAMME_CAP).astype(int)
G["usd_nominal"] = G.funding_usd.where(G.programme_flag == 0)
G["usd_real"] = G.usd_nominal * G.start_year.map(deflator)
G["n_pubs_eff"] = G.n_pubs_dimensions.where(G.n_pubs_dimensions > 0, G.n_pubs_in_corpus).clip(lower=1)
G["usd_real_per_pub"] = G.usd_real / G.n_pubs_eff
G.to_csv(PROC / "grants_clean.csv", index=False)

EG = pd.read_csv(PROC / "edges_pub_grant.csv").merge(
    G[["grant_id", "usd_real_per_pub", "usd_real", "funder", "funder_country", "programme_flag"]], on="grant_id", how="left")
paper_fund = EG.groupby("corpus_id").agg(
    n_grants=("grant_id", "nunique"),
    usd_real_frac=("usd_real_per_pub", lambda s: s.sum(min_count=1)),
    any_usd_missing=("usd_real_per_pub", lambda s: int(s.isna().any())),
    n_funder_countries=("funder_country", "nunique"))

# --- author allocation: only matched investigator-authors
def author_key(a):
    if a.get("researcher_id"):
        return a["researcher_id"]
    ln, fn = (a.get("last_name") or "").strip().lower(), (a.get("first_name") or "").strip().lower()
    return f"name:{ln}|{fn[:1]}" if ln else None

inv = {}
for gid, g in graw.items():
    inv[gid] = {i.get("researcher_id") or i.get("id") for i in (g.get("investigators") or [])
                if isinstance(i, dict) and (i.get("researcher_id") or i.get("id"))}
af = []
for _, r in EG.dropna(subset=["usd_real_per_pub"]).iterrows():
    p = cpubs.get(r.corpus_id, {})
    rids = {a.get("researcher_id") for a in (p.get("authors") or []) if a.get("researcher_id")}
    m = sorted(rids & inv.get(r.grant_id, set()))
    for a in m:
        af.append((a, r.corpus_id, r.grant_id, r.usd_real_per_pub / len(m)))
AF = pd.DataFrame(af, columns=["researcher_id", "corpus_id", "grant_id", "usd_real_alloc"])
AF.to_csv(PROC / "author_funding.csv", index=False)

# ================================================================ other layers
EC = pd.read_csv(PROC / "edges_pub_cites_corpus.csv")          # citer -> corpus
ER = pd.read_csv(PROC / "edges_corpus_cites_ref.csv")          # corpus -> ref
EPOL = pd.read_csv(PROC / "edges_policy_cites_corpus.csv")
ED = pd.read_csv(PROC / "edges_pub_dataset.csv")

# ================================================================ node table
rows = []
for pid in cm.dim_id:
    p = cpubs.get(pid, {})
    divs = for_div(p)
    authors = p.get("authors") or []
    rows.append(dict(
        dim_id=pid, year=p.get("year"), type=p.get("type"), document_type=p.get("document_type"),
        journal=(p.get("journal") or {}).get("title"),
        for_primary=divs[0] if divs else None, for_divs="|".join(divs), n_for_divs=len(divs),
        n_authors=p.get("authors_count") or len(authors),
        n_authors_with_rid=sum(1 for a in authors if a.get("researcher_id")),
        n_orgs=len(p.get("research_orgs") or []),
        n_countries=len(p.get("research_org_countries") or []),
        countries="|".join(c.get("name", "") for c in (p.get("research_org_countries") or []) if isinstance(c, dict)),
        times_cited=p.get("times_cited"), fcr=p.get("field_citation_ratio"), rcr=p.get("relative_citation_ratio"),
        altmetric=p.get("altmetric"), open_access="|".join(p.get("open_access") or []),
        n_refs=len(p.get("reference_ids") or []),
    ))
N = pd.DataFrame(rows).merge(cm, on="dim_id", how="left")
N = N.merge(paper_fund, left_on="dim_id", right_index=True, how="left")
N["n_grants"] = N.n_grants.fillna(0).astype(int)
N["funded"] = (N.n_grants > 0).astype(int)
N["log_usd_real_frac"] = np.log1p(N.usd_real_frac)
N["n_policy_cit"] = N.dim_id.map(EPOL.groupby("cited_id").size()).fillna(0).astype(int)
N["n_datasets"] = N.dim_id.map(ED.groupby("corpus_id").size()).fillna(0).astype(int)
N["n_cit_fetched"] = N.dim_id.map(EC.groupby("cited_id").size()).fillna(0).astype(int)
N["cites_wilkinson"] = N.dim_id.isin(set(ER.loc[ER.ref_id == "pub.1005603549", "corpus_id"])).astype(int)

# ================================================================ internal citation
EI = EC[EC.citing_in_corpus == 1][["citing_id", "cited_id"]].drop_duplicates()
EI = EI[EI.citing_id != EI.cited_id]
EI.to_csv(PROC / "edges_internal_citation.csv", index=False)

# ================================================================ coupling & co-citation
ids = list(N.dim_id)
ix = {p: i for i, p in enumerate(ids)}
def salton_edges(M):
    """M: (corpus x features) binary csr -> edge list with shared count and Salton cosine."""
    M = (M > 0).astype(np.float64).tocsr()
    S = (M @ M.T).tocoo()
    deg = np.asarray(M.sum(axis=1)).ravel()
    keep = S.row < S.col
    r, c, w = S.row[keep], S.col[keep], S.data[keep]
    cos = w / np.sqrt(deg[r] * deg[c])
    return pd.DataFrame({"u": [ids[i] for i in r], "v": [ids[j] for j in c],
                         "shared": w.astype(int), "salton": cos.round(5)})

refs = sorted(set(ER.ref_id))
rx = {r: i for i, r in enumerate(refs)}
A = sp.csr_matrix((np.ones(len(ER)), ([ix[c] for c in ER.corpus_id], [rx[r] for r in ER.ref_id])),
                  shape=(len(ids), len(refs)))
ECOUP = salton_edges(A)
ECOUP.to_csv(PROC / "edges_coupling.csv", index=False)

citers = sorted(set(EC.citing_id))
cx = {c: i for i, c in enumerate(citers)}
B = sp.csr_matrix((np.ones(len(EC)), ([ix[c] for c in EC.cited_id], [cx[c] for c in EC.citing_id])),
                  shape=(len(ids), len(citers)))
ECOC = salton_edges(B)
ECOC.to_csv(PROC / "edges_cocitation.csv", index=False)

# ================================================================ extended directed network
EX = pd.concat([
    pd.DataFrame({"src": ER.corpus_id, "dst": ER.ref_id, "layer": "corpus_cites_ref"}),
    pd.DataFrame({"src": EC.citing_id, "dst": EC.cited_id, "layer": "citer_cites_corpus"}),
]).drop_duplicates(["src", "dst"])
EX = EX[EX.src != EX.dst]
EX.to_csv(PROC / "edges_extended.csv", index=False)

# ================================================================ hypergraphs
HA, HO = {}, {}
for pid in ids:
    p = cpubs.get(pid, {})
    HA[pid] = sorted({k for k in (author_key(a) for a in (p.get("authors") or [])) if k})
    HO[pid] = sorted({o.get("id") for o in (p.get("research_orgs") or []) if isinstance(o, dict) and o.get("id")}
                     | {o for o in (p.get("research_orgs") or []) if isinstance(o, str)})
(PROC / "hyper_authors.json").write_text(json.dumps(HA))
(PROC / "hyper_orgs.json").write_text(json.dumps(HO))

N.to_csv(PROC / "nodes_corpus.csv", index=False)

# ================================================================ summary (structure only - no outcome tests)
def gstats(name, edges, u, v, w=None, directed=False):
    g = nx.DiGraph() if directed else nx.Graph()
    g.add_nodes_from(ids)
    g.add_edges_from(zip(edges[u], edges[v]))
    und = g.to_undirected() if directed else g
    gc = max(nx.connected_components(und), key=len)
    d = dict(und.degree())
    L = [d[i] for i in lib]; O = [d[i] for i in ids if i not in lib]
    return (f"{name:22} edges {g.number_of_edges():>8} | density {nx.density(und):.4f} | "
            f"giant comp {len(gc)}/{len(ids)} | isolates {sum(1 for x in d.values() if x == 0)} | "
            f"lib in GC {len(gc & lib)}/{len(lib)} | median deg lib {np.median(L):.0f} other {np.median(O):.0f}")

m = N.is_library == 1
lines = [
    f"corpus nodes: {len(N)} | library {int(m.sum())}",
    "",
    "NETWORKS (corpus nodes)",
    gstats("internal citation", EI, "citing_id", "cited_id", directed=True),
    gstats("coupling (>=1 ref)", ECOUP, "u", "v"),
    gstats("coupling (>=2 refs)", ECOUP[ECOUP.shared >= 2], "u", "v"),
    gstats("co-citation (>=1)", ECOC, "u", "v"),
    f"extended directed network: nodes {len(set(EX.src) | set(EX.dst))} | edges {len(EX)}",
    f"corpus papers citing Wilkinson 2016: library {int(N.loc[m,'cites_wilkinson'].sum())}/{int(m.sum())} | "
    f"other {int(N.loc[~m,'cites_wilkinson'].sum())}/{int((~m).sum())}",
    "",
    "HYPERGRAPHS",
    f"  author hyperedges: {sum(1 for v in HA.values() if v)} | distinct authors {len({a for v in HA.values() for a in v})} | "
    f"with researcher_id {len({a for v in HA.values() for a in v if not a.startswith('name:')})}",
    f"  org hyperedges:    {sum(1 for v in HO.values() if v)} | distinct orgs {len({o for v in HO.values() for o in v})}",
    f"  hyperedge size authors: median {np.median([len(v) for v in HA.values() if v]):.0f}, max {max(len(v) for v in HA.values())}",
    "",
    "GRANTS (cleaned)",
    f"  programme-level grants (> $1B, amount set missing): {int(G.programme_flag.sum())}",
    f"  grants with real-USD amount: {int(G.usd_real.notna().sum())}/{len(G)}",
    f"  real USD per grant: median {G.usd_real.median():,.0f} | mean {G.usd_real.mean():,.0f} | max {G.usd_real.max():,.0f}",
    f"  per-pub share:      median {G.usd_real_per_pub.median():,.0f} | max {G.usd_real_per_pub.max():,.0f}",
    f"  funder names found: {int(G.funder.notna().sum())}/{len(G)}",
    "  top funders:",
    G.funder.value_counts().head(12).to_string(),
    f"  author allocations: {len(AF)} rows | researchers {AF.researcher_id.nunique()} | papers {AF.corpus_id.nunique()}",
    "",
    "programme-level grants removed:",
    G.loc[G.programme_flag == 1, ["grant_id", "funder", "funding_usd", "n_pubs_dimensions"]].to_string(),
    "",
    "NODE ATTRIBUTE COVERAGE",
    f"  for_primary: {N.for_primary.notna().mean():.1%} | year: {N.year.notna().mean():.1%} | "
    f"authors with researcher_id: {N.n_authors_with_rid.sum()}/{N.n_authors.sum()}",
    "  primary FoR division x library:",
    pd.crosstab(N.for_primary.fillna("NA"), N.is_library).sort_values(0, ascending=False).head(15).to_string(),
    "",
    "  type x library:",
    pd.crosstab(N.type, N.is_library).to_string(),
]
(LOG / "s04_summary.txt").write_text("\n".join(lines))
print("\n".join(lines[:12]))
print("\nwritten: outputs/logs/s04_summary.txt")
