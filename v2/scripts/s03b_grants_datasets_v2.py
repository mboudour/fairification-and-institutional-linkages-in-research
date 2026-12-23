"""Step 3b - Grants (with USD amounts, investigators, publication counts) and linked datasets.

Run from the project root:
    python scripts/s03b_grants_datasets.py

Outputs
    data/01_dimensions/s03b/grants_XXX.json, grantcount_XXX.json, datasets_XXX.json  (resumable)
    data/02_processed/grants.jsonl              raw grant records
    data/02_processed/grants.csv                one row per grant (flattened)
    data/02_processed/edges_pub_grant.csv       corpus_id -- grant_id
    data/02_processed/datasets.jsonl            datasets linked to corpus papers
    data/02_processed/edges_pub_dataset.csv     corpus_id -- dataset_id
    outputs/logs/s03b_summary.txt               (UPLOAD THIS)
"""
import json, time
from pathlib import Path
import pandas as pd
import dimcli

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/01_dimensions/s03b"
PROC = ROOT / "data/02_processed"
LOG = ROOT / "outputs/logs"
RAW.mkdir(parents=True, exist_ok=True)

key = (ROOT / "dimensions_api_key.txt").read_text().strip()
dimcli.login(key=key, endpoint="https://app.dimensions.ai/api/dsl/v2", verbose=False)
dsl = dimcli.Dsl(verbose=False)

corpus = pd.read_csv(PROC / "corpus.csv")
cset = set(corpus.dim_id.dropna())
lib_ids = set(corpus.loc[corpus.is_library == 1, "dim_id"].dropna())
cpubs = {}
for line in open(PROC / "pubs_dimensions.jsonl"):
    p = json.loads(line)
    if p["id"] in cset:
        cpubs[p["id"]] = p

def avail(source):
    return set(dsl.query(f"describe source {source}").json.get("fields", {}).keys())

def lst(b):
    return "[" + ", ".join(f'"{x}"' for x in b) + "]"

def run(q, iterative=False):
    for attempt in range(3):
        js = (dsl.query_iterative(q, limit=1000, pause=1.0, verbose=False) if iterative else dsl.query(q)).json
        if "errors" not in js:
            return js
        time.sleep(10 * (attempt + 1))
    return js

errors = []

# ================================================================ grants
EG = pd.DataFrame([(pid, g) for pid, p in cpubs.items() for g in (p.get("supporting_grant_ids") or [])],
                  columns=["corpus_id", "grant_id"]).drop_duplicates()
EG.to_csv(PROC / "edges_pub_grant.csv", index=False)
gids = sorted(set(EG.grant_id))
ga = avail("grants")
gfields = [f for f in ["id", "title", "funding_usd", "funding_eur", "funding_currency", "funding_amount",
                       "start_year", "start_date", "end_date", "active_year", "funders",
                       "funding_org_name", "funding_org_acronym", "funder_countries",
                       "research_orgs", "research_org_countries", "investigators", "researchers",
                       "category_for", "category_for_2020", "language"] if f in ga]
print(f"grants to fetch: {len(gids)} | fields: {gfields}")

B = 400
for k, b in enumerate([gids[i:i + B] for i in range(0, len(gids), B)], 1):
    out = RAW / f"grants_{k:03d}.json"
    if out.exists():
        continue
    js = run(f"search grants where id in {lst(b)} return grants[{'+'.join(gfields)}] limit 1000")
    if "errors" in js:
        errors.append(("grants", k, str(js["errors"])[:300])); continue
    out.write_text(json.dumps(js.get("grants", [])))
    print(f"grants batch {k}")
    time.sleep(0.5)

# number of publications (anywhere in Dimensions) per grant.
# 'supporting_grant_ids' is not a facet, so: pull publications[id+supporting_grant_ids]
# for groups of grants and count. Groups whose total exceeds CAP are split; a single
# grant above CAP is counted with a limit-1 query (total_count only).
CAP = 40000

def total(q):
    js = run(q + " return publications[id] limit 1")
    return js.get("_stats", {}).get("total_count", 0) if "errors" not in js else None

def count_group(b):
    tc = total(f"search publications where supporting_grant_ids in {lst(b)}")
    if tc is None:
        return None
    if tc > CAP and len(b) > 1:
        h = len(b) // 2
        a, c = count_group(b[:h]), count_group(b[h:])
        return None if a is None or c is None else {**a, **c}
    if tc > CAP:  # single very large grant
        return {b[0]: tc}
    js = run(f"search publications where supporting_grant_ids in {lst(b)} "
             f"return publications[id+supporting_grant_ids]", iterative=True)
    if "errors" in js:
        return None
    want, counts = set(b), {g: 0 for g in b}
    for p in js.get("publications", []):
        for g in p.get("supporting_grant_ids") or []:
            if g in want:
                counts[g] += 1
    return counts

B = 25
groups = [gids[i:i + B] for i in range(0, len(gids), B)]
for k, b in enumerate(groups, 1):
    out = RAW / f"grantpubs_{k:03d}.json"
    if out.exists():
        continue
    counts = count_group(b)
    if counts is None:
        errors.append(("grantpubs", k, "query error")); continue
    out.write_text(json.dumps(counts))
    print(f"grant-pub-count group {k}/{len(groups)}")

grants = {}
for f in sorted(RAW.glob("grants_*.json")):
    for g in json.loads(f.read_text()):
        grants[g["id"]] = g
npubs = {}
for f in sorted(RAW.glob("grantpubs_*.json")):
    npubs.update(json.loads(f.read_text()))
with open(PROC / "grants.jsonl", "w") as fh:
    for g in grants.values():
        fh.write(json.dumps(g) + "\n")

def first_name(v, key="name"):
    if isinstance(v, list) and v:
        v = v[0]
    return v.get(key) if isinstance(v, dict) else v

invfield = "investigators" if "investigators" in gfields else ("researchers" if "researchers" in gfields else None)
rows = []
for gid in gids:
    g = grants.get(gid, {})
    inv = g.get(invfield) or [] if invfield else []
    rows.append(dict(
        grant_id=gid, found=int(gid in grants),
        funding_usd=g.get("funding_usd"), funding_currency=g.get("funding_currency"),
        start_year=g.get("start_year"), end_date=g.get("end_date"),
        funder=first_name(g.get("funders")),
        funder_country=first_name(g.get("funder_org_countries") or g.get("funder_countries")),
        n_investigators=len(inv),
        investigator_ids="|".join(str(i.get("id") or i.get("researcher_id") or "") for i in inv if isinstance(i, dict)),
        n_pubs_dimensions=npubs.get(gid),
        n_pubs_in_corpus=int((EG.grant_id == gid).sum()),
    ))
G = pd.DataFrame(rows)
G.to_csv(PROC / "grants.csv", index=False)

# ================================================================ datasets
da = avail("datasets")
link = next((f for f in ["associated_publication_id", "publication_ids", "associated_publication"] if f in da), None)
dfields = [f for f in ["id", "doi", "title", "year", "date_created", "repository_id", "license",
                       "associated_publication_id", "publication_ids", "category_for", "category_for_2020"]
           if f in da]
print(f"datasets link field: {link} | fields: {dfields}")
cids = sorted(cset)
if link:
    filt = "associated_publication.id" if link == "associated_publication" else link
    for k, b in enumerate([cids[i:i + 200] for i in range(0, len(cids), 200)], 1):
        out = RAW / f"datasets_{k:03d}.json"
        if out.exists():
            continue
        js = run(f"search datasets where {filt} in {lst(b)} return datasets[{'+'.join(dfields)}]", iterative=True)
        if "errors" in js:
            errors.append(("datasets", k, str(js["errors"])[:300])); continue
        out.write_text(json.dumps(js.get("datasets", [])))
        time.sleep(0.5)
ds = {}
for f in sorted(RAW.glob("datasets_*.json")):
    for d in json.loads(f.read_text()):
        ds[d["id"]] = d
with open(PROC / "datasets.jsonl", "w") as fh:
    for d in ds.values():
        fh.write(json.dumps(d) + "\n")
ED = []
for d in ds.values():
    pubs = d.get("publication_ids") or []
    if d.get("associated_publication_id"):
        pubs = pubs + [d["associated_publication_id"]]
    if isinstance(d.get("associated_publication"), dict):
        pubs = pubs + [d["associated_publication"].get("id")]
    for p in set(pubs):
        if p in cset:
            ED.append((p, d["id"]))
ED = pd.DataFrame(ED, columns=["corpus_id", "dataset_id"]).drop_duplicates()
ED.to_csv(PROC / "edges_pub_dataset.csv", index=False)

# ================================================================ summary
nl, no = len(lib_ids), len(cset - lib_ids)
gl = EG[EG.corpus_id.isin(lib_ids)].corpus_id.nunique()
go = EG[~EG.corpus_id.isin(lib_ids)].corpus_id.nunique()
usd = G.funding_usd.notna()
dl = ED[ED.corpus_id.isin(lib_ids)].corpus_id.nunique()
do = ED[~ED.corpus_id.isin(lib_ids)].corpus_id.nunique()
lines = [
    f"errors: {errors}",
    "",
    "GRANTS",
    f"  pub-grant links:                 {len(EG)}",
    f"  distinct grants:                 {len(gids)} | records found {int(G.found.sum())}",
    f"  with funding_usd:                {int(usd.sum())} ({usd.mean():.1%})",
    f"  with start_year:                 {int(G.start_year.notna().sum())}",
    f"  investigator field:              {invfield} | grants with >=1 investigator: {int((G.n_investigators > 0).sum())}",
    f"  publication count obtained:      {int(G.n_pubs_dimensions.notna().sum())}",
    f"  n_pubs_dimensions  median {G.n_pubs_dimensions.median()} | mean {G.n_pubs_dimensions.mean():.1f} | max {G.n_pubs_dimensions.max()}",
    f"  funding_usd (USD)  median {G.funding_usd.median():,.0f} | mean {G.funding_usd.mean():,.0f} | max {G.funding_usd.max():,.0f}",
    f"  funded papers  library {gl}/{nl} ({gl/nl:.1%}) | other {go}/{no} ({go/no:.1%})",
    "",
    "  top funders:",
    G.funder.value_counts().head(15).to_string(),
    "",
    "  top funder countries:",
    G.funder_country.value_counts().head(10).to_string(),
    "",
    "DATASETS",
    f"  link field used:                 {link}",
    f"  datasets linked to corpus:       {len(ds)} | links {len(ED)}",
    f"  papers with >=1 dataset  library {dl}/{nl} ({dl/nl:.1%}) | other {do}/{no} ({do/no:.1%})",
    "  top repositories:",
    pd.Series([d.get("repository_id") for d in ds.values()]).value_counts().head(10).to_string(),
]
(LOG / "s03b_summary.txt").write_text("\n".join(lines))
print("\n".join(lines[:12]))
print("\nwritten: outputs/logs/s03b_summary.txt")
