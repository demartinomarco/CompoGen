#!/usr/bin/env bash
# Level 1 (~1 min, CPU, no models, no API keys): recompute every table, figure and number of the
# paper from the raw outputs shipped in backend/results.tar.gz, and check them against the shipped ones.
#
#   1. calibration.ipynb       raw calibration judgements/scores -> thresholds, TPR/FPR, F1 (results/evaluation)
#   2. icsa2027_analysis.py    flat evaluation CSVs + calibration -> RQ tables and figures (results/icsa2027)
#   3. icsa2027_human_evaluation.py  survey export -> human-evaluation tables (results/icsa2027)
#   4. compare_results.py      recomputed vs shipped outputs (numeric tolerance 1e-6)
# The text-complexity measures (results/data_analysis, from notebooks/data_analysis.ipynb) are used as shipped.
#
# Usage: reproduce_analysis.sh [WORKDIR]   (default: $COMPOGEN_WORK_DIR/level1)
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
WORK="${1:-$COMPOGEN_WORK_DIR/level1}"

log "Extracting backend/results.tar.gz into $WORK"
rm -rf "$WORK" && mkdir -p "$WORK/notebooks" "$WORK/expected"
tar xzf "$BACKEND_DIR/results.tar.gz" -C "$WORK"
ln -s "$BACKEND_DIR/resources" "$WORK/resources"
# keep the shipped outputs aside, so everything below is recomputed
mv "$WORK/results/icsa2027" "$WORK/expected/icsa2027"
mkdir -p "$WORK/expected/evaluation"
mv "$WORK"/results/evaluation/*.csv "$WORK/expected/evaluation/"

for notebook in calibration.ipynb icsa2027_analysis.py icsa2027_human_evaluation.py; do
  log "Running $notebook"
  cp "$BACKEND_DIR/notebooks/$notebook" "$WORK/notebooks/"
  "$PYTHON" "$SCRIPTS_DIR/run_notebook.py" "$WORK/notebooks/$notebook" > "$WORK/${notebook%.*}.log" 2>&1 \
    || { tail -20 "$WORK/${notebook%.*}.log"; echo "FAILED: see $WORK/${notebook%.*}.log"; exit 1; }
  tail -1 "$WORK/${notebook%.*}.log"
done

status=0
for part in evaluation icsa2027; do
  log "Comparing results/$part with the shipped files"
  "$PYTHON" "$SCRIPTS_DIR/compare_results.py" "$WORK/expected/$part" "$WORK/results/$part" || status=1
done
log "Recomputed outputs: $WORK/results/icsa2027 (tables .csv, figures .pdf, summary.json)"
[[ $status -eq 0 ]] && echo "Level 1: all recomputed outputs match the shipped ones." \
                    || echo "Level 1: some outputs differ (see above)."
exit $status
