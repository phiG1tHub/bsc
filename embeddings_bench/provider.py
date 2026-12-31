"""Sentence-transformer adapter with normalized embeddings."""

from pathlib import Path

from dotenv import load_dotenv


class SentenceTransformerProvider:
    def __init__(self, model_name: str, device: str, batch_size: int) -> None:
        load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
        from sentence_transformers import SentenceTransformer

        self._batch_size = batch_size
        self._model = SentenceTransformer(model_name, device=device, backend="torch")

    def encode(self, texts: list[str]):
        return self._model.encode(
            texts,
            batch_size=self._batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
