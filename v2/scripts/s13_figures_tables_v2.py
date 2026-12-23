"""Step 13 - Final figures and LaTeX tables for the manuscript.

Networks: networkx + pygraphviz (sfdp / neato). Other plots: matplotlib.
Run from the project root:
    PYTHONHASHSEED=0 python scripts/s13_figures_tables.py
Outputs (outputs/figures/, outputs/tables/)
    fig1_coupling_network.pdf     giant component of G_c, communities, T1/T2 highlighted
    fig2_community_graph.pdf      community-level graph with library composition
    fig3_confirmatory_forest.pdf  standardised effects, 95%/90% CIs, equivalence band
    fig4_secondary_forest.pdf     rate/odds ratios: citations, funding, grants, isolation
    fig5_institution_network.pdf  institutions (>= 8 papers), coloured by T2 intensity
    tab1_data.tex ... tab6_exploratory.tex
    outputs/logs/s13_summary.txt  (UPLOAD THIS + the five PDFs)
"""
from pathlib import Path
import numpy as np
import pandas as pd
import networkx as nx
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
PROC, TAB, FIG, LOG = (ROOT / "data/02_processed", ROOT / "outputs/tables", ROOT / "outputs/figures", ROOT / "outputs/logs")
plt.rcParams.update({"font.family": "sans-serif", "font.size": 9, "axes.spines.top": False, "axes.spines.right": False})

LABELS = {"C1": "Reproducibility & domain workflows", "C2": "Ontologies & knowledge graphs",
          "C3": "Open science, sharing & citation", "C4": "FAIR assessment & FAIRification",
          "C5": "EOSC & European infrastructures", "C6": "FAIR Digital Objects & AI",
          "C7": "Earth & marine data infrastructures", "C8": "Fair exchange (off-topic)",
          "C9": "Algorithmic fairness (off-topic)", "residual": "Residual (small communities)"}
PAL = {"C1": "#4477AA", "C2": "#EE6677", "C3": "#228833", "C4": "#CCBB44", "C5": "#66CCEE",
       "C6": "#AA3377", "C7": "#997700", "C8": "#BBBBBB", "C9": "#999999", "residual": "#DDDDDD"}

N = (pd.read_csv(PROC / "nodes_corpus.csv").merge(pd.read_csv(PROC / "communities.csv"), on="dim_id")
       .merge(pd.read_csv(PROC / "measures.csv").drop(columns=["degree"]), on="dim_id"))
log = []

# ================================================================ Fig 1: coupling network (giant component)
E = pd.read_csv(PROC / "edges_coupling.csv"); E = E[E.shared >= 2]
gc_ids = set(N.dim_id[N.in_gc == 1])
E = E[E.u.isin(gc_ids) & E.v.isin(gc_ids)]
both = pd.concat([E[["u", "v", "salton"]], E.rename(columns={"u": "v", "v": "u"})[["u", "v", "salton"]]])
top3 = both.sort_values("salton", ascending=False).groupby("u").head(3)
keep = {tuple(sorted(x)) for x in zip(top3.u, top3.v)}
G = nx.Graph()
info = N.set_index("dim_id")
for pid in gc_ids:
    r = info.loc[pid]; t1, t2 = r.lib_topic == 1, r.lib_author == 1
    shape = "diamond" if (t1 and t2) else "triangle" if t1 else "square" if t2 else "circle"
    lib = t1 or t2
    G.add_node(pid, label="", shape=shape, style="filled", fixedsize="true",
               width="0.55" if lib else "0.28", height="0.55" if lib else "0.28",
               fillcolor=PAL.get(r.comm_g1, "#DDDDDD") + ("" if lib else "AA"),
               color="black" if lib else "none", penwidth="1.5" if lib else "0")
for u, v in keep:
    G.add_edge(u, v, color="#00000018", penwidth="0.8")
A = nx.nx_agraph.to_agraph(G)
A.graph_attr.update(overlap="true", outputorder="edgesfirst", bgcolor="white", splines="false", size="7.5,7.5", ratio="compress")
A.node_attr.update(margin="0")
A.layout(prog="sfdp")
A.draw(str(FIG / "fig1_coupling_network.pdf"))
log.append(f"fig1: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges (top-3 Salton edges per node, giant component)")

# ================================================================ Fig 2: community graph with library composition
Pt = pd.read_csv(TAB / "s06_communities.csv")
Pt = Pt[Pt.community.str.startswith("C")]
H = nx.Graph()
smax = Pt["size"].max()
for r in Pt.itertuples():
    H.add_node(r.community, shape="circle", style="filled", fixedsize="true", fontname="Helvetica", fontsize="9",
               width=f"{1.1 + 1.2 * np.sqrt(r.size / smax):.2f}", fillcolor=PAL[r.community] + "CC",
               label=f"{r.community}\n" + LABELS[r.community].split(' (')[0].replace(' & ', ' &\n', 1) + f"\nn={r.size}  T1={r.n_T1}  T2={r.n_T2}")
lab = dict(zip(N.dim_id, N.comm_g1))
Eall = pd.read_csv(PROC / "edges_coupling.csv"); Eall = Eall[Eall.shared >= 2]
W = {}
for u, v, w in zip(Eall.u, Eall.v, Eall.salton):
    a, b = lab[u], lab[v]
    if a != b and a in H and b in H:
        k = tuple(sorted((a, b))); W[k] = W.get(k, 0) + w
wmax = max(W.values())
for (a, b), w in W.items():
    if w / wmax >= 0.03:
        H.add_edge(a, b, penwidth=f"{0.4 + 6 * w / wmax:.2f}", color="#55555588")
A = nx.nx_agraph.to_agraph(H)
A.graph_attr.update(overlap="false", splines="true", sep="+15", outputorder="edgesfirst", bgcolor="white", size="7,7")
A.layout(prog="neato"); A.draw(str(FIG / "fig2_community_graph.pdf"))

# ================================================================ Fig 3: confirmatory forest
T8 = pd.read_csv(TAB / "s08_tests.csv"); T8 = T8[T8.scope == "all_V"]
S8 = pd.read_csv(TAB / "s08b_sensitivity.csv"); S8 = S8[S8.variant == "main"]
EQ = pd.read_csv(TAB / "s08b_equivalence.csv")
MNAME = {"P": "Participation coefficient P", "c": "Brokerage (−constraint)", "b": "Betweenness",
         "Dref": "Diversity of references", "Dcit": "Diversity of citers"}
fig, ax = plt.subplots(figsize=(6.2, 4.2))
yt, ylab, y = [], [], 0
for tr, col in (("T1", "#4477AA"), ("T2", "#EE6677")):
    for m in ["P", "c", "b", "Dref", "Dcit"]:
        r = T8[(T8.treatment == tr) & (T8.measure == m)].iloc[0]
        s = S8[(S8.treatment == tr) & (S8.measure == m)].iloc[0]
        sd = r.tau / r.std_effect if r.std_effect else np.nan
        sign = -1 if m == "c" else 1
        est, lo95, hi95 = sign * r.std_effect, sign * r.ci_lo / sd, sign * r.ci_hi / sd
        lo90, hi90 = sign * s.ci90_lo, sign * s.ci90_hi
        lo95, hi95 = min(lo95, hi95), max(lo95, hi95); lo90, hi90 = min(lo90, hi90), max(lo90, hi90)
        ax.plot([lo95, hi95], [y, y], color=col, lw=1)
        ax.plot([lo90, hi90], [y, y], color=col, lw=3.2, solid_capstyle="butt")
        ax.plot(est, y, "o", color="white", mec=col, ms=5, zorder=3)
        eq = EQ[(EQ.treatment == tr) & (EQ.measure == m)].equivalent_within_0_2SD.iloc[0]
        ylab.append(f"{tr} · {MNAME[m]}" + ("  ≡" if eq else "")); yt.append(y); y -= 1
    y -= 0.6
ax.axvspan(-0.2, 0.2, color="#00000010", lw=0)
ax.axvline(0, color="black", lw=0.6)
ax.set_yticks(yt); ax.set_yticklabels(ylab)
ax.set_xlabel("Standardised effect (SD units): library papers − matched controls")
ax.set_title("thick 90% CI · thin 95% CI · grey band ±0.2 SD · ≡ equivalent", fontsize=8, loc="left")
fig.tight_layout(); fig.savefig(FIG / "fig3_confirmatory_forest.pdf", bbox_inches="tight"); plt.close(fig)

# ================================================================ Fig 4: secondary forest
M9 = pd.read_csv(TAB / "s09_models.csv")
pick = [("H3 NB citations", "Citations (rate ratio)"), ("H4 logit funded", "Funded (odds ratio)"),
        ("H4 NB n_grants", "Number of grants (rate ratio)"),
        ("POSTHOC logit isolate (+refs+canon+lis)", "Isolated in G_c (odds ratio)†")]
fig, ax = plt.subplots(figsize=(6.2, 3.0))
yt, ylab, y = [], [], 0
for mod, nm in pick:
    for tr, col, dy in (("T1", "#4477AA", 0.18), ("T2", "#EE6677", -0.18)):
        r = M9[(M9.model == mod) & (M9.term == tr)]
        if r.empty:
            continue
        r = r.iloc[0]
        ax.plot([r.effect_lo, r.effect_hi], [y + dy, y + dy], color=col, lw=2)
        ax.plot(r.effect, y + dy, "o", color="white", mec=col, ms=5, zorder=3)
    yt.append(y); ylab.append(nm); y -= 1
ax.set_xscale("log"); ax.axvline(1, color="black", lw=0.6)
from matplotlib.ticker import FixedLocator, NullLocator, FormatStrFormatter
ax.xaxis.set_major_locator(FixedLocator([0.25, 0.5, 0.75, 1, 1.5, 2, 3, 4]))
ax.xaxis.set_minor_locator(NullLocator()); ax.xaxis.set_major_formatter(FormatStrFormatter("%g"))
ax.set_yticks(yt); ax.set_yticklabels(ylab)
ax.plot([], [], color="#4477AA", lw=2, label="T1: about libraries"); ax.plot([], [], color="#EE6677", lw=2, label="T2: by library staff")
ax.legend(frameon=False, fontsize=8, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2); ax.set_xlabel("Ratio (95% CI), log scale; † post hoc")
fig.tight_layout(); fig.savefig(FIG / "fig4_secondary_forest.pdf", bbox_inches="tight"); plt.close(fig)

# ================================================================ Fig 5: institution network
I = pd.read_csv(PROC / "institutions.csv"); EI = pd.read_csv(PROC / "edges_institutions.csv")
Ik = I[I.n_papers >= 8].set_index("org_id")
EI = EI[EI.u.isin(Ik.index) & EI.v.isin(Ik.index)]
bothI = pd.concat([EI, EI.rename(columns={"u": "v", "v": "u"})])
keepI = {tuple(sorted(x)) for x in zip(*bothI.sort_values("weight", ascending=False).groupby("u").head(3)[["u", "v"]].values.T)}
labelled = set(Ik.sort_values("net_b", ascending=False).index[:12]) | set(Ik[Ik.int_T2 >= 0.5].index)
cmap = plt.get_cmap("Reds")
J = nx.Graph()
for o, r in Ik.iterrows():
    rgb = cmap(0.3 + 0.7 * min(r.int_T2 / 0.5, 1)) if r.int_T2 > 0 else (0.86, 0.86, 0.86)
    J.add_node(o, shape="circle", style="filled", fixedsize="true", width=f"{0.12 + 0.5 * np.sqrt(r.n_papers / Ik.n_papers.max()):.2f}",
               fillcolor="#%02x%02x%02x" % tuple(int(255 * c) for c in rgb[:3]), color="#444444", penwidth="0.4",
               label="", xlabel=(str(r["name"])[:34] if o in labelled else ""), fontsize="11", fontname="Helvetica")
for u, v in keepI:
    J.add_edge(u, v, color="#00000020", penwidth="0.4")
A = nx.nx_agraph.to_agraph(J)
A.graph_attr.update(overlap="false", outputorder="edgesfirst", bgcolor="white", forcelabels="true", splines="false", size="7.5,7.5")
A.layout(prog="sfdp"); A.draw(str(FIG / "fig5_institution_network.pdf"))
log.append(f"fig5: {J.number_of_nodes()} institutions (>= 8 papers), {J.number_of_edges()} edges")

# ================================================================ LaTeX tables
def tex(df, name, caption, label):
    df.to_csv(TAB / name.replace(".tex", ".csv"), index=False)
    s = df.to_latex(index=False, escape=True, float_format="%.3f", caption=caption, label=label, position="htbp")
    s = s.replace("\\begin{table}", "\\begin{table}\n\\small")
    (TAB / name).write_text(s)

corpus = pd.read_csv(PROC / "corpus.csv")
tab1 = pd.DataFrame([
    ("Scopus records (Papachristopoulos et al.)", len(corpus)),
    ("Matched in Dimensions (DOI or title)", int(corpus.dim_id.notna().sum())),
    ("Corpus papers (distinct Dimensions IDs)", len(N)),
    ("T1: papers about libraries", int(N.lib_topic.sum())),
    ("T2: papers with a library-affiliated author", int(N.lib_author.sum())),
    ("T1 and T2", int(((N.lib_topic == 1) & (N.lib_author == 1)).sum())),
    ("Cited references (outside corpus)", sum(1 for _ in open(PROC / "refs_meta.jsonl"))),
    ("Citing publications", sum(1 for _ in open(PROC / "citing_pubs.jsonl"))),
    ("Coupling edges (>= 2 shared references)", int((pd.read_csv(PROC / "edges_coupling.csv").shared >= 2).sum())),
    ("Papers in the giant component of G_c", int(N.in_gc.sum())),
    ("Grants linked to corpus papers", len(pd.read_csv(PROC / "grants_clean.csv"))),
    ("Policy documents citing the corpus", sum(1 for _ in open(PROC / "policy_docs.jsonl"))),
    ("Datasets linked to corpus papers", sum(1 for _ in open(PROC / "datasets.jsonl"))),
], columns=["Item", "Count"])
tex(tab1, "tab1_data.tex", "Data and networks.", "tab:data")

t2 = T8[["treatment", "measure", "n_sets", "mean_treated", "mean_controls", "tau", "ci_lo", "ci_hi", "std_effect", "p_perm", "p_holm"]].copy()
t2["measure"] = t2.measure.map(MNAME).str.replace("Brokerage (−constraint)", "Burt constraint", regex=False)
tex(t2, "tab2_confirmatory.tex", "Confirmatory tests (matched ATT, permutation within matched sets, Holm over 10 tests).", "tab:confirm")
tex(EQ, "tab3_robustness.tex", "Robustness across pre-registered sensitivity analyses and post-hoc equivalence tests (90\\% CI within $\\pm 0.2$ SD).", "tab:robust")
tex(M9[M9.term.isin(["T1", "T2"])][["model", "term", "effect", "effect_lo", "effect_hi", "p", "n"]],
    "tab4_secondary.tex", "Secondary and post-hoc models (ratios with 95\\% CI).", "tab:secondary")
tab5 = pd.read_csv(TAB / "s06_communities.csv")[["community", "size", "top_for", "top_keywords", "n_T1", "n_T2"]].copy()
tab5.insert(1, "label", tab5.community.map(LABELS).fillna("Isolates"))
tab5["top_keywords"] = tab5.top_keywords.str.split("; ").str[:4].str.join("; ")
tex(tab5, "tab5_communities.tex", "Communities of the coupling graph (Leiden, $\\gamma=1$).", "tab:communities")
H5 = pd.read_csv(TAB / "s11_prediction.csv"); H6 = pd.read_csv(TAB / "s12_ml.csv")
tab6 = pd.concat([H5.assign(analysis="H5 hyperedge prediction").rename(columns={"score": "model"})[["analysis", "negatives", "model", "AUC", "AP"]],
                  H6.assign(analysis="H6 library status", negatives=H6.treatment).rename(columns={"auc_mean": "AUC", "null_95": "AP"})[["analysis", "negatives", "model", "AUC", "AP"]]])
tex(tab6, "tab6_exploratory.tex", "Exploratory analyses: H5 (AUC, AP) and H6 (cross-validated AUC; last column = 95th percentile of the permutation null).", "tab:explore")

log.append("tables: tab1_data, tab2_confirmatory, tab3_robustness, tab4_secondary, tab5_communities, tab6_exploratory (.tex)")
(LOG / "s13_summary.txt").write_text("\n".join(log))
print("\n".join(log))
