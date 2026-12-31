from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from clause_selection.schon_method import DEFAULT_EMBEDDINGS_PATH, DEFAULT_MAPPING_PATH
from clause_selection.schon_method.conjecture_to_embedding import conjecture_to_embedding_vec

_SYMBOL_RE = re.compile(r"[A-Za-z0-9_]+")


def extract_symbols(text: str) -> set[str]:
    return {word for word in _SYMBOL_RE.findall(text) if word and not word[0].isupper()}


def load_mapping(path=DEFAULT_MAPPING_PATH) -> dict[str, list[str]]:
    try:
        with open(path) as f:
            data = json.load(f)
            return data
    except FileNotFoundError:
        print("error")
        return {}


def load_embeddings(path: str | Path = DEFAULT_EMBEDDINGS_PATH) -> SimpleVectors:
    return load_word2vec_text(path)


def conjecture_vector(conjecture_text, mapping, embeddings):
    return conjecture_to_embedding_vec(conjecture_text, embeddings, mapping)[0]


def score_clause(clause_text, mapping, embeddings, conjecture_vec) -> float | None:
    symbols = extract_symbols(clause_text)

    clause_vectors = []
    for symbol in sorted(symbols):
        mapped = mapping.get(symbol)
        if mapped:
            name = mapped[0]
            if name in embeddings:
                clause_vectors.append(embeddings[name])

    if not clause_vectors or conjecture_vec is None:
        return None

    clause_average_vec = np.mean(clause_vectors, axis=0)

    norm_a = np.linalg.norm(conjecture_vec)
    norm_b = np.linalg.norm(clause_average_vec)
    if norm_a == 0 or norm_b == 0:
        return None

    similarity = float(np.dot(conjecture_vec, clause_average_vec) / (norm_a * norm_b))
    return similarity


## load
@dataclass
class SimpleVectors:
    vectors: dict[str, np.ndarray]
    index_to_key: list[str]

    def __contains__(self, key: str) -> bool:
        return key in self.vectors

    def __getitem__(self, key: str) -> np.ndarray:
        return self.vectors[key]


def load_word2vec_text(path: str | Path) -> SimpleVectors:
    vectors: dict[str, np.ndarray] = {}
    index_to_key: list[str] = []

    with open(path, "r", encoding="utf-8") as f:
        first = f.readline().strip().split()

        # Optional word2vec header: "<vocab_size> <dim>"
        has_header = len(first) == 2 and all(part.isdigit() for part in first)

        if not has_header:
            word = first[0]
            vec = np.array([float(x) for x in first[1:]], dtype=np.float32)
            vectors[word] = vec
            index_to_key.append(word)

        for line in f:
            parts = line.rstrip().split()
            if not parts:
                continue
            word = parts[0]
            vec = np.array([float(x) for x in parts[1:]], dtype=np.float32)
            vectors[word] = vec
            index_to_key.append(word)
            # index_to_key = None
    return SimpleVectors(vectors=vectors, index_to_key=index_to_key)


if __name__ == "__main__":
    mapping = load_mapping()
    embeddings = load_embeddings()

    print(extract_symbols(
        "fof(nounHyponymPattern10001, conjecture, ?[X1]:(p__d__instance(X1,c__Entity)&p__d__instance(X1,c__Physical)))."))
    words = extract_symbols(
        "fof(nounHyponymPattern10001, conjecture, ?[X1]:(p__d__instance(X1,c__Entity)&p__d__instance(X1,c__Physical))).")
    vecs = load_embeddings()

    conject = "fof(nounHyponymPattern10001, conjecture, ?[X1]:(p__d__instance(X1,c__Entity)&p__d__instance(X1,c__Physical)))."

    conjuring_vec, percnetage = conjecture_vector(conject, DEFAULT_MAPPING_PATH, embeddings)
    print(conjuring_vec)
    print(score_clause(
        "fof(nounHyponymPattern10001, conjecture, ?[X1]:(p__d__instance(X1,c__Entity)&p__d__instance(X1,c__Physical))).",
        mapping, embeddings, conjuring_vec))
