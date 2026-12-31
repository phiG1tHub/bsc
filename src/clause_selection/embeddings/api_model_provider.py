
"""Remote text embeddings. Install requests and set RIGEL_API_KEY before use."""

import os

import requests

BASE_URL = "https://rigel.ki-inf.hochschule-trier.de/api"
MODEL_NAME = "bge-m3:latest"
BACKEND = "SERVER"

def _batch_vectors(payload: dict, count: int) -> list[list[float]]:
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or len(rows) != count:
        raise ValueError(f"Expected {count} embeddings in the API response")

    vectors: list[list[float]] = [[] for _ in range(count)]
    for position, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError("Invalid embedding entry")
        index = row.get("index", position)
        if type(index) is not int or not 0 <= index < count or vectors[index]:
            raise ValueError("Invalid or duplicate embedding index")
        vector = row.get("embedding")
        if not isinstance(vector, list) or not vector or not all(
                type(x) in (int, float) for x in vector
        ):
            raise ValueError("Expected a non-empty numeric embedding")
        vectors[index] = vector
    return vectors


class ApiModelProvider:
    """Reuse a single HTTP session for all encode calls on this provider."""

    def __init__(self, batch_size: int) -> None:
        if type(batch_size) is not int or batch_size < 1:
            raise ValueError("batch_size must be a positive integer")
        self._batch_size = batch_size
        api_key = os.getenv("RIGEL_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("Set RIGEL_API_KEY before creating the API provider")
        self._session = requests.Session()
        self._session.headers["Authorization"] = f"Bearer {api_key}"

    @property
    def model_id(self) -> str:
        return f"{MODEL_NAME}:{BACKEND}:default"

    def encode(self, texts: list[str]) -> list[list[float]]:
        """Return one embedding per text, in input order."""
        vectors, _ = self.encode_with_usage(texts)
        return vectors

    def encode_with_usage(self, texts: list[str]) -> tuple[list[list[float]], int | None]:
        """Return embeddings and the input token count if every batch reports usage."""
        if not isinstance(texts, list) or not all(isinstance(t, str) for t in texts):
            raise TypeError("texts must be a list of strings")
        if not texts:
            return [], 0
        vectors: list[list[float]] = []
        total_tokens: int | None = 0
        for start in range(0, len(texts), self._batch_size):
            batch = texts[start : start + self._batch_size]
            response = self._session.post(
                f"{BASE_URL}/embeddings", json={"model": MODEL_NAME, "input": batch}, timeout=120
            )
            response.raise_for_status()
            payload = response.json()
            vectors.extend(_batch_vectors(payload, len(batch)))
            usage = payload.get("usage")
            if isinstance(usage, dict):
                tokens = usage.get("prompt_tokens", usage.get("total_tokens"))
            else:
                tokens = None
            if total_tokens is not None and type(tokens) is int and tokens >= 0:
                total_tokens += tokens
            else:
                total_tokens = None
        if any(len(vector) != len(vectors[0]) for vector in vectors):
            raise ValueError("The API returned embeddings with different dimensions")
        return vectors, total_tokens

    def close(self) -> None:
        self._session.close()

    def __enter__(self) -> "ApiModelProvider":
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()


if __name__ == "__main__":
    with ApiModelProvider(batch_size=8) as provider:
        embeddings = provider.encode(["Hello", "World"])
        print(f"{len(embeddings)} embeddings, {len(embeddings[0])} dimensions each")
