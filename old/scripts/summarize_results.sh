#!/usr/bin/env bash
set -u

RESULTS="${1:-}"

if [[ -z "$RESULTS" || ! -f "$RESULTS" ]]; then
  echo "Usage: $0 results.csv" >&2
  exit 1
fi

awk -F, '
NR == 1 { next }
{
  status = $2
  gsub(/^"|"$/, "", status)
  runtime = $4
  gsub(/^"|"$/, "", runtime)
  count[status]++
  total++
  time_sum += runtime
}
END {
  print "Summary"
  print "-------"
  print "total," total
  for (status in count) {
    print status "," count[status]
  }
  if (total > 0) {
    printf "avg_runtime_seconds,%.2f\n", time_sum / total
  }
}
' "$RESULTS"
