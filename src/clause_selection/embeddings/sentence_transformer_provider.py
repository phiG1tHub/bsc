from __future__ import annotations

import os
import threading
from typing import Sequence


class SentenceTransformerProvider:
    """Lazy adapter so structural mode does not require ML dependencies."""

    def __init__(self,
                 model_name: str,
                 device: str,
                 batch_size: int,
                 backend: str = "torch",
                 model_file: str = "") -> None:
        print("SentenceTransformerProvider INITIALIZING")
        print(f"Process ID: {os.getpid()}")
        print(f"Thread ID: {threading.get_ident()}")
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:  # pragma: no cover - environment dependent
            raise RuntimeError(
                "For local semantic guidance, run uv sync --extra semantic"
            ) from exc

        model_kwargs = {"file_name": model_file} if model_file else None

        self._model_id = f"{model_name}:{backend}:{model_file or 'default'}"
        self._batch_size = batch_size
        self._model = SentenceTransformer(model_name,
                                          device=device,
                                          backend=backend,
                                          model_kwargs=model_kwargs,
                                          )

    @property
    def model_id(self) -> str:
        return self._model_id

    def count_input_tokens(self, texts: list[str]) -> int:
        """Count input tokens, including special tokens and excluding padding."""
        if not texts:
            return 0
        return int(self._model.preprocess(texts)["attention_mask"].sum().item())

    def encode(self, texts: list[str]) -> Sequence[Sequence[float]]:
        return self._model.encode(
            texts,
            batch_size=self._batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
