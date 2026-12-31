# Plotly comparison plots

Run the examples from the repository root. Set up the plotting environment once.

```bash
uv sync --locked --extra evaluation
```

## Plot one or more run_config runs

Pass the output directory from `uv run experiment` or its `results.csv` directly.

```bash
uv run --extra evaluation plot \
  --run experiments/results/my_baseline --show
```

Repeat `--run` for each additional run. Give each run a unique display label with
`LABEL=PATH` or omit the label to use the directory name.

```bash
uv run --extra evaluation plot \
  --run Baseline=experiments/results/my_baseline \
  --run Numberbatch=experiments/results/my_numberbatch \
  --run "Model 2=experiments/results/my_model/results.csv" \
  --output-dir evaluation/plots/my_comparison
```

Open `dashboard.html` in the output directory. By default, each invocation creates
`evaluation/plots/runs/<timestamp>/`. The plotter reads only `results.csv` from each
run. It requires a unique `problem` and a `status` for each row. Other columns are
optional. Missing or nonnumeric measurements are skipped in the affected plots.

- One run shows status counts and distributions of runtime, superposition given-clause loops and proof size.
- With multiple runs, the first is the reference on the x-axis. Each scatter plot matches problems by name and includes only problems solved by both runs with numeric values for that metric.
- Solved counts and sorted runtime curves use each run's own results. Overlap counts use problems present in every run. Mean loop counts use problems solved by all runs with loop data in every run.

## Work with the merged results in Python

`load_runs` uses a pandas outer merge on the `problem` index. It keeps all CSV
columns under each run label, including fields the dashboard does not plot.

```python
from clause_selection.evaluation.plotter import load_runs

results = load_runs(["Base=experiments/results/my_baseline", "Model=experiments/results/my_model"])
print(results["Base", "runtime_seconds"])
print(results.xs("status", level="field", axis="columns"))
```

## Plot a saved comparison

The positional CSV argument accepts a saved comparison. The plotter discovers
runs from `*_status` columns and uses the first one as the reference. Both input
formats produce the same plots. The combined metric plots replace the separate
files for hardcoded method pairs. If `mapping_percentage` or
`structural_fallback_percentage` is available, the plotter also writes
`guidance_diagnostics.html`.

```bash
uv run --extra evaluation plot \
  experiments/results/adimen_comparison_20260812_092804/comparison.csv
```

With no input arguments, the newest `experiments/results/adimen_comparison_*/comparison.csv` is used. HTML files are written under `evaluation/plots/<run-name>/`.

Both modes support `--show` to open the dashboard, `--include-plotlyjs inline` for self-contained offline HTML and `--png` for additional static images when Kaleido is installed.
