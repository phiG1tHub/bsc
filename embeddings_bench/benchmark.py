"""Compare raw and translated conjecture/clause embeddings."""

import json
import re
from importlib.resources import files
from pathlib import Path

import numpy as np

from .clauses import extract_formula_string, normalize_clause_text
from .provider import SentenceTransformerProvider
from .translation import translate_axiom

TOP_N = 10
CONJECTURE_KEY = "conjecture_three"
DEFAULT_MODEL = "sentence-transformers/paraphrase-MiniLM-L6-v2"

VAR_RE = "[A-Z][a-zA-Z0-9_]*"

CONJECTURES = {
    "conjecture_one": "?[X]: (p__attribute(X,c__Dirty))",
    "conjecture_two": "?[C]: (p__d__instance(C,c__Cow))",
    "conjecture_three": "?[U,P]: (p__brother(U,P))",
    "conjecture_four": "?[WI,AGENT]: (p__wears(AGENT,WI))",
    "conjecture_five": "?[RESIDENCE]: (p__d__instance(RESIDENCE,c__House))",
    "conjecture_six": "(?[X,MATTRESS,BEDFRAME]: (((p__d__instance(X,c__CorpuscularObject))&(p__d__instance(BEDFRAME,c__CorpuscularObject))&(p__d__instance(MATTRESS,c__CorpuscularObject))&(p__d__instance(X,c__Bed))&(p__component(BEDFRAME,X))&(p__d__instance(BEDFRAME,c__BedFrame))&(p__component(MATTRESS,X))&(p__d__instance(MATTRESS,c__Mattress)))))",
    "conjecture_seven": "![X]:(p__d__instance(X,c__Hammock)=> p__d__instance(X,c__Bed))",
    "conjecture_eight": "(?[W]: (p__d__instance(W,c__Washer)))",
    "conjecture_nine": "	(?[CLASS,ENTITY,SUBCLASS]: (((p__d__instance(SUBCLASS,c__SetOrClass))&(p__subclass(SUBCLASS,CLASS))&(~ (( SUBCLASS = CLASS )))&(p__instance(ENTITY,SUBCLASS)))))",
    "conjecture_ten": "(?[CLASS,ENTITY]: (((p__d__instance(CLASS,c__SetOrClass))&(p__immediateInstance(ENTITY,CLASS)))))",
    "conjecture_eleven": "	(?[CLASS,ENTITY]: ((~ (p__d__instance(CLASS,c__SetOrClass))|~ (p__immediateInstance(ENTITY,CLASS)))))",
    "conjecture_twelve": "	(?[STUFF]: (~ (p__d__instance(STUFF,c__Beverage))))",
    "conjecture_thirteen": "	(?[AGENT,OBJECT]: ((~ (p__d__instance(OBJECT,c__Object))|~ (p__d__instance(AGENT,c__Agent))|~ (p__carries(AGENT,OBJECT)))))"
}


def load_message(message_path: str | Path | None = None) -> dict:
    """Read an explicit message or the bundled benchmark clauses."""
    source = (
        Path(message_path)
        if message_path is not None
        else files(__package__).joinpath("data", "first_in_message.json")
    )
    with source.open(encoding="utf-8") as stream:
        message = json.load(stream)
    if (
        not isinstance(message, dict)
        or not isinstance(message.get("clauses"), list)
        or not message["clauses"]
    ):
        raise ValueError("The message must contain a non-empty 'clauses' list")
    for clause in message["clauses"]:
        if (
            not isinstance(clause, dict)
            or "clause_id" not in clause
            or not isinstance(clause.get("clause"), str)
        ):
            raise ValueError("Each clause must contain 'clause_id' and a 'clause' string")
    return message


def run_benchmark(
    *,
    message_path: str | Path | None = None,
    top_n: int = TOP_N,
    conjecture_key: str = CONJECTURE_KEY,
    model_name: str = DEFAULT_MODEL,
    device: str = "cpu",
    batch_size: int = 64,
    retain_variables: bool = False,
    provider=None,
) -> dict[str, set[int]]:
    """Print all four comparisons and return their selected clause IDs.

    A supplied provider must implement encode(texts) and return unit vectors.
    The default model is loaded only when this function is called.
    Set retain_variables=True to keep original names in the normalized raw
    conjecture. Raw clauses and translated text already preserve variable names.
    """
    if top_n < 1:
        raise ValueError("top_n must be at least 1")
    if conjecture_key not in CONJECTURES:
        raise ValueError(f"Unknown conjecture: {conjecture_key}")
    if batch_size < 1:
        raise ValueError("batch_size must be at least 1")
    register_clauses_message = load_message(message_path)
    clauses = register_clauses_message["clauses"]
    prepared_clauses = []
    for clause in clauses:
        formula, _ = extract_formula_string(clause["clause"])
        untyped_formula = re.sub(r"\b([A-Z]\w*):\$\w+", r"\1", formula)
        prepared_clauses.append({
            "clause_id": clause["clause_id"],
            "raw": formula,
            "translated": translate_axiom(untyped_formula),
        })

    if provider is None:
        provider = SentenceTransformerProvider(model_name=model_name, device=device, batch_size=batch_size)

    conjecture_texts = {
        "raw": normalize_clause_text(
            CONJECTURES[conjecture_key], retain_variables=retain_variables
        )[0],
        "translated": translate_axiom(CONJECTURES[conjecture_key]),
    }
    clause_texts = {
        variant: [clause[variant] for clause in prepared_clauses]
        for variant in ("raw", "translated")
    }

    # Encode each distinct text only once, then reuse it for all four combinations.
    conjecture_embeddings = {
        variant: provider.encode([text])[0]
        for variant, text in conjecture_texts.items()
    }
    clause_embeddings = {
        variant: np.asarray(provider.encode(texts))
        for variant, texts in clause_texts.items()
    }

    text_combinations = (
        ("raw conjecture / raw clauses", "raw", "raw"),
        ("raw conjecture / translated clauses", "raw", "translated"),
        ("translated conjecture / raw clauses", "translated", "raw"),
        ("translated conjecture / translated clauses", "translated", "translated"),
    )

    selected_clause_ids = {}
    for label, conjecture_variant, clause_variant in text_combinations:
        scores = clause_embeddings[clause_variant] @ conjecture_embeddings[conjecture_variant]
        ranked_indices = np.argsort(scores)[::-1]
        selection_size = min(top_n, len(prepared_clauses))
        top_indices = ranked_indices[:selection_size]
        top_scores = scores[top_indices]
        selected_clause_ids[label] = {
            prepared_clauses[index]["clause_id"] for index in top_indices
        }

        cutoff_gap = None
        if selection_size < len(ranked_indices):
            cutoff_gap = float(scores[ranked_indices[selection_size - 1]] - scores[ranked_indices[selection_size]])
        cutoff_gap_text = f"{cutoff_gap:.4f}" if cutoff_gap is not None else "n/a"

        print(f"\n=== {label} ===")
        print(f"Raw Conjecture Text: {CONJECTURES[conjecture_key]}")
        print(f"Conjecture Embedding Text: {conjecture_texts[conjecture_variant]}")
        print(
            "Selection metrics: "
            f"selected={selection_size}/{len(prepared_clauses)}, "
            f"mean={float(np.mean(top_scores)):.4f}, "
            f"median={float(np.median(top_scores)):.4f}, "
            f"std={float(np.std(top_scores)):.4f}, "
            f"max={float(np.max(top_scores)):.4f}, "
            f"cutoff={float(np.min(top_scores)):.4f}, "
            f"mean_lift={float(np.mean(top_scores) - np.mean(scores)):.4f}, "
            f"cutoff_gap={cutoff_gap_text}"
        )
        for rank, index in enumerate(top_indices, start=1):
            clause = prepared_clauses[index]
            print(
                f"{rank:>3}. score={float(scores[index]):.4f} "
                f"clause_id={clause['clause_id']}\n"
                f"     Clause embedding text: {clause[clause_variant]}\n"
                f"     Raw:{clause['raw']}\n"
            )

    print("\n=== Selection overlap ===")
    print("Jaccard similarity: 1.0 means that both combinations selected the same clause IDs.")
    labels = list(selected_clause_ids)
    for left_index, left_label in enumerate(labels):
        for right_label in labels[left_index + 1:]:
            left_ids = selected_clause_ids[left_label]
            right_ids = selected_clause_ids[right_label]
            overlap = len(left_ids & right_ids)
            union = len(left_ids | right_ids)
            jaccard = overlap / union if union else 1.0
            print(
                f"{left_label} <> {right_label}: "
                f"overlap={overlap}, jaccard={jaccard:.4f}"
            )

    return selected_clause_ids
