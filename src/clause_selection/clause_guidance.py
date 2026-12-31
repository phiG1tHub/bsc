"""Heap-backed structural and semantic guidance for the iProver agent."""

from __future__ import annotations

import hashlib
import heapq
import json
import re
from dataclasses import dataclass
from typing import Any, Optional, Protocol, Sequence


import numpy as np

Vector = tuple[float, ...]


def emit_clause_trace(enabled: bool, event: str, **details: Any) -> None:
    """Print one machine-readable clause-pipeline event."""
    if not enabled:
        return
    payload = {"event": event, **details}
    print(f"[clause-trace] {json.dumps(payload, sort_keys=True)}", flush=True)


@dataclass(frozen=True)
class ClauseFeatures:
    clause_id: int
    basic_clause_id: int
    raw_text: str
    embedding_text: str
    conj_dist: int
    born: int
    horn: bool
    epr: bool


class EmbeddingProvider(Protocol):
    @property
    def model_id(self) -> str: ...

    def encode(self, texts: list[str]) -> Sequence[Sequence[float]]: ...



def extract_formula_string(s: str) -> tuple[str, bool]:
    """Extract formula string from clause text, needs iProvers safe out option which is default true"""
    first = s.index(",", 4)
    start = s.index(",", first + 1) + 1
    depth = 0
    for i in range(start, len(s)):
        c = s[i]
        if c in "([":
            depth += 1
        elif c in ")]":
            depth -= 1
        elif c == "," and depth == 0:
            return s[start:i].strip(), True
    print("extraction of clause failed", flush=True)
    return "not a tcf clause", False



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


def normalize_clause_text(raw_text: str) -> tuple[str, bool]:
    """Return normalized formula text plus the transformations used to create it."""

    formula, extracted = extract_formula_string(raw_text)

    removed_outer_parentheses = 0
    while _has_balanced_outer_parens(formula):
        formula = formula[1:-1].strip()
        removed_outer_parentheses += 1
    whitespace_normalized = re.sub(r"\s+", " ", formula).strip()
    canonicalized = _canonicalize_variables(whitespace_normalized)

    return canonicalized, extracted







def _centroid(vectors: list[Vector]) -> Vector:
    if not vectors:
        raise ValueError("List cannot be empty.")
    cent = np.mean(vectors, axis=0)
    norm = np.linalg.norm(cent)
    if norm == 0:
        raise ValueError("cant divide by zero.")
    return cent / norm

def cosine_distance(left: Vector, right: Vector) -> float:
    if len(left) != len(right):
        raise ValueError("embedding dimensions do not match")

    left_array = np.asarray(left, dtype=float)
    right_array = np.asarray(right, dtype=float)
    denominator = np.linalg.norm(left_array) * np.linalg.norm(right_array)
    if np.isclose(denominator, 0.0, rtol=1e-09, atol=1e-09):
        raise ValueError("cosine distance is undefined for zero vectors")

    return 1.0 - float(np.linalg.vecdot(left_array, right_array) / denominator)


class PassiveQueue:
    """The PassiveQueue is the implementation of the passive set from which a given clause is drawn."""

    def __init__(self, semantic_picks: int = 5, age_picks: int = 1) -> None:
        if semantic_picks < 0 or age_picks < 0 or semantic_picks + age_picks == 0:
            raise ValueError("at least one positive selection frequency is required")
        self.semantic_picks = semantic_picks
        self.age_picks = age_picks

        # 3 heaps with different heuristic ranking
        self.semantic_heap: list[tuple[Any, ...]] = []
        self.structural_heap: list[tuple[Any, ...]] = []
        self.age_heap: list[tuple[Any, ...]] = []

        self.live: dict[int, tuple[int, int]] = {}  # if a clause has a generation and a sequence number then it is live
        self.generations: dict[int, int] = {}  # keeps record when the clauses got added as in what generation
        self.sequence = 0  # keeps track in what sequence the clauses got added
        self.turn = 0
        self.last_selection_source: Optional[str] = None

    def __len__(self) -> int:
        return len(self.live)

    def add(self, record: ClauseFeatures, semantic_score: Optional[float]) -> bool:
        if record.clause_id in self.live:  # can't add life clauses
            return False
        generation = self.generations.get(record.clause_id, 0) + 1
        self.generations[record.clause_id] = generation
        sequence = self.sequence
        self.sequence += 1

        self.live[record.clause_id] = (generation, sequence)

        self._push_structural(record, generation, sequence)
        heapq.heappush(self.age_heap, (sequence, record.clause_id, generation))
        if semantic_score is not None:
            self._push_semantic(record, semantic_score, generation, sequence)
        self._maybe_rebuild()
        return True

    def update_semantic(self, record: ClauseFeatures, semantic_score: float) -> None:
        live = self.live.get(record.clause_id)
        if live is not None:
            generation, sequence = live
            self._push_semantic(record, semantic_score, generation, sequence)

    def pop_best(self) -> Optional[int]:
        self.last_selection_source = None
        if not self.live:
            return None
        cycle = self.semantic_picks + self.age_picks
        use_age = self.turn % cycle >= self.semantic_picks
        self.turn += 1
        if use_age:
            clause_id = self._pop_live(self.age_heap)
            if clause_id is not None:
                self.last_selection_source = "age"
        else:
            clause_id = self._pop_live(self.semantic_heap)
            if clause_id is not None:
                self.last_selection_source = "semantic"
        if clause_id is None and not use_age:
            clause_id = self._pop_live(self.structural_heap)
            if clause_id is not None:
                self.last_selection_source = "structural_fallback"
        if clause_id is None:
            clause_id = self._pop_live(self.age_heap)
            if clause_id is not None:
                self.last_selection_source = "age_fallback"
        self._maybe_rebuild()
        return clause_id

    def next_uses_age(self) -> bool:
        cycle = self.semantic_picks + self.age_picks
        return self.turn % cycle >= self.semantic_picks

    def has_live_semantic(self) -> bool:
        while self.semantic_heap:
            entry = self.semantic_heap[0]
            clause_id, generation = entry[-2], entry[-1]
            live = self.live.get(clause_id)
            if live is not None and live[0] == generation:
                return True
            heapq.heappop(self.semantic_heap)
        return False

    def discard(self, clause_id: int) -> bool:
        return self.live.pop(clause_id, None) is not None

    def _pop_live(self, heap: list[tuple[Any, ...]]) -> Optional[int]:
        while heap:
            entry = heapq.heappop(heap)
            clause_id, generation = entry[-2], entry[-1]
            live = self.live.get(clause_id)
            if live is not None and live[0] == generation:
                del self.live[clause_id]
                return clause_id
        return None

    def _push_structural(self, record: ClauseFeatures, generation: int, sequence: int) -> None:
        heapq.heappush(
            self.structural_heap,
            (
                record.conj_dist < 0,
                max(record.conj_dist, 0),
                len(record.embedding_text),
                record.born,
                sequence,
                record.clause_id,
                generation,
            ),
        )

    def _push_semantic(self, record: ClauseFeatures, score: float, generation: int, sequence: int) -> None:
        heapq.heappush(
            self.semantic_heap,
            (
                score,
                record.conj_dist < 0,
                max(record.conj_dist, 0),
                record.born,
                sequence,
                record.clause_id,
                generation,
            ),
        )

    def _maybe_rebuild(self) -> None:
        limit = 2 * len(self.live) + 1000
        if max(len(self.semantic_heap), len(self.structural_heap), len(self.age_heap)) <= limit:
            return
        live_pairs = {(clause_id, value[0]) for clause_id, value in self.live.items()}
        self.semantic_heap = [entry for entry in self.semantic_heap if (entry[-2], entry[-1]) in live_pairs]
        self.structural_heap = [entry for entry in self.structural_heap if (entry[-2], entry[-1]) in live_pairs]
        self.age_heap = [entry for entry in self.age_heap if (entry[-2], entry[-1]) in live_pairs]
        heapq.heapify(self.semantic_heap)
        heapq.heapify(self.structural_heap)
        heapq.heapify(self.age_heap)


def text_cache_key(model_id: str, normalized_text: str) -> str:
    return hashlib.sha256(f"{model_id}\0{normalized_text}".encode("utf-8")).hexdigest()
