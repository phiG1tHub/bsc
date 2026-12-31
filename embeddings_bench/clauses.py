"""Local formula extraction and normalization helpers from clause_guidance."""

import re
from typing import Optional


def extract_formula_string(raw_text: str) -> tuple[str, bool]:
    """Extract the formula using iProver's fixed TPTP output shape."""
    text = raw_text.strip()
    if not re.match(r"(?:cnf|tcf|fof|tff|thf)\s*\(", text, re.IGNORECASE):
        return text, False
    source_start = text.find("file(")
    if source_start < 0:
        source_start = text.find("inference(")
        if source_start < 0:
            source_start = text.find("theory(")
    removed_source = source_start >= 0
    if removed_source:
        statement = text[:source_start].rstrip()
        if statement.endswith(","):
            statement = statement[:-1].rstrip()
    else:
        statement = text[:-1].rstrip() if text.endswith(".") else text
        # Without a source argument, the final parenthesis belongs to the
        # TPTP wrapper rather than to the formula.
        if statement.endswith(")"):
            statement = statement[:-1].rstrip()
    # Preserve the useful provenance-stripping behaviour of the original
    # iProver-GNN hack even when the surrounding statement is malformed.
    if not text.endswith("."):
        return statement, removed_source
    opening = statement.find("(")
    if opening < 0:
        return statement, removed_source
    kind = statement[:opening].strip().lower()
    if kind not in ("cnf", "tcf", "fof", "tff", "thf"):
        return statement, removed_source
    first_comma = statement.find(",", opening + 1)
    if first_comma < 0:
        return statement, removed_source
    second_comma = statement.find(",", first_comma + 1)
    if second_comma < 0:
        return statement, removed_source
    formula = statement[second_comma + 1:].strip()
    # iProver wraps many formulas in one redundant pair. Only scan when a
    # pair is present; the common unwrapped case needs no Python loop.
    if formula.startswith("(") and formula.endswith(")"):
        depth = 0
        quote = ""
        escaped = False
        wraps_formula = True
        for index, char in enumerate(formula):
            if quote:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == quote:
                    quote = ""
            elif char == "'" or char == '"':
                quote = char
            elif char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth == 0 and index != len(formula) - 1:
                    wraps_formula = False
                    break
        if wraps_formula and depth == 0:
            formula = formula[1:-1].strip()
    return formula, True


def _has_balanced_outer_parens(text: str) -> bool:
    if len(text) < 2 or text[0] != "(" or text[-1] != ")":
        return False
    depth = 0
    quote: Optional[str] = None
    escaped = False
    for index, char in enumerate(text):
        if quote is not None:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            continue
        if char in {"'", '"'}:
            quote = char
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0 and index != len(text) - 1:
                return False
    return depth == 0


_VARIABLE = re.compile(r"(?<![A-Za-z0-9_])(?:[A-Z][A-Za-z0-9_]*|_[A-Za-z0-9_]+)(?![A-Za-z0-9_])")


def _canonicalize_variables(text: str) -> str:
    names: dict[str, str] = {}
    result: list[str] = []
    position = 0
    quote: Optional[str] = None
    for match in _VARIABLE.finditer(text):
        between = text[position:match.start()]
        for char in between:
            if char in {"'", '"'}:
                quote = None if quote == char else (char if quote is None else quote)
        result.append(between)
        original = match.group(0)
        if quote is None:
            replacement = names.setdefault(original, f"VAR_{len(names)}")
            result.append(replacement)
        else:
            result.append(original)
        position = match.end()
    result.append(text[position:])
    return "".join(result)


def normalize_clause_text(raw_text: str, *, retain_variables: bool = False) -> tuple[str, bool]:
    """Normalize formula text, optionally preserving the original variable names."""

    formula, extracted = extract_formula_string(raw_text)

    removed_outer_parentheses = 0
    while _has_balanced_outer_parens(formula):
        formula = formula[1:-1].strip()
        removed_outer_parentheses += 1
    whitespace_normalized = re.sub(r"\s+", " ", formula).strip()
    canonicalized = (
        whitespace_normalized
        if retain_variables
        else _canonicalize_variables(whitespace_normalized)
    )

    return canonicalized, extracted
