#!/usr/bin/env bash
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IPROVER_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
DEFAULT_TPTP="$IPROVER_DIR/nextjs-app/TPTP-v9.2.1/TPTP-v9.2.1"

TPTP_ROOT="${TPTP_ROOT:-$DEFAULT_TPTP}"
TIMEOUT="${TIMEOUT:-30}"
LIMIT="${LIMIT:-20}"
CORES="${CORES:-24}"
JOBS="${JOBS:-1}"
DOMAIN="${DOMAIN:-}"
MODE="${MODE:-multi}"
OUT_DIR="${OUT_DIR:-$IPROVER_DIR/experiments/results/$(date +%Y%m%d_%H%M%S)}"
PROBLEM_LIST="${PROBLEM_LIST:-}"
INTERACTIVE="${INTERACTIVE:-false}"
EXTERNAL_IP="${EXTERNAL_IP:-127.0.0.1}"
EXTERNAL_PORT="${EXTERNAL_PORT:-12345}"
SOCKETS_SERVER="${SOCKETS_SERVER:-$IPROVER_DIR/sockets_server}"
START_SOCKETS_SERVER="${START_SOCKETS_SERVER:-false}"
INTERACTIVE_PROVER_FLAGS="${INTERACTIVE_PROVER_FLAGS:-}"

usage() {
  cat <<EOF
Usage:
  TIMEOUT=30 LIMIT=50 DOMAIN=PUZ MODE=multi CORES=4 JOBS=6 ./experiments/run_tptp_baseline.sh

Environment:
  TPTP_ROOT     TPTP root directory. Default: $DEFAULT_TPTP
  TIMEOUT       Seconds per problem. Default: 30
  LIMIT         Max problems to run. Use 0 for all selected problems. Default: 20
  CORES         Cores for MODE=multi. Default: 24
  JOBS          Problems to run at the same time. Default: 1
  DOMAIN        Optional TPTP problem domain, e.g. PUZ, ALG, GRP.
  MODE          multi or single. Default: multi
  OUT_DIR       Output directory for logs and CSV.
  PROBLEM_LIST  Optional file containing one problem path per line.

Outputs:
  \$OUT_DIR/results.csv
  \$OUT_DIR/logs/*.log
EOF
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  usage
  exit 0
fi

if [[ ! -d "$TPTP_ROOT" ]]; then
  echo "TPTP_ROOT does not exist: $TPTP_ROOT" >&2
  exit 1
fi

if ! [[ "$JOBS" =~ ^[0-9]+$ ]] || [[ "$JOBS" -lt 1 ]]; then
  echo "JOBS must be a positive integer, got: $JOBS" >&2
  exit 1
fi

if ! [[ "$CORES" =~ ^[0-9]+$ ]] || [[ "$CORES" -lt 1 ]]; then
  echo "CORES must be a positive integer, got: $CORES" >&2
  exit 1
fi

case "$MODE" in
  multi) PROVER="$IPROVER_DIR/iproveropt-multi-core.sh" ;;
  single) PROVER="$IPROVER_DIR/iproveropt" ;;
  *)
    echo "MODE must be 'multi' or 'single', got: $MODE" >&2
    exit 1
    ;;
esac

if [[ ! -x "$PROVER" ]]; then
  echo "Prover is not executable: $PROVER" >&2
  exit 1
fi

mkdir -p "$OUT_DIR/logs"
mkdir -p "$OUT_DIR/rows"
RESULTS="$OUT_DIR/results.csv"
LIST_FILE="$OUT_DIR/problems.txt"
RUN_STARTED_AT="$(date --iso-8601=seconds)"
RUN_STARTED_EPOCH="$(date +%s.%N)"

cat > "$OUT_DIR/experiment_meta.csv" <<EOF
key,value
started_at,$RUN_STARTED_AT
started_epoch,$RUN_STARTED_EPOCH
timeout,$TIMEOUT
limit,$LIMIT
cores,$CORES
jobs,$JOBS
mode,$MODE
domain,$DOMAIN
tptp_root,$TPTP_ROOT
interactive,$INTERACTIVE
external_ip,$EXTERNAL_IP
external_port,$EXTERNAL_PORT
EOF

if [[ -n "$PROBLEM_LIST" ]]; then
  cp "$PROBLEM_LIST" "$LIST_FILE"
else
  if [[ -n "$DOMAIN" ]]; then
    SEARCH_ROOT="$TPTP_ROOT/Problems/$DOMAIN"
  else
    SEARCH_ROOT="$TPTP_ROOT/Problems"
  fi

  if [[ ! -d "$SEARCH_ROOT" ]]; then
    echo "Problem directory does not exist: $SEARCH_ROOT" >&2
    exit 1
  fi

  find "$SEARCH_ROOT" -type f -name '*.p' | sort > "$LIST_FILE.all"
  if [[ "$LIMIT" == "0" ]]; then
    cp "$LIST_FILE.all" "$LIST_FILE"
  else
    head -n "$LIMIT" "$LIST_FILE.all" > "$LIST_FILE"
  fi
fi

echo "problem,status,exit_code,runtime_seconds,mode,timeout,cores,log" > "$RESULTS"

TOTAL="$(wc -l < "$LIST_FILE" | tr -d ' ')"
echo "Running $TOTAL problems"
echo "Parallel jobs: $JOBS"
if [[ "$MODE" == "multi" ]]; then
  echo "Cores per problem: $CORES"
fi
echo "Results: $RESULTS"

run_problem() {
  local index="$1"
  local problem="$2"

  local rel="${problem#"$TPTP_ROOT/Problems/"}"
  local safe_name
  safe_name="$(echo "$rel" | tr '/ +' '___')"
  local log="$OUT_DIR/logs/$safe_name.log"
  local row="$OUT_DIR/rows/$(printf '%06d' "$index").csv"

  echo "[$index/$TOTAL] $rel"
  local start
  start="$(date +%s)"

  # build command array to safely include optional interactive flags
  local cmd=("timeout" "${TIMEOUT}s" "$PROVER")
  if [[ "$MODE" == "multi" ]]; then
    cmd+=( -l tptp -t "$TIMEOUT" -c "$CORES" )
  else
    cmd+=( --time_out_real "$TIMEOUT" --include_path "$TPTP_ROOT" )
  fi
  if [[ "$INTERACTIVE" == "true" ]]; then
    cmd+=( --interactive_mode true --external_ip_address "$EXTERNAL_IP" --external_port "$EXTERNAL_PORT" )
    if [[ -n "$INTERACTIVE_PROVER_FLAGS" ]]; then
      read -r -a _extra <<< "$INTERACTIVE_PROVER_FLAGS"
      cmd+=( "${_extra[@]}" )
    fi
  fi
  cmd+=( "$problem" )

  "${cmd[@]}" > "$log" 2>&1
  local exit_code="$?"

  local end
  end="$(date +%s)"
  local runtime=$((end - start))

  local status
  status="$(grep -E '(% )?SZS status ' "$log" | tail -1 | sed -E 's/.*SZS status ([^ ]+).*/\1/')"
  if [[ -z "$status" ]]; then
    if [[ "$exit_code" == "124" ]]; then
      status="Timeout"
    else
      status="NoStatus"
    fi
  fi

  printf '"%s","%s","%s","%s","%s","%s","%s","%s"\n' \
    "$rel" "$status" "$exit_code" "$runtime" "$MODE" "$TIMEOUT" "$CORES" "$log" > "$row"
}

active_jobs=0
i=0
while IFS= read -r problem; do
  [[ -z "$problem" ]] && continue
  i=$((i + 1))

  run_problem "$i" "$problem" &
  active_jobs=$((active_jobs + 1))

  if [[ "$active_jobs" -ge "$JOBS" ]]; then
    wait -n
    active_jobs=$((active_jobs - 1))
  fi
done < "$LIST_FILE"

wait
find "$OUT_DIR/rows" -type f -name '*.csv' | sort | xargs cat >> "$RESULTS"

echo
echo "Done."
echo "CSV: $RESULTS"
echo

RUN_ENDED_AT="$(date --iso-8601=seconds)"
RUN_ENDED_EPOCH="$(date +%s.%N)"
RUN_WALLCLOCK_SECONDS="$(awk -v s="$RUN_STARTED_EPOCH" -v e="$RUN_ENDED_EPOCH" 'BEGIN { printf "%.3f", e - s }')"

cat >> "$OUT_DIR/experiment_meta.csv" <<EOF
ended_at,$RUN_ENDED_AT
ended_epoch,$RUN_ENDED_EPOCH
wallclock_seconds,$RUN_WALLCLOCK_SECONDS
EOF

"$SCRIPT_DIR/summarize_results.sh" "$RESULTS"
