#!/usr/bin/env bash
set -euo pipefail

KUBECTL="sudo k3s kubectl"
NS="mlops"
TEMPLATE="$(dirname "$0")/job-training.yaml"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ML_DIR="$(cd "$SCRIPT_DIR/../../ml" && pwd)"

DRY_RUN=false
LOCAL=false
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY_RUN=true ;;
    --local)   LOCAL=true ;;
  esac
done

CONFIGS=(
  "logreg_c01|logreg|--logreg-C|0.1"
  "logreg_c1|logreg|--logreg-C|1.0"
  "logreg_c10|logreg|--logreg-C|10.0"
  "rf_d10_l3|rf|--rf-max-depth|10|--rf-min-samples-leaf|3"
  "rf_d10_l5|rf|--rf-max-depth|10|--rf-min-samples-leaf|5"
  "rf_d15_l3|rf|--rf-max-depth|15|--rf-min-samples-leaf|3"
  "rf_d15_l5|rf|--rf-max-depth|15|--rf-min-samples-leaf|5"
)

run_one_local() {
  local cfg_name=$1; shift
  local model=$1; shift
  echo "===== $cfg_name ($model $*) ====="
  (cd "$ML_DIR" && \
    MLFLOW_TRACKING_URI="${MLFLOW_TRACKING_URI:-http://127.0.0.1:5050}" \
    python src/train.py --dataset churn --model "$model" \
      --seeds 42,123,2026 --split-seed 42 \
      --n-jobs 2 --experiment p4-churn-local "$@")
  echo "----- $cfg_name done -----"
}

run_one_cluster() {
  local cfg_name=$1; shift
  local model=$1; shift
  local job_name="mlops-grid-${cfg_name//_/-}"
  local args_json="[\"src/train.py\", \"--dataset\", \"churn\", \"--model\", \"$model\", \"--seeds\", \"42,123,2026\", \"--split-seed\", \"42\", \"--n-jobs\", \"2\", \"--experiment\", \"p4-churn\""
  for a in "$@"; do args_json+=", \"$a\""; done
  args_json+="]"
  echo "===== $job_name ====="
  $KUBECTL -n $NS delete job "$job_name" --ignore-not-found=true >/dev/null
  sed -e "s|__JOB_NAME__|$job_name|" -e "s|__ARGS__|$args_json|" "$TEMPLATE" \
    | $KUBECTL -n $NS apply -f -
  $KUBECTL -n $NS wait --for=condition=complete --timeout=900s "job/$job_name"
  echo "----- $job_name done -----"
}

for cfg in "${CONFIGS[@]}"; do
  IFS='|' read -ra parts <<< "$cfg"
  if $LOCAL; then
    run_one_local "${parts[@]}"
  elif $DRY_RUN; then
    echo "DRY-RUN: ${parts[@]}"
  else
    run_one_cluster "${parts[@]}"
  fi
done

echo "===== Grille complète ====="