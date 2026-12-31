"""Parse SZS status, iProver statistics, and proof size from prover output."""

import re
from pathlib import Path

SZS_RE = re.compile(r"(?:% )?SZS status ([^ ]+)")


PROOF_CLAUSE_RE = re.compile(r"^\s*(?:fof|cnf|tff|thf|tcf)\s*\(")


IPROVER_STAT_KEYS = {
    "iprover_total_time_seconds": "total_time",
    "inst_num_of_loops": "inst_num_of_loops",
    "res_num_of_loops": "res_num_of_loops",
    "sup_num_of_loops": "sup_num_of_loops",
    "sup_num_of_clauses": "sup_num_of_clauses",
    "sup_fw_superposition": "sup_fw_superposition",
    "sup_bw_superposition": "sup_bw_superposition",
    "sup_eq_factoring": "sup_eq_factoring",
    "sup_eq_resolution": "sup_eq_resolution",
}


def extract_status_from_text(log_text: str, exit_code: int) -> str:
    status = ""
    for line in log_text.splitlines():
        match = SZS_RE.search(line)
        if match:
            status = match.group(1)
    if exit_code == 124 or "Time Out Real" in log_text or "Python runner timeout" in log_text:
        return "Timeout"
    if status:
        return status
    return "NoStatus"


def extract_status(log_path: Path, exit_code: int) -> str:
    log_text = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
    return extract_status_from_text(log_text, exit_code)


def extract_iprover_statistics(log_text: str) -> dict[str, str]:
    statistics = {column: "" for column in IPROVER_STAT_KEYS}
    key_to_column = {key: column for column, key in IPROVER_STAT_KEYS.items()}
    in_proof = False
    saw_proof = False
    proof_clause_count = 0

    for line in log_text.splitlines():
        if "SZS output start" in line and "Refutation" in line:
            in_proof = True
            saw_proof = True
            continue
        if "SZS output end" in line and "Refutation" in line:
            in_proof = False
            continue
        if in_proof and PROOF_CLAUSE_RE.match(line):
            proof_clause_count += 1

        stripped = line.strip()
        if ":" not in stripped:
            continue
        key, value = stripped.split(":", 1)
        column = key_to_column.get(key)
        value = value.strip().split(maxsplit=1)[0] if value.strip() else ""
        if column and value.lower() != "undef":
            statistics[column] = value

    statistics["proof_clause_count"] = str(proof_clause_count) if saw_proof else ""
    return statistics

