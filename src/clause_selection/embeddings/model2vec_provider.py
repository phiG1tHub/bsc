from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

import numpy as np


class Model2VecProvider:
    """Persisted Model2Vec model distilled from a sentence transformer."""

    def __init__(
        self,
        model_name: str,
        model_path: str | Path,
        *,
        device: str = "cpu",
        batch_size: int = 1024,
        pca_dims: int = 256,
        vocabulary: list[str] | None = None,
        model: Any | None = None,
    ) -> None:
        if batch_size < 1:
            raise ValueError("batch_size must be positive")
        if pca_dims < 1:
            raise ValueError("pca_dims must be positive")

        path = Path(model_path)
        self._batch_size = batch_size
        self._model_id = f"model2vec:{model_name}:pca{pca_dims}:{path.resolve()}"

        if model is not None:
            self._model = model
            return

        try:
            from model2vec import StaticModel
            from model2vec.distill import distill
        except ImportError as exc:  # pragma: no cover - environment dependent
            raise RuntimeError(
                "For Model2Vec guidance, run uv sync --extra model2vec"
            ) from exc

        if path.is_dir() and (path / "config.json").is_file():
            self._model = StaticModel.from_pretrained(path, force_download=False)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            self._model = distill(
                model_name=model_name,
                vocabulary=vocabulary,
                device=device,
                pca_dims=pca_dims,
            )
            self._model.save_pretrained(path)

    @property
    def model_id(self) -> str:
        return self._model_id

    def encode(self, texts: list[str]) -> Sequence[Sequence[float]]:
        if not texts:
            return []
        vectors = np.asarray(
            self._model.encode(
                texts,
                batch_size=self._batch_size,
                show_progress_bar=False,
                use_multiprocessing=False,
            ),
            dtype=np.float32,
        )
        if vectors.ndim == 1:
            vectors = vectors.reshape(1, -1)
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        if np.any(norms == 0.0):
            raise ValueError("Model2Vec returned a zero embedding")
        return vectors / norms
