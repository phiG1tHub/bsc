"""Conjecture embedding and similarity helpers."""

from pathlib import Path

_RESOURCE_DIR = Path(__file__).with_name("embeddings")
DEFAULT_MAPPING_PATH = _RESOURCE_DIR / "as_cn_mapping_test.json"
DEFAULT_EMBEDDINGS_PATH = _RESOURCE_DIR / "numberbatch_adimen.txt"
