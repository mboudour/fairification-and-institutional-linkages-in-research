"""Step 4b - Re-fetch funder names for grants and merge into grants_clean.csv.

Run from the project root:
    python scripts/s04b_funder_names.py
Output: updates data/02_processed/grants_clean.csv ; prints a short report (paste it).
"""
import json, time
from pathlib import Path
import pandas as pd
import dimcli

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data/02_processed"
OUT = ROOT / "data/01_dimensions/s04b_funders"
OUT.mkdir(parents=True, exist_ok=True)

# what did the stored grant records contain?
g0 = json.loads(next(open(PROC / "grants.jsonl")))
print("keys in stored grant records:", sorted(g0.keys()))

key = (ROOT / "dimensions_api_key.txt").read_text().strip()
dimcli.login(key=key, endpoint="https://app.dimensions.ai/api/dsl/v2", verbose=False)
dsl = dimcli.Dsl(verbose=False)

G = pd.read_csv(PROC / "grants_clean.csv")
gids = list(G.grant_id)
for k in range(0, len(gids), 400):
    out = OUT / f"batch_{k // 400 + 1:03d}.json"
    if out.exists():
        continue
    b = gids[k:k + 400]
    q = ("search grants where id in [" + ", ".join(f'"{x}"' for x in b) + "] "
         "return grants[id+funding_org_name+funding_org_acronym+funders+funder_countries] limit 1000")
    js = dsl.query(q).json
    if "errors" in js:
        print("ERROR:", str(js["errors"])[:400]); break
    out.write_text(json.dumps(js.get("grants", [])))
    time.sleep(1)

rec = {}
for f in sorted(OUT.glob("batch_*.json")):
    for g in json.loads(f.read_text()):
        rec[g["id"]] = g

def name(g):
    if g.get("funding_org_name"):
        return g["funding_org_name"]
    f = g.get("funders") or []
    return f[0].get("name") if f and isinstance(f[0], dict) else None

def acr(g):
    if g.get("funding_org_acronym"):
        return g["funding_org_acronym"]
    f = g.get("funders") or []
    return f[0].get("acronym") if f and isinstance(f[0], dict) else None

G["funder"] = G.grant_id.map(lambda i: name(rec.get(i, {})))
G["funder_acronym"] = G.grant_id.map(lambda i: acr(rec.get(i, {})))
G.to_csv(PROC / "grants_clean.csv", index=False)

print("example record:", json.dumps(next(iter(rec.values())))[:400])
print(f"funder names found: {G.funder.notna().sum()}/{len(G)}")
print(G.funder.value_counts().head(12).to_string())
print("\nprogramme-level grants:")
print(G.loc[G.programme_flag == 1, ["grant_id", "funder", "funder_acronym", "funding_usd"]].to_string())
