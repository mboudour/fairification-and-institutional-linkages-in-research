"""Step 5c - Independent, rule-based classification of the sense of 'library' in the keyword subset K,
and its agreement with the reading-based classification (data/00_input/t1_library_sense.csv).

Each occurrence of librar* in title, abstract or author keywords is scored by the words within
WINDOW tokens of it against two fixed cue lists (institutional vs. collection/software senses).
A paper is 'institutional' if its institutional cues outnumber the other cues, 'non-institutional'
otherwise, and 'no substantive library mention' if librar* occurs only in the Scopus index keywords.
The cue lists were fixed before comparison with the reading-based labels and are not tuned.

Run from the project root:   python scripts/s05c_library_sense_check.py
Output: outputs/tables/s05c_library_sense_check.csv, outputs/logs/s05c_summary.txt
"""
import re
import sys
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data/00_input/full_dataset.csv"
LAB = ROOT / "data/00_input/t1_library_sense.csv"
TAB, LOG = ROOT / "outputs/tables", ROOT / "outputs/logs"
WINDOW = 6

INST = r"""librarian librarians librarianship academic university universities college national public
research school schools digital archive archives archival museum museums lam glam heritage cultural
service services staff liaison catalog catalogue cataloguing cataloging patron patrons users
consortium consortia liber arl lis information professional professionals science institution
institutional institutions repository repositories stewardship support""".split()
OTHER = r"""software code codes package packages python toolkit tool tools programming api apis function
functions module modules spectral spectra spectrum mass ms nmr compound compounds chemical chemicals
molecular molecule molecules gene genes genomic genome cdna sequence sequences sequencing plasmid crispr
peptide peptides protein proteins antibody antibodies clone clones strain strains variant variants
template templates image images sample samples model models component components reference
fragment fragments ligand ligands metabolite metabolites standard standards java javascript c++""".split()
INST, OTHER = set(INST), set(OTHER)
tok = lambda s: re.findall(r"[a-z+]+", str(s).lower())


def classify(row):
    text = " ".join(str(row.get(c, "")) for c in ("Title", "Abstract", "Author Keywords") if pd.notna(row.get(c)))
    t = tok(text)
    hits = [i for i, w in enumerate(t) if w.startswith("librar")]
    if not hits:
        return "no substantive library mention", 0, 0
    ni = no = 0
    for i in hits:
        ctx = t[max(0, i - WINDOW): i] + t[i + 1: i + 1 + WINDOW]
        ni += sum(w in INST for w in ctx)
        no += sum(w in OTHER for w in ctx)
    return ("institutional" if ni > no else "non-institutional"), ni, no


def kappa(a, b):
    cats = sorted(set(a) | set(b)); n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pe = sum((list(a).count(c) / n) * (list(b).count(c) / n) for c in cats)
    return (po - pe) / (1 - pe), po


if __name__ == "__main__":
    lab = pd.read_csv(LAB)
    src = pd.read_csv(SRC)
    D = lab[["EID", "dim_id", "sense"]].merge(src, on="EID", how="left")
    out = D.apply(classify, axis=1, result_type="expand")
    D["rule_sense"], D["cues_inst"], D["cues_other"] = out[0], out[1], out[2]
    k3, a3 = kappa(D.sense, D.rule_sense)
    sub = D[(D.sense != "no substantive library mention") & (D.rule_sense != "no substantive library mention")]
    k2, a2 = kappa(sub.sense, sub.rule_sense)
    TAB.mkdir(parents=True, exist_ok=True); LOG.mkdir(parents=True, exist_ok=True)
    D[["EID", "dim_id", "sense", "rule_sense", "cues_inst", "cues_other"]].to_csv(TAB / "s05c_library_sense_check.csv", index=False)
    lines = [f"papers: {len(D)}",
             f"three classes: agreement {a3:.3f}, Cohen's kappa {k3:.3f}",
             f"institutional vs non-institutional ({len(sub)} papers): agreement {a2:.3f}, kappa {k2:.3f}",
             "", "confusion (rows: reading, columns: rules)",
             pd.crosstab(D.sense, D.rule_sense).to_string()]
    (LOG / "s05c_summary.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
