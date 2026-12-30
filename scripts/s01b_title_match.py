"""Step 1b - Title-based fallback match for records not matched by DOI.

Run from the project root:
    python scripts/s01b_title_match.py

Strategy: search Dimensions title_only with the punctuation-stripped title, restrict to
Scopus year +/- 1, accept the best hit only if normalised-title similarity >= 0.93.

Outputs
    data/01_dimensions/s01b_title/rec_<EID>.json   raw responses (resumable)
    data/02_processed/corpus.csv                   updated in place (+ match_method, title_sim)
    data/02_processed/pubs_dimensions.jsonl        title matches appended
    outputs/logs/s01b_summary.txt                  (UPLOAD THIS)
"""
import json, re, time, unicodedata
from difflib import SequenceMatcher
from pathlib import Path
import pandas as pd
import dimcli

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/01_dimensions/s01b_title"
PROC = ROOT / "data/02_processed"
LOG = ROOT / "outputs/logs"
RAW.mkdir(parents=True, exist_ok=True)
THRESH = 0.93

key = (ROOT / "dimensions_api_key.txt").read_text().strip()
dimcli.login(key=key, endpoint="https://app.dimensions.ai/api/dsl/v2", verbose=False)
dsl = dimcli.Dsl(verbose=False)

corpus = pd.read_csv(PROC / "corpus.csv")
if "match_method" not in corpus:
    corpus["match_method"] = corpus["dim_id"].notna().map({True: "doi", False: None})
    corpus["title_sim"] = None

# same return fields as step 1
fields = ["id", "doi", "pmid", "title", "year", "date", "type", "document_type", "journal",
          "publisher", "authors", "authors_count", "research_orgs", "research_org_countries",
          "category_for", "category_for_2020", "category_sdg", "concepts_scores", "reference_ids",
          "times_cited", "recent_citations", "field_citation_ratio", "relative_citation_ratio",
          "supporting_grant_ids", "funders", "funder_countries", "open_access", "altmetric",
          "clinical_trial_ids"]
ret = "+".join(fields)

def norm(t):
    t = unicodedata.normalize("NFKD", str(t)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", t)).strip()

todo = corpus[corpus["dim_id"].isna() & corpus["Title"].notna()]
print("records to title-match:", len(todo))

for i, r in todo.iterrows():
    out = RAW / f"rec_{r.EID}.json"
    if out.exists():
        continue
    words = norm(r.Title).split()[:25]          # long titles: first 25 words suffice
    if len(words) < 3:
        out.write_text(json.dumps({"publications": [], "skipped": "short title"}))
        continue
    y = int(r.Year)
    qs = (f'search publications in title_only for "{" ".join(words)}" '
          f'where year in [{y-1}:{y+1}] return publications[{ret}] limit 5')
    for attempt in range(3):
        js = dsl.query(qs).json
        if "errors" not in js:
            break
        time.sleep(5 * (attempt + 1))
    out.write_text(json.dumps(js))
    time.sleep(0.3)

existing = set(corpus["dim_id"].dropna())
new_pubs = []
for i, r in todo.iterrows():
    f = RAW / f"rec_{r.EID}.json"
    if not f.exists():
        continue
    js = json.loads(f.read_text())
    if "errors" in js:
        continue
    t0 = norm(r.Title)
    best, bs = None, 0.0
    for p in js.get("publications", []):
        s = SequenceMatcher(None, t0, norm(p.get("title", ""))).ratio()
        if s > bs:
            best, bs = p, s
    corpus.at[i, "title_sim"] = round(bs, 3) if best else None
    if best and bs >= THRESH:
        p = best
        corpus.at[i, "dim_id"] = p["id"]
        corpus.at[i, "match_method"] = "title"
        corpus.at[i, "dim_year"] = p.get("year")
        corpus.at[i, "dim_type"] = p.get("type")
        corpus.at[i, "times_cited"] = p.get("times_cited")
        corpus.at[i, "n_refs"] = len(p.get("reference_ids") or [])
        corpus.at[i, "n_grants"] = len(p.get("supporting_grant_ids") or [])
        cats = p.get("category_for_2020") or p.get("category_for") or []
        corpus.at[i, "for_codes"] = "|".join(c.get("name", "") for c in cats)
        if p["id"] not in existing:
            new_pubs.append(p)
            existing.add(p["id"])

with open(PROC / "pubs_dimensions.jsonl", "a") as fh:
    for p in new_pubs:
        fh.write(json.dumps(p) + "\n")
corpus.to_csv(PROC / "corpus.csv", index=False)

# ---------------------------------------------------------------- summary
m = corpus["dim_id"].notna()
L = corpus.is_library == 1
tm = corpus.match_method == "title"
near = corpus[(corpus.match_method != "title") & corpus.dim_id.isna() & (corpus.title_sim.astype(float) >= 0.80)]
lines = [
    f"title-matched (sim >= {THRESH}): all {tm.sum()} | library {(tm & L).sum()}",
    f"matched total now:            all {m.sum()} of {len(corpus)} | library {(m & L).sum()} of {L.sum()}",
    f"still unmatched:              all {(~m).sum()} | library {(~m & L).sum()}",
    f"distinct dim_ids in corpus:   {corpus.dim_id.nunique()}",
    "",
    "title-matched examples (Scopus title | sim):",
    corpus.loc[tm, ["Title", "title_sim", "is_library"]].head(15).to_string(),
    "",
    "near misses 0.80-0.93 (not accepted):",
    near[["Title", "title_sim", "is_library"]].head(15).to_string(),
    "",
    "still unmatched library records:",
    corpus.loc[~m & L, ["Title", "Year", "Document Type"]].to_string(),
]
(LOG / "s01b_summary.txt").write_text("\n".join(lines))
print("\n".join(lines[:4]))
print("\nwritten: outputs/logs/s01b_summary.txt")
