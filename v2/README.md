# Library-Related or Library-Authored? Bibliometric Visibility in FAIR Data Research

Moses Boudourides (Northwestern University), Leonidas Papachristopoulos (Ionian University),
Giannis Tsakonas (University of Patras). Draft, December 2026.

## Contents

| Path | What it is |
|---|---|
| `manuscript/main.tex`, `main.pdf` | manuscript source and compiled draft |
| `manuscript/refs.bib`, `refs_intro.bib` | bibliography |
| `manuscript/quotient_macros.tex` | weighted assortativity values used in figure captions (written by `s13c`) |
| `manuscript/figs/` | the seven figures of the manuscript |
| `scripts/` | the full pipeline, `s01`–`s17` |
| `data/t1_library_sense.csv` | sense of *library* for the 149 keyword-subset papers (Scopus EID, Dimensions ID, label) |
| `scripts/run_analysis.sh` | runs the pipeline in order |
| `scripts/build_manuscript.sh` | copies figures and macros into `manuscript/` and compiles it |

Figure files and figure numbers:

| File | Figure |
|---|---|
| `fig1a_quotient_community.pdf` | 1 |
| `fig1b_quotient_for.pdf` | 2 |
| `fig3_confirmatory_forest.pdf` | 3 |
| `fig4_secondary_forest.pdf` | 4 |
| `fig5a_quotient_country.pdf` | 5 |
| `fig5b_quotient_orgtype.pdf` | 6 |
| `fig6_predictability.pdf` | 7 |

## Pipeline

| Script | Step |
|---|---|
| `s01_match_corpus.py`, `s01b_title_match.py` | match the Scopus records to Dimensions by DOI, then by title |
| `s02_forward_citations.py` | citing publications and policy documents |
| `s03_backward_references.py` | reference lists and their metadata |
| `s03b_grants_datasets_v2.py`, `s04b_funder_names.py` | grants (amounts, funders) and datasets |
| `s04_build_networks.py` | citation graph, bibliographic coupling and co-citation graphs, hypergraph |
| `s05b_lib_affil_v2.py` | library-authored papers (T2) from author affiliations |
| `s05c_library_sense_check.py` | rule-based classification of the sense of *library* and its agreement with the reading-based one |
| `s06_communities.py` | Leiden communities |
| `s07_matching.py` | matched comparison papers |
| `s08_confirmatory.py`, `s08b_sensitivity.py` | brokerage and interdisciplinarity tests, sensitivity and equivalence |
| `s09_secondary.py` | citation, funding, diffusion and isolation models |
| `s10_institutions.py` | institution bibliographic coupling graph |
| `s11_hypergraph_v2.py` | organisation hyperedge prediction |
| `s12_ml.py` | prediction of library status from network position, SHAP |
| `s13_figures_tables_v2.py`, `s13c_quotient_graphs_v3.py` | tables and quotient graphs |
| `s14_t1_sense.py`, `s15_figures_t1.py` | tests and figures for library-related papers (T1) |
| `s16_predictability_figure.py` | predictability figure |
| `s17_robustness_t1.py` | isolation at 1, 2 and 3 shared references; models with the rule-based T1 |

## Running it

From the project root, with a folder layout `scripts/`, `data/00_input/`, `outputs/`, `manuscript/`:

```
bash scripts/run_analysis.sh
bash scripts/build_manuscript.sh
```

The pipeline needs, in `data/00_input/`, the Scopus export of Papachristopoulos et al. (2026)
(`full_dataset.csv`) and the classification of the keyword subset by the sense of *library*
(`t1_library_sense.csv`, copied from `v2/data/`), and a Dimensions API key in `dimensions_api_key.txt` at the project
root. The Scopus export and the raw Dimensions records are not in the repository: the export belongs to the source
study, and Dimensions records are subject to the Dimensions terms of use. Static network figures use Graphviz (`neato`). Python packages: see `requirements.txt`.
