"""Command-line entry point; importing the package never starts a benchmark."""

import argparse


def main(argv: list[str] | None = None) -> int:
    from .benchmark import CONJECTURES, CONJECTURE_KEY, DEFAULT_MODEL, TOP_N, run_benchmark

    parser = argparse.ArgumentParser(description="Compare raw and translated clause embeddings.")
    parser.add_argument("--message", help="Register-clauses JSON file (default: bundled dataset)")
    parser.add_argument("--top-n", type=int, default=TOP_N)
    parser.add_argument("--conjecture", choices=CONJECTURES, default=CONJECTURE_KEY)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument(
        "--retain-variables",
        action="store_true",
        help="Preserve original variable names in normalized conjecture embedding text",
    )
    args = parser.parse_args(argv)
    if args.top_n < 1 or args.batch_size < 1:
        parser.error("--top-n and --batch-size must be at least 1")
    run_benchmark(
        message_path=args.message,
        top_n=args.top_n,
        conjecture_key=args.conjecture,
        model_name=args.model,
        device=args.device,
        batch_size=args.batch_size,
        retain_variables=args.retain_variables,
    )
    return 0
