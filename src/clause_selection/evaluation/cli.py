"""Interactive Plotly evaluation for experiment results or a comparison CSV."""

import argparse
from datetime import datetime
from pathlib import Path
from typing import Sequence

from clause_selection.paths import workspace_root


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument(
        "comparison_csv", nargs="?", type=Path, help="Defaults to the newest Adimen comparison."
    )
    inputs.add_argument(
        "--run",
        action="append",
        metavar="[LABEL=]PATH",
        help="A run_config output directory or results.csv. Repeat to compare against the first run.",
    )
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--include-plotlyjs", choices=("cdn", "inline"), default="cdn")
    parser.add_argument(
        "--png", action="store_true", help="Also export PNG files (requires Kaleido)."
    )
    parser.add_argument(
        "--show", action="store_true", help="Open the dashboard with Plotly's renderer."
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        from .plotter import (
            build_figures,
            load_comparison,
            load_runs,
            newest_comparison,
            write_figures,
        )
    except ModuleNotFoundError as exc:
        if exc.name not in {"pandas", "plotly"}:
            raise
        print("Plotting requires the evaluation extra. Run uv sync --extra evaluation.")
        return 1
    root = workspace_root()
    plots = root / "evaluation" / "plots"
    try:
        if args.run:
            results = load_runs(args.run)
            output_dir = args.output_dir or plots / "runs" / datetime.now().strftime(
                "%Y%m%d_%H%M%S_%f"
            )
            for spec in args.run:
                print(f"Input: {spec}")
        else:
            comparison_path = args.comparison_csv or newest_comparison(
                root / "experiments" / "results"
            )
            if comparison_path is None:
                raise ValueError(
                    "No comparison.csv found. Pass its path or use --run [LABEL=]PATH."
                )
            output_dir = args.output_dir or plots / comparison_path.parent.name
            results = load_comparison(comparison_path)
            print(f"Input: {comparison_path}")
        figures = build_figures(results)
        written = write_figures(
            figures,
            output_dir,
            include_plotlyjs=args.include_plotlyjs,
            write_png=args.png,
        )
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"Plotting failed: {exc}")
        return 1
    if args.show:
        figures["dashboard"].show()
    print(f"Problems: {len(results)}")
    print(f"Output: {output_dir}")
    for path in written:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
