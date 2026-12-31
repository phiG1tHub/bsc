from __future__ import annotations

import re
from typing import Sequence

import numpy as np

from clause_selection.clause_guidance import EmbeddingProvider
from clause_selection.schon_method.helper import load_embeddings, load_mapping


class WordEmbeddingProvider(EmbeddingProvider):

    _SYMBOL_RE = re.compile(r"[A-Za-z0-9_]+")

    def __init__(self, model_id: str) -> None:
        self._model_id = model_id
        self.embedding = load_embeddings()
        self.cn_mapping = load_mapping()
        self._dim = len(next(iter(self.embedding.vectors.values())))


    def encode(self, texts: list[str]) -> Sequence[Sequence[float]]:
        vectors: list[np.ndarray] = []

        for text in texts:
            symbols = {
                token
                for token in self._SYMBOL_RE.findall(text)
                if token and not token[0].isupper()
            }

            clause_vectors = []
            for symbol in symbols:
                mapped = self.cn_mapping.get(symbol)
                if not mapped:
                    continue
                word = mapped[0]
                if word in self.embedding:
                    clause_vectors.append(self.embedding[word])

            if clause_vectors:
                vectors.append(np.mean(clause_vectors, axis=0))
            else:
                vectors.append(np.zeros(self._dim, dtype=np.float32))

        return vectors

    @property
    def model_id(self) -> str:
        return  self._model_id
