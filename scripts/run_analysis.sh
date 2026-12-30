#!/usr/bin/env bash
# Deterministic re-run of the whole analysis from the cached Dimensions data (no new API calls
# are needed: steps 1-4b only fetch what is not already cached under data/01_dimensions/).
# Usage, from the project root:   bash scripts/run_analysis.sh
set -euo pipefail
export PYTHONHASHSEED=0
cd "$(dirname "$0")/.."
mkdir -p outputs/logs
steps=(
  s01_match_corpus.py s01b_title_match.py s02_forward_citations.py s03_backward_references.py
  s03b_grants_datasets_v2.py s04_build_networks.py s04b_funder_names.py s05b_lib_affil_v2.py s05c_library_sense_check.py
  s06_communities.py s07_matching.py s08_confirmatory.py s08b_sensitivity.py s09_secondary.py
  s10_institutions.py s11_hypergraph_v2.py s12_ml.py s13_figures_tables_v2.py s13c_quotient_graphs_v3.py s14_t1_sense.py s15_figures_t1.py s16_predictability_figure.py s17_robustness_t1.py
)
for s in "${steps[@]}"; do
  echo "=== $s  $(date +%H:%M:%S)"
  python "scripts/$s" > "outputs/logs/run_${s%.py}.log" 2>&1 || { echo "FAILED: $s (see outputs/logs/run_${s%.py}.log)"; exit 1; }
done
cd outputs && zip -qr ../final_outputs.zip logs tables figures && cd ..
echo "done -> final_outputs.zip"
