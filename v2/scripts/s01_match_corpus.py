"""Step 1 - Match the 2,789-record Scopus corpus to Dimensions by DOI.

Run from the project root:
    python scripts/s01_match_corpus.py

Outputs
    data/01_dimensions/s01_pubs/batch_XXX.json   raw API responses (resumable)
    data/02_processed/corpus.csv                 one row per Scopus record + Dimensions id + flags
    data/02_processed/pubs_dimensions.jsonl      full Dimensions record per matched paper
    outputs/logs/s01_summary.txt                 coverage summary  (UPLOAD THIS)
"""
import json, time, sys
from pathlib import Path
import pandas as pd
import dimcli

ROOT = Path(__file__).resolve().parents[1]
IN = ROOT / "data/00_input"
RAW = ROOT / "data/01_dimensions/s01_pubs"
PROC = ROOT / "data/02_processed"
LOG = ROOT / "outputs/logs"
for d in (RAW, PROC, LOG):
    d.mkdir(parents=True, exist_ok=True)

BATCH = 100  # DOIs per query

# ---------------------------------------------------------------- login
key = (ROOT / "dimensions_api_key.txt").read_text().strip()
dimcli.login(key=key, endpoint="https://app.dimensions.ai/api/dsl/v2", verbose=False)
dsl = dimcli.Dsl(verbose=False)

# ---------------------------------------------------------------- corpus
full = pd.read_csv(IN / "full_dataset.csv")
lib = pd.read_csv(IN / "libraries_dataset.csv")
full["is_library"] = full["EID"].isin(set(lib["EID"])).astype(int)
full["doi_norm"] = full["DOI"].str.strip().str.lower()
print(f"corpus {len(full)} | library {full.is_library.sum()} | with DOI {full.doi_norm.notna().sum()}")

# ---------------------------------------------------------------- fields
desired = [
    "id", "doi", "pmid", "title", "year", "date", "type", "document_type",
    "journal", "publisher", "authors", "authors_count", "research_orgs",
    "research_org_countries", "category_for", "category_for_2020", "category_sdg",
    "concepts_scores", "reference_ids", "times_cited", "recent_citations",
    "field_citation_ratio", "relative_citation_ratio", "supporting_grant_ids",
    "funders", "funder_countries", "open_access", "altmetric", "clinical_trial_ids",
]
avail = set(dsl.query("describe source publications").json.get("fields", {}).keys())
fields = [f for f in desired if f in avail]
missing_fields = [f for f in desired if f not in avail]
print("fields used:", len(fields), "| not available:", missing_fields)
ret = "+".join(fields)

# ---------------------------------------------------------------- query
def q(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'

dois = sorted(set(full["doi_norm"].dropna()))
batches = [dois[i:i + BATCH] for i in range(0, len(dois), BATCH)]
errors = []
for k, b in enumerate(batches, 1):
    out = RAW / f"batch_{k:03d}.json"
    if out.exists():
        continue
    variants = sorted(set(b) | {x.upper() for x in b})
    dsl_q = (f"search publications where doi in [{', '.join(q(x) for x in variants)}] "
             f"return publications[{ret}] limit 1000")
    for attempt in range(3):
        res = dsl.query(dsl_q)
        js = res.json
        if "errors" not in js:
            break
        time.sleep(5 * (attempt + 1))
    if "errors" in js:
        errors.append((k, str(js["errors"])[:300]))
        print(f"batch {k}: ERROR")
        continue
    out.write_text(json.dumps(js))
    print(f"batch {k}/{len(batches)}: {len(js.get('publications', []))} records")
    time.sleep(1)

# ---------------------------------------------------------------- flatten
pubs = {}
for f in sorted(RAW.glob("batch_*.json")):
    for p in json.loads(f.read_text()).get("publications", []):
        d = (p.get("doi") or "").lower()
        if d:
            pubs.setdefault(d, []).append(p)

multi = {d: v for d, v in pubs.items() if len(v) > 1}
best = {d: v[0] for d, v in pubs.items()}

with open(PROC / "pubs_dimensions.jsonl", "w") as fh:
    for p in best.values():
        fh.write(json.dumps(p) + "\n")

def g(d, key, fn=lambda x: x):
    p = best.get(d) if isinstance(d, str) else None
    return fn(p.get(key)) if p and p.get(key) is not None else None

full["dim_id"] = full["doi_norm"].map(lambda d: g(d, "id"))
full["dim_year"] = full["doi_norm"].map(lambda d: g(d, "year"))
full["dim_type"] = full["doi_norm"].map(lambda d: g(d, "type"))
full["times_cited"] = full["doi_norm"].map(lambda d: g(d, "times_cited"))
full["n_refs"] = full["doi_norm"].map(lambda d: g(d, "reference_ids", len))
full["n_grants"] = full["doi_norm"].map(lambda d: g(d, "supporting_grant_ids", len))
full["for_codes"] = full["doi_norm"].map(lambda d: g(d, "category_for_2020" if "category_for_2020" in fields else "category_for",
                                              lambda v: "|".join(x.get("name", "") for x in v)))
full["dup_doi_scopus"] = full["doi_norm"].duplicated(keep=False) & full["doi_norm"].notna()
keep = ["EID", "DOI", "doi_norm", "Title", "Year", "Source title", "Document Type", "Cited by",
        "is_library", "dim_id", "dim_year", "dim_type", "times_cited", "n_refs", "n_grants",
        "for_codes", "dup_doi_scopus"]
full[keep].to_csv(PROC / "corpus.csv", index=False)

# ---------------------------------------------------------------- summary
m = full["dim_id"].notna()
lines = [
    f"fields used: {fields}",
    f"fields not available: {missing_fields}",
    f"query errors: {errors}",
    "",
    f"{'':22}{'all':>8}{'library':>9}{'other':>8}",
]
def row(name, mask):
    return f"{name:22}{mask.sum():>8}{(mask & (full.is_library == 1)).sum():>9}{(mask & (full.is_library == 0)).sum():>8}"
lines += [
    row("records", pd.Series(True, index=full.index)),
    row("with DOI", full.doi_norm.notna()),
    row("matched in Dimensions", m),
    row("unmatched (has DOI)", full.doi_norm.notna() & ~m),
    row("no DOI", full.doi_norm.isna()),
    "",
    f"DOIs with >1 Dimensions record: {len(multi)}",
    f"duplicate DOIs in Scopus file: {int(full.dup_doi_scopus.sum())} rows",
    "",
    "matched records:",
    f"  total references (reference_ids): {int(full.loc[m,'n_refs'].fillna(0).sum())}",
    f"  total times_cited:                {int(full.loc[m,'times_cited'].fillna(0).sum())}",
    f"  papers with >=1 grant:            {int((full.loc[m,'n_grants'].fillna(0) > 0).sum())}",
    f"  distinct grant ids:               {len({g for p in best.values() for g in (p.get('supporting_grant_ids') or [])})}",
    f"  papers with 0 references:         {int((full.loc[m,'n_refs'].fillna(0) == 0).sum())}",
    "",
    "dimensions type counts (matched):",
    full.loc[m, "dim_type"].value_counts().to_string(),
    "",
    "year x library (matched):",
    pd.crosstab(full.loc[m, "dim_year"], full.loc[m, "is_library"]).to_string(),
    "",
    "unmatched with DOI (first 25):",
    full.loc[full.doi_norm.notna() & ~m, ["DOI", "Document Type", "Year"]].head(25).to_string(),
]
(LOG / "s01_summary.txt").write_text("\n".join(lines))
print("\n".join(lines[:15]))
print("\nwritten: outputs/logs/s01_summary.txt")
