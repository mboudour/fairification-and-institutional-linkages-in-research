"""Step 2 - Forward citations: publications and policy documents that cite the corpus.

Run from the project root:
    python scripts/s02_forward_citations.py

Outputs
    data/01_dimensions/s02_citing/pub_batch_XXX.json     reduced raw responses (resumable)
    data/01_dimensions/s02_citing/pol_batch_XXX.json
    data/02_processed/citing_pubs.jsonl                  unique citing publications (metadata)
    data/02_processed/edges_pub_cites_corpus.csv         citing_id -> cited_id (cited in corpus)
    data/02_processed/policy_docs.jsonl                  unique citing policy documents
    data/02_processed/edges_policy_cites_corpus.csv      policy_id -> cited_id
    outputs/logs/s02_summary.txt                         (UPLOAD THIS)
"""
import json, time
from pathlib import Path
import pandas as pd
import dimcli

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/01_dimensions/s02_citing"
PROC = ROOT / "data/02_processed"
LOG = ROOT / "outputs/logs"
RAW.mkdir(parents=True, exist_ok=True)
BATCH = 100

key = (ROOT / "dimensions_api_key.txt").read_text().strip()
dimcli.login(key=key, endpoint="https://app.dimensions.ai/api/dsl/v2", verbose=False)
dsl = dimcli.Dsl(verbose=False)

corpus = pd.read_csv(PROC / "corpus.csv")
lib_ids = set(corpus.loc[corpus.is_library == 1, "dim_id"].dropna())
cids = sorted(set(corpus["dim_id"].dropna()))
cset = set(cids)
batches = [cids[i:i + BATCH] for i in range(0, len(cids), BATCH)]
print(f"corpus ids {len(cids)} | library {len(lib_ids)} | batches {len(batches)}")

def fields_for(source, desired):
    avail = set(dsl.query(f"describe source {source}").json.get("fields", {}).keys())
    return [f for f in desired if f in avail]

pub_fields = fields_for("publications", [
    "id", "doi", "title", "year", "date", "type", "document_type", "journal", "authors_count",
    "research_orgs", "research_org_countries", "category_for", "category_for_2020",
    "times_cited", "supporting_grant_ids", "reference_ids"])
pol_fields = fields_for("policy_documents", [
    "id", "title", "year", "date_inserted", "publisher_org", "publisher_org_country",
    "publisher_org_city", "category_for", "category_for_2020", "category_sdg",
    "publication_ids", "linkout"])
print("pub fields:", pub_fields)
print("policy fields:", pol_fields)

def ids_list(b):
    return "[" + ", ".join(f'"{x}"' for x in b) + "]"

def run_iter(q):
    for attempt in range(3):
        res = dsl.query_iterative(q, limit=1000, pause=1.0, verbose=False)
        js = res.json
        if "errors" not in js:
            return js
        time.sleep(10 * (attempt + 1))
    return js

errors = []
for k, b in enumerate(batches, 1):
    # --- citing publications
    out = RAW / f"pub_batch_{k:03d}.json"
    if not out.exists():
        js = run_iter(f"search publications where reference_ids in {ids_list(b)} "
                      f"return publications[{'+'.join(pub_fields)}]")
        if "errors" in js:
            errors.append(("pub", k, str(js["errors"])[:300]))
        else:
            recs = js.get("publications", [])
            for p in recs:   # keep only the references that point into the corpus
                refs = p.pop("reference_ids", None) or []
                p["cited_corpus_ids"] = [r for r in refs if r in cset]
                p["n_refs_total"] = len(refs)
            out.write_text(json.dumps(recs))
            print(f"pub batch {k}/{len(batches)}: {len(recs)}")
    # --- citing policy documents
    out = RAW / f"pol_batch_{k:03d}.json"
    if not out.exists():
        js = run_iter(f"search policy_documents where publication_ids in {ids_list(b)} "
                      f"return policy_documents[{'+'.join(pol_fields)}]")
        if "errors" in js:
            errors.append(("pol", k, str(js["errors"])[:300]))
        else:
            recs = js.get("policy_documents", [])
            for p in recs:
                p["cited_corpus_ids"] = [r for r in (p.pop("publication_ids", None) or []) if r in cset]
            out.write_text(json.dumps(recs))
            print(f"policy batch {k}/{len(batches)}: {len(recs)}")

# ---------------------------------------------------------------- merge
def merge(prefix):
    recs = {}
    for f in sorted(RAW.glob(f"{prefix}_batch_*.json")):
        for p in json.loads(f.read_text()):
            if p["id"] in recs:
                recs[p["id"]]["cited_corpus_ids"] = sorted(set(recs[p["id"]]["cited_corpus_ids"]) | set(p["cited_corpus_ids"]))
            else:
                recs[p["id"]] = p
    return recs

pubs = merge("pub")
pols = merge("pol")
for name, recs in (("citing_pubs.jsonl", pubs), ("policy_docs.jsonl", pols)):
    with open(PROC / name, "w") as fh:
        for p in recs.values():
            fh.write(json.dumps(p) + "\n")

E = pd.DataFrame([(p["id"], c, p.get("year")) for p in pubs.values() for c in p["cited_corpus_ids"]],
                 columns=["citing_id", "cited_id", "citing_year"])
E["citing_in_corpus"] = E.citing_id.isin(cset).astype(int)
E.to_csv(PROC / "edges_pub_cites_corpus.csv", index=False)
EP = pd.DataFrame([(p["id"], c, p.get("year")) for p in pols.values() for c in p["cited_corpus_ids"]],
                  columns=["policy_id", "cited_id", "policy_year"])
EP.to_csv(PROC / "edges_policy_cites_corpus.csv", index=False)

# ---------------------------------------------------------------- summary
c = corpus.dropna(subset=["dim_id"]).drop_duplicates("dim_id").set_index("dim_id")
indeg = E.groupby("cited_id").size()
pdeg = EP.groupby("cited_id").size() if len(EP) else pd.Series(dtype=int)
c["cit_fetched"] = indeg.reindex(c.index).fillna(0)
c["pol_cit"] = pdeg.reindex(c.index).fillna(0)
L = c.is_library == 1

def grp(col):
    return (f"{col:12} lib: mean {c.loc[L, col].mean():.2f}, >=1: {(c.loc[L, col] > 0).sum()}/{L.sum()} | "
            f"other: mean {c.loc[~L, col].mean():.2f}, >=1: {(c.loc[~L, col] > 0).sum()}/{(~L).sum()}")

lines = [
    f"errors: {errors}",
    "",
    f"citing publications (unique):        {len(pubs)}",
    f"  of which inside corpus:            {sum(1 for i in pubs if i in cset)}",
    f"citation edges to corpus:            {len(E)}",
    f"  internal (corpus -> corpus):       {int(E.citing_in_corpus.sum())}",
    f"  sum of times_cited (step 1):       {int(c.times_cited.fillna(0).sum())}  (should be close to edges)",
    f"edges citing a library paper:        {int(E.cited_id.isin(lib_ids).sum())}",
    "",
    f"policy documents (unique):           {len(pols)}",
    f"policy citation edges:               {len(EP)}",
    f"policy edges to library papers:      {int(EP.cited_id.isin(lib_ids).sum()) if len(EP) else 0}",
    "",
    grp("cit_fetched"),
    grp("pol_cit"),
    "",
    "citing publication types:",
    pd.Series([p.get("type") for p in pubs.values()]).value_counts().to_string(),
    "",
    "citing year distribution:",
    pd.Series([p.get("year") for p in pubs.values()]).value_counts().sort_index().to_string(),
    "",
    "policy publisher countries (top 15):",
    pd.Series([p.get("publisher_org_country", {}).get("name") if isinstance(p.get("publisher_org_country"), dict)
               else str(p.get("publisher_org_country")) for p in pols.values()]).value_counts().head(15).to_string(),
]
(LOG / "s02_summary.txt").write_text("\n".join(lines))
print("\n".join(lines[:15]))
print("\nwritten: outputs/logs/s02_summary.txt")
