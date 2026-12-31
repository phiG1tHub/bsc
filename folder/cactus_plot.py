"""Plot solved Adimen problems against per-problem wall-clock time."""

from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.ticker import ScalarFormatter

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "experiments" / "results"
RUNS = [
    ("20261025_203753_937591", "Standard baseline", "#0072B2", "-"),
    ("20261025_213133_993811", "Reduced baseline (pick given 5)", "#D55E00", "--"),
    ("20261124_083316_284688", "Symbol similarity (E funweight)", "#008060", "-."),
]
SOLVED = {
    "Theorem", "Unsatisfiable", "Satisfiable", "CounterSatisfiable",
    "ContradictoryAxioms", "TautologousConclusion",
}


def main():
    fig, ax = plt.subplots(figsize=(9, 5.5), layout="constrained")
    for run, label, color, style in RUNS:
        rows = pd.read_csv(RESULTS / run / "results.csv")
        times = rows.loc[rows["status"].isin(SOLVED), "runtime_seconds"].sort_values()
        limit = rows["timeout"].iat[0]
        ranks = range(1, len(times) + 1)
        ax.plot(ranks, times, color=color, linestyle=style, linewidth=2,
                label=f"{label} · {limit} s limit · {len(times)} solved")
        ax.plot(len(times), times.iloc[-1], "o", color=color, markersize=5)

    ax.set_title("iProver on 1,000 Adimen problems", loc="left", fontweight="bold")
    ax.set_xlabel("Number of problems solved")
    ax.set_ylabel("Wall-clock time per problem (seconds, log scale)")
    ax.set_yscale("log")
    ax.set_yticks([0.5, 1, 2, 5, 10, 15, 30, 60])
    ax.yaxis.set_major_formatter(ScalarFormatter())
    ax.set_xlim(left=0)
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", alpha=0.25)
    ax.legend(loc="upper left", frameon=False)
    fig.savefig(HERE / "cactus_plot.png", dpi=180)
    plt.close(fig)


if __name__ == "__main__":
    main()
