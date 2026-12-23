"""Step 5b - Author-level library affiliation (lib_affil) and T2 treatment.

Run from the project root:
    python scripts/s05b_lib_affil.py

Sources of raw affiliation strings
    Dimensions: authors[].raw_affiliation, authors[].affiliations[].raw_affiliation / name
    Scopus:     'Authors with affiliations' (one entry per author, separated by '; ')
An affiliation segment of a library-science TEACHING unit (e.g. 'Department of Library and
Information Science') is flagged lis_dept and NOT counted as a library affiliation.

Outputs
    data/02_processed/authorships.csv          dim_id, author key, lib_affil, lis_dept, source
    data/02_processed/nodes_corpus.csv         + lib_topic (T1), lib_author (T2), n_lib_authors, lis_dept_paper
    outputs/logs/s05b_lib_strings.csv          every matched affiliation segment (UPLOAD THIS)
    outputs/logs/s05b_summary.txt              (UPLOAD THIS)
"""
import json, re
from collections import Counter
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data/02_processed"
LOG = ROOT / "outputs/logs"

TERMS = [
    r"librar(?:y|ies|ian)", r"bibliot\w*", r"biblioth\w*", r"kirjasto", r"knihovn\w*", r"kni[žz]nic\w*",
    r"knji[žz]nic\w*", r"k[öo]nyvt[áa]r\w*", r"k[üu]t[üu]phane\w*", r"raamatukogu", r"perpustakaan",
    r"llyfrgell", r"leabharlann", r"b[óo]kasafn\w*", r"th[ưu] vi[ệe]n", r"βιβλιοθ\w*", r"библиот\w*",
    r"图书馆", r"圖書館", r"図書館", r"도서관", r"مكتبة", r"کتابخانه", r"ספרי", r"ห้องสมุด", r"पुस्तकालय",
    r"\bTIB\b", r"\bZBW\b", r"\bZB ?MED\b", r"Leibniz[- ]Information(?:s)?[- ]?(?:Cent(?:re|er)|zentrum)",
]
LIB = re.compile("|".join(f"(?:{t})" for t in TERMS), re.I)
LIS = re.compile(r"(?:librar(?:y|ies)|bibliot\w*)\s*(?:and|&|,|und|e|y|et)?\s*information\s*(?:science|studies|management)"
                 r"|library\s+science|information\s+school|iSchool|bibliotheks?wissenschaft|biblioteconom\w*"
                 r"|bibliothekswissenschaft|school of (?:library|information)", re.I)
LIS = re.compile(LIS.pattern + r"|librar\w*\s*(?:&|and)\s*inf\.?\s*sci|bibliotecolog\w*\s*y\s*ciencias|^department of library$", re.I)
# street names and similar non-library uses
STREET = re.compile(r"(?:librar\w*|bibliot\w*|biblioth\w*)\s*(?:avenue|ave\b|road|rd\b|street|st\b|lane|marg)"
                    r"|bibliothek(?:s)?stra(?:ss|ß)e|bibliotheksweg", re.I)
NLM = re.compile(r"national library of medicine", re.I)
SEG_SPLIT = re.compile(r"\s*[;,]\s*")

def classify(text):
    """Return (lib_affil, lis_dept, matched_segment, term) for one raw affiliation string."""
    if not text:
        return 0, 0, None, None
    lis = 0
    for seg in SEG_SPLIT.split(str(text)):
        m = LIB.search(seg)
        if not m:
            continue
        if STREET.search(seg):
            continue
        if LIS.search(seg.strip()):
            lis = 1
            continue
        return 1, lis, seg.strip(), m.group(0)
    return 0, lis, None, None

corpus = pd.read_csv(PROC / "corpus.csv")
N = pd.read_csv(PROC / "nodes_corpus.csv")
ids = set(N.dim_id)
rows, hits = [], []

# ---------------- Dimensions
for line in open(PROC / "pubs_dimensions.jsonl"):
    p = json.loads(line)
    if p["id"] not in ids:
        continue
    for k, a in enumerate(p.get("authors") or []):
        texts = [str(x) for x in (a.get("raw_affiliation") or [])]
        texts += [str(f.get("raw_affiliation") or f.get("name") or "") for f in (a.get("affiliations") or [])]
        res = [classify(t) for t in texts]
        lib = max([r[0] for r in res], default=0)
        lis = max([r[1] for r in res], default=0)
        key = a.get("researcher_id") or f"name:{(a.get('last_name') or '').lower()}|{(a.get('first_name') or '')[:1].lower()}"
        nonnlm = int(any(r[0] and not NLM.search(r[2]) for r in res))
        rows.append((p["id"], k, key, lib, lis, nonnlm, "dimensions"))
        for r in res:
            if r[0]:
                hits.append((r[2], r[3], "dimensions"))

# ---------------- Scopus
full = pd.read_csv(ROOT / "data/00_input/full_dataset.csv", usecols=["EID", "Authors with affiliations"])
eid2dim = corpus.dropna(subset=["dim_id"]).set_index("EID").dim_id.to_dict()
for _, r in full.iterrows():
    d = eid2dim.get(r.EID)
    if d not in ids or not isinstance(r["Authors with affiliations"], str):
        continue
    for k, entry in enumerate(r["Authors with affiliations"].split("; ")):
        lib, lis, seg, term = classify(entry.split(".,", 1)[-1])   # drop 'Surname, F.,' prefix
        rows.append((d, k, f"scopus:{k}", lib, lis, int(lib and not NLM.search(seg)), "scopus"))
        if lib:
            hits.append((seg, term, "scopus"))

A = pd.DataFrame(rows, columns=["dim_id", "position", "author_key", "lib_affil", "lis_dept", "lib_affil_nonnlm", "source"])
A.to_csv(PROC / "authorships.csv", index=False)

pp = A.groupby(["dim_id", "source"]).lib_affil.sum().unstack(fill_value=0)
N["n_lib_authors_dim"] = N.dim_id.map(pp.get("dimensions", pd.Series(dtype=int))).fillna(0).astype(int)
N["n_lib_authors_scopus"] = N.dim_id.map(pp.get("scopus", pd.Series(dtype=int))).fillna(0).astype(int)
N["lib_topic"] = N.is_library.astype(int)                                           # T1
N["lib_author"] = ((N.n_lib_authors_dim + N.n_lib_authors_scopus) > 0).astype(int)  # T2
N["lib_author_nonnlm"] = N.dim_id.map(A.groupby("dim_id").lib_affil_nonnlm.max()).fillna(0).astype(int)  # sensitivity
N["lis_dept_paper"] = N.dim_id.map(A.groupby("dim_id").lis_dept.max()).fillna(0).astype(int)
N.to_csv(PROC / "nodes_corpus.csv", index=False)

H = pd.DataFrame(hits, columns=["segment", "term", "source"])
R = (H.groupby(["segment", "term"]).agg(n=("source", "size"), sources=("source", lambda s: "|".join(sorted(set(s)))))
       .reset_index().sort_values("n", ascending=False))
R.to_csv(LOG / "s05b_lib_strings.csv", index=False)

t1, t2 = N.lib_topic == 1, N.lib_author == 1
only_s = (N.n_lib_authors_dim == 0) & (N.n_lib_authors_scopus > 0)
only_d = (N.n_lib_authors_dim > 0) & (N.n_lib_authors_scopus == 0)
lines = [
    f"corpus papers: {len(N)}",
    f"T1 topic-library:            {int(t1.sum())}",
    f"T2 library-affiliated author:{int(t2.sum())}",
    f"  flagged by Dimensions only:  {int(only_d.sum())} | Scopus only: {int(only_s.sum())} | both: {int((t2 & ~only_d & ~only_s).sum())}",
    f"overlap T1 & T2:             {int((t1 & t2).sum())}",
    f"T1 or T2:                    {int((t1 | t2).sum())}",
    f"T2 excluding NLM-only papers:{int(N.lib_author_nonnlm.sum())}",
    f"papers with LIS-department author (not counted): {int(N.lis_dept_paper.sum())} | of which T1: {int((N.lis_dept_paper.astype(bool) & t1).sum())}",
    "",
    f"distinct matched segments: {len(R)}",
    "matched terms:",
    H.term.str.lower().value_counts().head(25).to_string(),
    "",
    "T2 x year band:",
    pd.crosstab(pd.cut(N.year, [0, 2018, 2020, 2022, 2024, 2100], labels=["<=2018", "19-20", "21-22", "23-24", "25+"]),
                N.lib_author).to_string(),
    "",
    "T2 x primary FoR (top 10):",
    pd.crosstab(N.for_primary.fillna("NA"), N.lib_author).sort_values(1, ascending=False).head(10).to_string(),
]
(LOG / "s05b_summary.txt").write_text("\n".join(lines))
print("\n".join(lines[:8]))
print("\nwritten: outputs/logs/s05b_summary.txt, outputs/logs/s05b_lib_strings.csv")
