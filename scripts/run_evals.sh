#!/usr/bin/env bash
# Re-run the car evaluation in Docker. Paid: it asks you to type "yes".
#
#   scripts/run_evals.sh [--runs N] [--out DIR] [--cases DIR] [--policies DIR] [--only CASE_ID]...
#
# Reads ANTHROPIC_EXTRACT_MODEL / ANTHROPIC_DECISION_MODEL from your shell if set,
# otherwise the container uses the values in .env. Reports land in ./reports on your machine.
set -euo pipefail
cd "$(dirname "$0")/.."

runs=1
out="reports/docker-$(date +%Y%m%d-%H%M%S)"
cases="evals/car/cases"
policies="evals/car/policies"
only=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --runs) runs="$2"; shift 2 ;;
    --out) out="$2"; shift 2 ;;
    --cases) cases="$2"; shift 2 ;;
    --policies) policies="$2"; shift 2 ;;
    --only) only+=(--only "$2"); shift 2 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

docker compose up -d --build api

env_args=()
for name in ANTHROPIC_EXTRACT_MODEL ANTHROPIC_DECISION_MODEL; do
  [[ -n "${!name:-}" ]] && env_args+=(-e "$name=${!name}")
done

docker compose exec ${env_args[@]+"${env_args[@]}"} api claim-eval \
  --cases "$cases" --policies "$policies" --runs "$runs" --out "$out" ${only[@]+"${only[@]}"}
