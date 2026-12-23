"""Step 13c - Quotient graphs of the two bibliographic coupling graphs.

Paper bibliographic coupling graph G_c (2,529 papers; >= 2 shared references; Salton weights):
  fig1a  quotient by Leiden community (gamma = 1; C1-C9, pooled small communities, isolates)
  fig1b  quotient by primary FoR division (divisions with >= 20 papers; others pooled; unclassified)
Institution bibliographic coupling graph (779 organisations with >= 3 corpus papers):
  fig5a  quotient by country (15 largest; others pooled)
  fig5b  quotient by Dimensions organisation type

Quotient graph: one node per class; node area proportional to class cardinality (papers or
organisations); edge {A,B} weight = sum of the coupling weights between members of A and of B
(intra-class weight reported in the node label as the share of the class's total weight).
Drawn: edges carrying >= 2% (papers) / 5% (organisations) of the largest inter-class weight; width proportional to weight.
Library information (fill colour, sequential scale): papers -> share of library papers (T1 or T2);
organisations -> share of organisations with at least one T2 paper. Labels give the counts.
Graphs built with networkx and written to DOT; layout by Graphviz neato (-Tplain), all labels directly below\nthe nodes, rendering by neato -n2 at fixed positions (pygraphviz is not used: it misreads some node names).

Run from the project root:
    PYTHONHASHSEED=0 python scripts/s13c_quotient_graphs_v3.py
Outputs: outputs/tables/quotient_macros.tex (\\rComm, \\rFoR, \\rCountry, \\rOrgType for the captions),
         outputs/figures/fig1a_quotient_community.pdf, fig1b_quotient_for.pdf,
         fig5a_quotient_country.pdf, fig5b_quotient_orgtype.pdf, outputs/tables/s13c_quotients.csv
"""
from collections import defaultdict
from pathlib import Path
import numpy as np
import pandas as pd
import networkx as nx
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
PROC, FIG, TAB = ROOT / "data/02_processed", ROOT / "outputs/figures", ROOT / "outputs/tables"
CMAP = plt.get_cmap("YlOrRd")
EDGE_MIN = 0.02
FONT = 20                      # label font (pt) before LaTeX scales the figure to text width
LINE_IN = FONT * 1.2 / 72      # label line height in inches
COMM = {"C1": "C1 Reproducibility &\\ndomain workflows", "C2": "C2 Ontologies &\\nknowledge graphs",
        "C3": "C3 Open science,\\nsharing & citation", "C4": "C4 FAIR assessment &\\nFAIRification",
        "C5": "C5 EOSC & European\\ninfrastructures", "C6": "C6 FAIR Digital\\nObjects & AI",
        "C7": "C7 Earth & marine\\ndata infrastructures", "C8": "C8 Fair exchange\\n(off-topic)",
        "C9": "C9 Algorithmic\\nfairness (off-topic)", "residual": "Small communities\\n(pooled)",
        "isolate": "Isolates"}


# ---------------------------------------------------------------------------------------------
# Graphviz I/O without pygraphviz: networkx graphs are written to DOT here and passed to the
# Graphviz binaries directly (layout: neato -Tplain; rendering: neato -n2 -Tpdf).
import shlex, subprocess

def _q(v):
    return '"' + str(v).replace('\\', '\\\\').replace('"', '\\"').replace("\\\\n", "\\n") + '"'

def to_dot(G):
    out = ["graph G {"]
    for key in ("graph", "node", "edge"):
        if key in G.graph:
            out.append(key + " [" + ", ".join(f"{a}={_q(b)}" for a, b in G.graph[key].items()) + "];")
    out += [f"{_q(n)} [" + ", ".join(f"{a}={_q(b)}" for a, b in d.items()) + "];" for n, d in G.nodes(data=True)]
    out += [f"{_q(u)} -- {_q(v)} [" + ", ".join(f"{a}={_q(b)}" for a, b in d.items()) + "];" for u, v, d in G.edges(data=True)]
    return "\n".join(out + ["}"])

def neato_layout(G, args):
    r = subprocess.run(["neato"] + args + ["-Tplain"], input=to_dot(G), capture_output=True, text=True)
    pos = {}
    for line in r.stdout.splitlines():
        t = shlex.split(line)
        if t and t[0] == "node":
            pos[t[1]] = (float(t[2]) * 72.0, float(t[3]) * 72.0)     # inches -> points
    if len(pos) != G.number_of_nodes():
        raise SystemExit("neato layout failed:\n" + r.stderr[-500:])
    return pos

def remove_overlaps(pos, half, margin=6.0, iters=5000):
    """Minimal-displacement overlap removal for axis-aligned boxes (centres pos, half-sizes half, points).
    Overlapping pairs are pushed apart along the axis of smaller overlap; repeated until none remain.
    (Used instead of Graphviz 'prism', which many Graphviz builds lack.)"""
    keys = list(pos)
    P = np.array([pos[k] for k in keys], float)
    Hs = np.array([half[k] for k in keys], float) + margin / 2
    for _ in range(iters):
        moved = False
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                d = P[j] - P[i]
                ox = Hs[i, 0] + Hs[j, 0] - abs(d[0])
                oy = Hs[i, 1] + Hs[j, 1] - abs(d[1])
                if ox > 0 and oy > 0:
                    moved = True
                    if ox < oy:
                        s_ = np.sign(d[0]) or 1.0
                        P[i, 0] -= s_ * ox / 2; P[j, 0] += s_ * ox / 2
                    else:
                        s_ = np.sign(d[1]) or 1.0
                        P[i, 1] -= s_ * oy / 2; P[j, 1] += s_ * oy / 2
        if not moved:
            break
    return {k: tuple(P[i]) for i, k in enumerate(keys)}

def hexcol(x, vmax):
    r, g, b, _ = CMAP(0.08 + 0.85 * min(x / vmax, 1.0) if vmax > 0 else 0.08)
    return "#%02x%02x%02x" % (int(255 * r), int(255 * g), int(255 * b))

def quotient(cls, edges, wcol):
    """cls: Series node -> class; edges: DataFrame u, v, weight column. Returns inter and intra weights."""
    a, b = edges.u.map(cls), edges.v.map(cls)
    inter, intra = defaultdict(float), defaultdict(float)
    for x, y, w in zip(a, b, edges[wcol]):
        if x == y:
            intra[x] += w
        else:
            inter[tuple(sorted((x, y)))] += w
    return inter, intra

def draw(classes, size, label, fill, inter, path, unit_in=1.1, legend="", edge_min=EDGE_MIN):
    """Quotient graph drawing. Step 1: neato layout of the class nodes (sizes respected, no overlap).
    Step 2: every label is placed directly BELOW its node, as a separate plaintext node, and the
    drawing is rendered at fixed positions (neato -n2)."""
    import subprocess
    smax = max(size.values())
    wmax = max(inter.values()) if inter else 1
    width = {c: 0.25 + unit_in * np.sqrt(size[c] / smax) for c in classes}
    edges = [(a, b, w) for (a, b), w in sorted(inter.items(), key=lambda t: t[1])
             if w / wmax >= edge_min and a in width and b in width]
    # Graphviz node identifiers: plain ASCII ids (class names may contain ':', ',', '&', '<' ...)
    nid = {c: f"q{i}" for i, c in enumerate(classes)}
    # ---- step 1: layout
    L = nx.Graph()
    for c in classes:
        nlines = label[c].count("\\n") + 1
        # reserve room for the label under the node: layout box = node + label height
        lw = max(len(t) for t in label[c].split("\\n")) * FONT * 0.55 / 72    # label width estimate (in)
        L.add_node(nid[c], shape="box", fixedsize="true", width=f"{max(width[c], lw):.2f}",
                   height=f"{width[c] + LINE_IN * nlines + 0.15:.2f}", label="")
    for a, b, w in edges:
        L.add_edge(nid[a], nid[b], weight=f"{1 + 9 * w / wmax:.2f}", len="0.4")
    half = {nid[c]: (float(L.nodes[nid[c]]["width"]) * 36, float(L.nodes[nid[c]]["height"]) * 36) for c in classes}
    connected = [n for n in L.nodes if L.degree(n) > 0]
    alone = [n for n in L.nodes if L.degree(n) == 0]          # classes with no drawn edge
    pos = neato_layout(L.subgraph(connected).copy(), ["-Goverlap=true"]) if connected else {}
    # compact start: scale positions so that the median edge spans ~1.2 box widths, then remove overlaps
    if edges:
        el = np.median([np.hypot(pos[nid[a]][0] - pos[nid[b]][0], pos[nid[a]][1] - pos[nid[b]][1]) for a, b, _ in edges])
        target = 1.2 * 2 * np.median([h[0] for h in half.values()])
        f = target / el if el > 0 else 1.0
        pos = {k: (x * f, y * f) for k, (x, y) in pos.items()}
    pos = remove_overlaps(pos, {k: half[k] for k in pos})
    # edge-less classes: one row directly under the connected part, in the given class order
    if alone:
        xs = [p_[0] - half[k][0] for k, p_ in pos.items()] or [0.0]
        ys = [p_[1] - half[k][1] for k, p_ in pos.items()] or [0.0]
        x0, y0 = min(xs), min(ys) - 30
        rowh = max(half[k][1] for k in alone)
        for k in alone:
            pos[k] = (x0 + half[k][0], y0 - rowh)
            x0 += 2 * half[k][0] + 20
    xs = [p_[0] for p_ in pos.values()]; ys = [p_[1] for p_ in pos.values()]
    pos = {k: (x - min(xs) + 50, y - min(ys) + 50) for k, (x, y) in pos.items()}
    distinct = len({(round(pos[nid[c]][0]), round(pos[nid[c]][1])) for c in classes})
    if distinct < len(classes):
        raise SystemExit(f"layout failed for {Path(path).name}: {distinct} distinct positions for {len(classes)} classes")
    # ---- step 2: fixed-position drawing
    D = nx.Graph()
    D.graph["graph"] = {"outputorder": "edgesfirst", "bgcolor": "white", "pad": "0.3", "splines": "false",
                        "fontname": "Helvetica"}
    for c in classes:
        x, y = pos[nid[c]]
        nlines = label[c].count("\\n") + 1
        boxh = width[c] + LINE_IN * nlines + 0.15                # inches, as in the layout box
        cy = y + (boxh / 2 - width[c] / 2) * 72                   # node at the top of its box
        D.add_node(f"n{nid[c]}", pos=f"{x:.1f},{cy:.1f}!", label="", shape="circle", fixedsize="true",
                   width=f"{width[c]:.2f}", style="filled", fillcolor=fill[c], color="#333333", penwidth="0.6")
        ly = cy - width[c] * 36 - nlines * LINE_IN * 36 - 4       # label centred just below the node
        D.add_node(f"l{nid[c]}", pos=f"{x:.1f},{ly:.1f}!", label=label[c], shape="plaintext",
                   fontname="Helvetica", fontsize=str(FONT), width="0", height="0", margin="0.02",
                   style="filled", fillcolor="#FFFFFFD9", color="#FFFFFF00")
    for a, b, w in edges:
        D.add_edge(f"n{nid[a]}", f"n{nid[b]}", penwidth=f"{0.3 + 7 * w / wmax:.2f}", color="#4D4D4D88")
    dot = Path(str(path).replace(".pdf", ".dot"))
    dot.write_text(to_dot(D))
    subprocess.run(["neato", "-n2", "-Tpdf", str(dot), "-o", str(path)], check=True)
    return len(classes), len(edges)

def assortativity(inter, intra):
    """Newman's weighted attribute assortativity of the ORIGINAL graph w.r.t. the partition, computed from
    the quotient graph with self-loops: e_ab = share of total edge weight between classes a and b
    (each undirected inter-class edge split equally between e_ab and e_ba; intra-class weight on e_aa);
    r = (sum_a e_aa - sum_a a_a^2) / (1 - sum_a a_a^2), a_a = sum_b e_ab."""
    cls = sorted({c for p in inter for c in p} | set(intra))
    ix = {c: i for i, c in enumerate(cls)}
    e = np.zeros((len(cls), len(cls)))
    for (a, b), w in inter.items():
        e[ix[a], ix[b]] += w / 2; e[ix[b], ix[a]] += w / 2
    for a, w in intra.items():
        e[ix[a], ix[a]] += w
    e /= e.sum()
    aa = e.sum(axis=1)
    return float((np.trace(e) - (aa ** 2).sum()) / (1 - (aa ** 2).sum()))

rows, log, R, VMAX = [], [], {}, {}

# ======================================================================= papers
N = (pd.read_csv(PROC / "nodes_corpus.csv")
       .merge(pd.read_csv(PROC / "communities.csv")[["dim_id", "comm_g1"]], on="dim_id")).set_index("dim_id")
# T1 = library-related papers (institutional sense of 'library'; data/00_input/t1_library_sense.csv)
_sense = pd.read_csv(ROOT / "data/00_input/t1_library_sense.csv")
N["lib_topic"] = N.index.isin(set(_sense.dim_id[_sense.sense == "institutional"])).astype(int)
N["lib"] = ((N.lib_topic == 1) | (N.lib_author == 1)).astype(int)
E = pd.read_csv(PROC / "edges_coupling.csv")
E = E[E.shared >= 2]

def paper_quotient(cls, name, order, pretty, path, legend):
    inter, intra = quotient(cls, E, "salton")
    size = cls.value_counts().to_dict()
    tot = defaultdict(float)
    for (a, b), w in inter.items():
        tot[a] += w; tot[b] += w
    share = {c: N.loc[cls.index[cls == c], "lib"].mean() for c in order}
    vmax = max(share.values())
    lab, fill = {}, {}
    for c in order:
        m = cls == c
        t1, t2 = int(N.loc[m, "lib_topic"].sum()), int(N.loc[m, "lib_author"].sum())
        within = intra[c] / (intra[c] + tot[c]) if (intra[c] + tot[c]) > 0 else float("nan")
        lab[c] = f"{pretty(c)}\\nn {size[c]} · T1 {t1} · T2 {t2}" + ("" if np.isnan(within) else f" · w {within:.0%}")
        fill[c] = hexcol(share[c], vmax)
        rows.append(dict(graph="papers", partition=name, cls=c, size=size[c], T1=t1, T2=t2,
                         lib_share=round(share[c], 4), within_share=round(within, 4) if not np.isnan(within) else None))
    r = assortativity(inter, intra); R[name] = r; VMAX[name] = vmax
    nn, ne = draw(order, size, lab, fill, inter, path,
                  legend=legend + f" Light to dark: 0 to {vmax:.0%}. Weighted assortativity r = {r:.3f}.")
    log.append(f"{path.name}: {nn} classes, {ne} edges drawn, weighted assortativity r = {r:.4f}")

cls = N.comm_g1
order = [c for c in COMM if c in set(cls)]
paper_quotient(cls, "community", order, lambda c: COMM[c], FIG / "fig1a_quotient_community.pdf",
               "Node area: papers. Fill: share of library-related or library-authored papers (T1 or T2). within: share of coupling weight inside the class.")

f = N.for_primary.fillna("Unclassified")
f = f.where(f == "Unclassified", f.str[:2] + " " + f.str[3:])
big = f.value_counts()
keep = set(big[big >= 20].index)
cls = f.where(f.isin(keep), "Other fields (< 20 papers each)")
order = [c for c in cls.value_counts().index]
wrap = lambda s: s if len(s) < 22 else s[:s.rfind(" ", 0, 22)] + "\\n" + s[s.rfind(" ", 0, 22) + 1:]
paper_quotient(cls, "FoR", order, lambda c: wrap(c.replace("&", "and")), FIG / "fig1b_quotient_for.pdf",
               "Node area: papers (primary FoR division). Fill: share of library-related or library-authored papers (T1 or T2).")

# ======================================================================= institutions
I = pd.read_csv(PROC / "institutions.csv").set_index("org_id")
I["has_T2"] = (I.int_T2 > 0).astype(int)
EI = pd.read_csv(PROC / "edges_institutions.csv")

def inst_quotient(cls, name, order, pretty, path, legend):
    inter, intra = quotient(cls, EI, "weight")
    size = cls.value_counts().to_dict()
    tot = defaultdict(float)
    for (a, b), w in inter.items():
        tot[a] += w; tot[b] += w
    share = {c: I.loc[cls.index[cls == c], "has_T2"].mean() for c in order}
    vmax = max(share.values())
    lab, fill = {}, {}
    for c in order:
        m = cls == c
        k2 = int(I.loc[m, "has_T2"].sum())
        papers = int(I.loc[m, "n_papers"].sum())
        within = intra[c] / (intra[c] + tot[c]) if (intra[c] + tot[c]) > 0 else float("nan")
        lab[c] = f"{pretty(c)}\\n{size[c]} orgs · T2 {k2}" + ("" if np.isnan(within) else f" · w {within:.0%}")
        fill[c] = hexcol(share[c], vmax)
        rows.append(dict(graph="institutions", partition=name, cls=c, size=size[c], papers=papers, orgs_with_T2=k2,
                         lib_share=round(share[c], 4), within_share=round(within, 4) if not np.isnan(within) else None))
    r = assortativity(inter, intra); R[name] = r; VMAX[name] = vmax
    nn, ne = draw(order, size, lab, fill, inter, path,
                  legend=legend + f" Light to dark: 0 to {vmax:.0%}. Weighted assortativity r = {r:.3f}.", edge_min=0.05)
    log.append(f"{path.name}: {nn} classes, {ne} edges drawn, weighted assortativity r = {r:.4f}")

top = I.country.value_counts().index[:15]
cls = I.country.where(I.country.isin(top), "Other countries").fillna("Other countries")
order = list(cls.value_counts().index)
inst_quotient(cls, "country", order, lambda c: c.replace("United States", "USA").replace("United Kingdom", "UK"),
              FIG / "fig5a_quotient_country.pdf",
              "Node area: organisations. Fill: share of organisations with a library-affiliated-author paper (T2).")

cls = I.types.fillna("Other").str.split("|").str[0]
order = list(cls.value_counts().index)
inst_quotient(cls, "org_type", order, lambda c: c, FIG / "fig5b_quotient_orgtype.pdf",
              "Node area: organisations (Dimensions type). Fill: share of organisations with a T2 paper.")

pd.DataFrame(rows).to_csv(TAB / "s13c_quotients.csv", index=False)
pd.DataFrame([dict(partition=k, weighted_assortativity=v) for k, v in R.items()]).to_csv(TAB / "s13c_assortativity.csv", index=False)
# LaTeX macros used in the figure captions of manuscript/main.tex
macros = {"rComm": f"{R['community']:.3f}", "rFoR": f"{R['FoR']:.3f}", "rCountry": f"{R['country']:.3f}",
          "rOrgType": f"{R['org_type']:.3f}",
          "fComm": f"{100 * VMAX['community']:.0f}\\%", "fFoR": f"{100 * VMAX['FoR']:.0f}\\%",
          "fCountry": f"{100 * VMAX['country']:.0f}\\%", "fOrgType": f"{100 * VMAX['org_type']:.0f}\\%"}
(TAB / "quotient_macros.tex").write_text(
    "% generated by s13c_quotient_graphs_v3.py -- do not edit\n" +
    "".join(f"\\newcommand{{\\{k}}}{{{v}}}\n" for k, v in macros.items()))
print("\n".join(log))
