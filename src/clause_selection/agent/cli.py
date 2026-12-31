import argparse

from clause_selection.schon_method import (
    DEFAULT_EMBEDDINGS_PATH,
    DEFAULT_MAPPING_PATH,
)


def positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return parsed


def non_negative_float(value: str) -> float:
    parsed = float(value)
    if parsed < 0:
        raise argparse.ArgumentTypeError("must not be negative")
    return parsed


def unit_interval_float(value: str) -> float:
    parsed = float(value)
    if not 0.0 <= parsed <= 1.0:
        raise argparse.ArgumentTypeError("must be between 0 and 1")
    return parsed


def get_cli_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Receives and answers requests from iProver for a given clause or a passive score.",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=12345)
    parser.add_argument("--backlog", type=int, default=1024)
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument(
        "--trace-clause-pipeline",
        action="store_true",
        help="print detailed JSON events for clause normalization, target embedding, and scoring",
    )
    parser.add_argument(
        "--clause-heuristic",
        choices=(
            "fifo", "structural", "semantic", "symbol_similarity",
            "hybrid_similarity", "model2vec_symbol",
        ),
        default="semantic",
    )
    parser.add_argument(
        "--embedding-model",
        default="sentence-transformers/all-mpnet-base-v2",
    )
    parser.add_argument(
        "--embedding-backend",
        choices=("torch", "onnx", "openvino", "api"),
        default="torch",
    )
    parser.add_argument("--embedding-model-file", default="")
    parser.add_argument("--embedding-device", default="cpu")
    parser.add_argument("--embedding-batch-size", type=positive_int, default=64)
    parser.add_argument("--semantic-picks", type=positive_int, default=5)
    parser.add_argument("--age-picks", type=positive_int, default=1)
    parser.add_argument("--semantic-submit-batch-size", type=positive_int, default=16)
    parser.add_argument("--semantic-batch-wait-seconds", type=non_negative_float, default=0.0)
    parser.add_argument("--semantic-wait-timeout", type=non_negative_float, default=5.0)
    parser.add_argument("--hybrid-symbol-weight", type=unit_interval_float, default=0.5)
    parser.add_argument("--model2vec-symbol-weight", type=unit_interval_float, default=0.75)
    parser.add_argument("--model2vec-model-path", default="")
    parser.add_argument("--model2vec-pca-dims", type=positive_int, default=256)
    parser.add_argument("--model2vec-vocabulary-path", default="")
    parser.add_argument(
        "--symbol-mapping-path",
        default=str(DEFAULT_MAPPING_PATH),
    )
    parser.add_argument(
        "--numberbatch-path",
        default=str(DEFAULT_EMBEDDINGS_PATH),
    )
    parser.add_argument("--symbol-top-n", type=int, default=100)
    parser.add_argument(
        "--symbol-score-aggregation",
        choices=("e_funweight", "min", "mean", "sum", "mean_vector"),
        default="e_funweight",
    )
    parser.add_argument("--metrics-file", default="")
    return parser.parse_args()
