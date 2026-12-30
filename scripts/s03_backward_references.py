"""Step 3 - Backward references: metadata for every publication the corpus cites.

Run from the project root:
    python scripts/s03_backward_references.py

Outputs
    data/01_dimensions/s03_refs/batch_XXX.json        raw responses (resumable)
    data/02_processed/edges_corpus_cites_ref.csv      corpus_id -> ref_id (+ ref_in_corpus)
    data/02_processed/refs_meta.jsonl                 metadata of cited publications (non-corpus)
    outputs/logs/s03_summary.txt                      (UPLOAD THIS)
"""
import json, time
from collections import Counter
from pathlib import Path
import pandas as pd
import dimcli

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/01_dimensions/s03_refs"
PROC = ROOT / "data/02_processed"
LOG = ROOT / "outputs/logs"
RAW.mkdir(parents=True, exist_ok=True)
BATCH = 400

key = (ROOT / "dimensions_api_key.txt").read_text().strip()
dimcli.login(key=key, endpoint="https://app.dimensions.ai/api/dsl/v2", verbose=False)
dsl = dimcli.Dsl(verbose=False)

corpus = pd.read_csv(PROC / "corpus.csv")
cset = set(corpus.dim_id.dropna())
lib_ids = set(corpus.loc[corpus.is_library == 1, "dim_id"].dropna())

# corpus records (dedupe by id)
cpubs = {}
for line in open(PROC / "pubs_dimensions.jsonl"):
    p = json.loads(line)
    if p["id"] in cset:
        cpubs[p["id"]] = p

E = pd.DataFrame([(pid, r) for pid, p in cpubs.items() for r in (p.get("reference_ids") or [])],
                 columns=["corpus_id", "ref_id"]).drop_duplicates()
E["ref_in_corpus"] = E.ref_id.isin(cset).astype(int)
E["corpus_is_library"] = E.corpus_id.isin(lib_ids).astype(int)
E.to_csv(PROC / "edges_corpus_cites_ref.csv", index=False)

todo = sorted(set(E.ref_id) - cset)
batches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]
print(f"reference edges {len(E)} | unique refs outside corpus {len(todo)} | batches {len(batches)}")

avail = set(dsl.query("describe source publications").json.get("fields", {}).keys())
fields = [f for f in ["id", "doi", "title", "year", "type", "document_type", "journal",
                      "category_for", "category_for_2020", "research_org_countries",
                      "times_cited", "authors_count"] if f in avail]
errors = []
for k, b in enumerate(batches, 1):
    out = RAW / f"batch_{k:03d}.json"
    if out.exists():
        continue
    q = (f"search publications where id in [{', '.join(chr(34) + x + chr(34) for x in b)}] "
         f"return publications[{'+'.join(fields)}] limit 1000")
    for attempt in range(3):
        js = dsl.query(q).json
        if "errors" not in js:
            break
        time.sleep(10 * (attempt + 1))
    if "errors" in js:
        errors.append((k, str(js["errors"])[:300]))
        continue
    out.write_text(json.dumps(js.get("publications", [])))
    if k % 10 == 0 or k == len(batches):
        print(f"batch {k}/{len(batches)}")
    time.sleep(0.5)

meta = {}
for f in sorted(RAW.glob("batch_*.json")):
    for p in json.loads(f.read_text()):
        meta[p["id"]] = p
with open(PROC / "refs_meta.jsonl", "w") as fh:
    for p in meta.values():
        fh.write(json.dumps(p) + "\n")

# ---------------------------------------------------------------- summary
def forcodes(p):
    cats = p.get("category_for_2020") or p.get("category_for") or []
    return [c.get("name", "") for c in cats]

has_for = sum(1 for p in meta.values() if forcodes(p))
top2 = Counter()
for p in meta.values():
    for n in forcodes(p):
        if len(n) >= 2 and n[:2].isdigit() and (len(n) < 3 or not n[2].isdigit()):
            top2[n] += 1
indeg = E.groupby("ref_id").size().sort_values(ascending=False)
title = lambda i: (meta.get(i) or cpubs.get(i) or {}).get("title", "?")[:90]
nref = E.groupby("corpus_id").size()
lib_n = nref.reindex(list(lib_ids)).fillna(0)
oth_n = nref.reindex([i for i in cset if i not in lib_ids]).fillna(0)

lines = [
    f"errors: {errors}",
    "",
    f"reference edges (corpus -> ref):     {len(E)}",
    f"  to refs inside corpus:             {int(E.ref_in_corpus.sum())}",
    f"unique refs outside corpus:          {len(todo)}",
    f"  metadata found:                    {len(meta)}",
    f"  with FoR codes:                    {has_for} ({has_for / max(len(meta), 1):.1%})",
    "",
    f"refs per paper  library: mean {lib_n.mean():.1f}, median {lib_n.median():.0f}, zero {int((lib_n == 0).sum())}/{len(lib_n)}",
    f"refs per paper  other:   mean {oth_n.mean():.1f}, median {oth_n.median():.0f}, zero {int((oth_n == 0).sum())}/{len(oth_n)}",
    "",
    "ref types:",
    pd.Series([p.get("type") for p in meta.values()]).value_counts().to_string(),
    "",
    "top FoR 2-digit divisions among refs:",
    "\n".join(f"  {n}: {c}" for n, c in top2.most_common(15)),
    "",
    "most cited refs by corpus (top 15):",
    "\n".join(f"  {indeg[i]:5d}  {i}  {title(i)}" for i in indeg.index[:15]),
]
(LOG / "s03_summary.txt").write_text("\n".join(lines))
print("\n".join(lines[:10]))
print("\nwritten: outputs/logs/s03_summary.txt")
