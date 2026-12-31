"""Compare Numberbatch symbol embeddings with SentenceTransformer embeddings."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import numpy as np

# Keep matplotlib's cache out of a potentially read-only home directory.
os.environ.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "embedding-tsne-matplotlib"))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from sklearn.manifold import TSNE, trustworthiness

from clause_selection.embeddings.sentence_transformer_provider import SentenceTransformerProvider
from clause_selection.schon_method import DEFAULT_EMBEDDINGS_PATH
from clause_selection.schon_method.helper import load_embeddings

MODEL_NAME = "sentence-transformers/paraphrase-MiniLM-L6-v2"
DEVICE = "cpu"
BATCH_SIZE = 128
RANDOM_STATE = 42
PERPLEXITY = 8.0
NEIGHBOR_COUNT = 5
OUTPUT_PATH = Path("artifacts/embedding_tsne_comparison.png")

# Edit these groups to compare a different shared vocabulary. Every word must
# occur in Numberbatch; SentenceTransformer can encode arbitrary words.
WORD_GROUPS = {
    "animals": ["animal", "mammal", "cow", "bull", "calf", "horse", "bird", "fish"],
    "people": ["man", "woman", "child", "brother", "sister", "mother", "father"],
    "places and objects": ["house", "building", "room", "city", "nation", "vehicle", "road"],
    "food and matter": ["meat", "beef", "milk", "water", "fire", "air"],
    "logic and actions": [
        "relation", "instance", "subclass", "object", "entity", "process",
        "walking", "running", "speaking", "language", "clothing", "shirt", "shoe",
    ],
}


def normalize_rows(vectors: np.ndarray) -> np.ndarray:
    vectors = np.asarray(vectors, dtype=np.float32)
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    if np.any(norms == 0):
        raise ValueError("Cannot compare zero-length embedding vectors")
    return vectors / norms


def project_tsne(vectors: np.ndarray, sample_count: int) -> np.ndarray:
    perplexity = min(PERPLEXITY, float(sample_count - 1))
    return TSNE(
        n_components=2,
        metric="cosine",
        perplexity=perplexity,
        init="random",
        learning_rate="auto",
        max_iter=2_000,
        random_state=RANDOM_STATE,
    ).fit_transform(vectors)


def nearest_neighbor_sets(vectors: np.ndarray, neighbor_count: int) -> list[set[int]]:
    similarities = vectors @ vectors.T
    np.fill_diagonal(similarities, -np.inf)
    return [
        set(np.argsort(row)[::-1][:neighbor_count])
        for row in similarities
    ]


def mean_neighborhood_overlap(
    left_vectors: np.ndarray,
    right_vectors: np.ndarray,
    neighbor_count: int,
) -> float:
    left_neighbors = nearest_neighbor_sets(left_vectors, neighbor_count)
    right_neighbors = nearest_neighbor_sets(right_vectors, neighbor_count)
    return float(np.mean([
        len(left & right) / len(left | right)
        for left, right in zip(left_neighbors, right_neighbors)
    ]))


def pairwise_cosine_correlation(left_vectors: np.ndarray, right_vectors: np.ndarray) -> float:
    upper_triangle = np.triu_indices(len(left_vectors), k=1)
    left_similarities = (left_vectors @ left_vectors.T)[upper_triangle]
    right_similarities = (right_vectors @ right_vectors.T)[upper_triangle]
    return float(np.corrcoef(left_similarities, right_similarities)[0, 1])


def plot_projection(
    axis,
    coordinates: np.ndarray,
    words: list[str],
    groups: list[str],
    colors: dict[str, object],
    title: str,
) -> None:
    for group, color in colors.items():
        indices = [index for index, value in enumerate(groups) if value == group]
        axis.scatter(
            coordinates[indices, 0],
            coordinates[indices, 1],
            color=color,
            s=38,
            alpha=0.85,
        )
    for index, word in enumerate(words):
        axis.annotate(
            word,
            coordinates[index],
            xytext=(3, 3),
            textcoords="offset points",
            fontsize=7,
        )
    axis.set_title(title)
    axis.set_xticks([])
    axis.set_yticks([])
    axis.grid(alpha=0.15)


def main() -> None:
    numberbatch = load_embeddings(DEFAULT_EMBEDDINGS_PATH)
    requested_words = [word for words in WORD_GROUPS.values() for word in words]
    missing_words = [word for word in requested_words if word not in numberbatch]
    if missing_words:
        raise ValueError(f"Words missing from Numberbatch: {', '.join(missing_words)}")
    if len(set(requested_words)) != len(requested_words):
        raise ValueError("WORD_GROUPS contains duplicate words")

    words = requested_words
    groups = [group for group, group_words in WORD_GROUPS.items() for _ in group_words]
    numberbatch_vectors = normalize_rows(np.stack([numberbatch[word] for word in words]))

    sentence_provider = SentenceTransformerProvider(
        model_name=MODEL_NAME,
        device=DEVICE,
        batch_size=BATCH_SIZE,
    )
    sentence_vectors = normalize_rows(np.asarray(sentence_provider.encode(words)))

    numberbatch_projection = project_tsne(numberbatch_vectors, len(words))
    sentence_projection = project_tsne(sentence_vectors, len(words))

    neighbor_count = min(NEIGHBOR_COUNT, len(words) - 1)
    overlap = mean_neighborhood_overlap(numberbatch_vectors, sentence_vectors, neighbor_count)
    cosine_correlation = pairwise_cosine_correlation(numberbatch_vectors, sentence_vectors)
    numberbatch_trust = trustworthiness(
        numberbatch_vectors,
        numberbatch_projection,
        n_neighbors=neighbor_count,
        metric="cosine",
    )
    sentence_trust = trustworthiness(
        sentence_vectors,
        sentence_projection,
        n_neighbors=neighbor_count,
        metric="cosine",
    )

    color_map = plt.get_cmap("tab10")
    colors = {group: color_map(index) for index, group in enumerate(WORD_GROUPS)}
    figure, axes = plt.subplots(1, 2, figsize=(17, 8), constrained_layout=True)
    plot_projection(
        axes[0], numberbatch_projection, words, groups, colors,
        f"Symbol similarity: Numberbatch\ntrustworthiness@{neighbor_count}={numberbatch_trust:.3f}",
    )
    plot_projection(
        axes[1], sentence_projection, words, groups, colors,
        f"SentenceTransformer: one-word texts\ntrustworthiness@{neighbor_count}={sentence_trust:.3f}",
    )
    legend = [
        Line2D([0], [0], marker="o", linestyle="", color=color, label=group)
        for group, color in colors.items()
    ]
    figure.legend(handles=legend, loc="outside lower center", ncol=len(legend))
    figure.suptitle(
        f"Shared-vocabulary embedding comparison ({len(words)} words)\n"
        f"mean {neighbor_count}-NN Jaccard={overlap:.3f}; "
        f"pairwise cosine correlation={cosine_correlation:.3f}",
        fontsize=13,
    )

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(OUTPUT_PATH, dpi=200, bbox_inches="tight")
    plt.close(figure)

    print(f"Saved comparison to {OUTPUT_PATH.resolve()}")
    print(f"Compared words: {len(words)}")
    print(f"Mean {neighbor_count}-nearest-neighbor Jaccard overlap: {overlap:.4f}")
    print(f"Pairwise cosine-similarity correlation: {cosine_correlation:.4f}")
    print(f"Numberbatch t-SNE trustworthiness@{neighbor_count}: {numberbatch_trust:.4f}")
    print(f"SentenceTransformer t-SNE trustworthiness@{neighbor_count}: {sentence_trust:.4f}")


if __name__ == "__main__":
    main()
