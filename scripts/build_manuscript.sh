#!/usr/bin/env bash
# Copy all figures into manuscript/figs, compile, clean, report.
# Usage, from the project root:   bash scripts/build_manuscript.sh
cd "$(dirname "$0")/.."
export PYTHONHASHSEED=0
mkdir -p manuscript/figs
cp outputs/figures/fig*.pdf manuscript/figs/
cp outputs/tables/quotient_macros.tex manuscript/
echo "--- figure files:"
ls -la manuscript/figs/
cd manuscript
latexmk -C >/dev/null 2>&1
latexmk -pdf -interaction=nonstopmode main.tex >/dev/null 2>&1
echo "--- errors:"
grep -n -A2 "^!" main.log | head -20
echo "--- figure sizes seen by LaTeX:"
grep -E "^<figs/fig" main.log
echo "--- output:"
grep "Output written" main.log
latexmk -c >/dev/null 2>&1
