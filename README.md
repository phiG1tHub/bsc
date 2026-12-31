# Clause selection for iProver

Run and compare clause selection heuristics on TPTP and Adimen-SUMO problems.
The Python package lives in `src/clause_selection/`. Run commands from the
repository root with uv and Python 3.14.

## Quick start

```bash
uv sync --locked
uv run pytest
uv run experiment --config configs/semantic_quick.json --dry-run
```

The default development environment includes pytest, Ruff and the plotting
dependencies. A dry run expands the JSON configuration without launching the
prover or loading a model. In PyCharm, select `.venv/bin/python`.

| Task | Command |
| --- | --- |
| Install runtime dependencies only | `uv sync --locked --no-dev` |
| Install all local models' dependencies and benchmark tools | `uv sync --locked --all-extras --all-groups` |
| Start the structural agent | `uv run agent --clause-heuristic structural` |
| Run a baseline problem | `uv run experiment --config configs/baseline.json --limit 1` |
| Run with FIFO guidance | `uv run experiment --config configs/fifo.json --limit 1` |
| Use local sentence embeddings | `uv run --extra semantic experiment --config configs/semantic_quick.json` |
| Run the Model2Vec preset | `uv run --extra model2vec experiment --config configs/model2vec_symbol_adimen_1000_queues.json --limit 1` |
| Plot a saved run | `uv run --extra evaluation plot --run experiments/results/RUN_DIRECTORY` |
| Run the independent benchmark | `uv run --group benchmark embeddings-bench --help` |

The `semantic` extra installs PyTorch and ONNX support. Embedding scripts and
Rigel tools read the gitignored `.env` in the repository root automatically.
Shell and PyCharm environment variables take precedence. Set `HF_HUB_OFFLINE=1`
to use cached models only or `HF_HUB_OFFLINE=0` to allow downloads. Set `HF_TOKEN`
if a download requires authentication. For remote embeddings, set `RIGEL_API_KEY` and
use `--embedding-backend api` with the agent. Only select the API backend when
the clause text may be sent to that service.

If agent startup fails or times out, `experiment` and `compare` print the path
to `agent.log` and up to 50 recent lines (32 KiB). The full output stays in
the run directory.

Use `uv add` for runtime dependencies, `uv add --dev` for development tools,
and `uv add --optional semantic` for dependencies specific to that feature.
Commit both `pyproject.toml` and `uv.lock` when dependencies change.

## Dev containers

Open the [default CPU configuration](.devcontainer/devcontainer.json) on
Linux, macOS or Windows with Docker set to Linux containers. Rebuild the
container if you previously used the host driver mounts. Both configurations
target `linux/amd64` because iProver includes an x86-64 Linux clausifier.
Apple Silicon needs AMD64 emulation, which can affect benchmark timings.

The quick start uses CPU. To run the full CPU preset inside the container, use

```bash
uv run --extra semantic experiment --config configs/semantic_cpu.json
```

For CUDA, select the [NVIDIA configuration](.devcontainer/nvidia/devcontainer.json).
It requests `--gpus=all` and requires Docker GPU support. On Linux, configure
the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html).
On Windows, use [Docker Desktop with WSL 2 and a supported NVIDIA driver](https://docs.docker.com/desktop/features/gpu/).
Check GPU access and run the matching CUDA preset inside that container with

```bash
nvidia-smi -L
uv run --extra semantic experiment --config configs/semantic.json
```

The CPU preset inherits the CUDA preset and changes only `embedding_device`.

## Inputs and outputs

- The runner looks for each iProver executable in `iprover/` first, then in
  the devcontainer's `/opt/iprover/`. For local runs, keep the full contents
  of iProver's `iprover-build/` together in `iprover/`. First-order Adimen
  problems require `VClausifier/` alongside the executable.
- Experiments default to Adimen-SUMO using the checked-in
  `data/testcases_random_whiteBoxTruthTests_20250116/` directory and
  `data/adimen.sumo.tstp`. The runner sorts the `*.tstp`
  problems by path and includes the shared ontology in each run.
- TPTP is optional. Set `runner.tptp_root` in a [preset](configs/) to use a
  TPTP installation with `Problems/` and `Axioms/`. Explicit paths resolve
  relative to the JSON file that declares them.
- Runs go to `experiments/results/` and plots to `evaluation/plots/`.
  Local model exports go in `artifacts/models/`. The agent can start without
  `artifacts/embeddings_cache.json` and uses it only for a matching model ID.
  Run `python scripts/create_embedding_cache.py` to rebuild it from the Adimen
  fixture using the model in `configs/semantic.json`. The local semantic agent
  reuses new clause embeddings in memory across problems until it exits.
  Each problem computes its own conjecture and scores.
- Editable installs use the checkout for default data paths. Wheel installs
  use the working directory. Set `CLAUSE_SELECTION_ROOT` to override either.
- [embeddings_bench](embeddings_bench/README.md) has its own build configuration,
  CLI and data. It can be installed from a copy of that directory alone.

See the [command reference](docs/command-reference.md), [experiment guide](experiments/README.md),
[plotting guide](evaluation/README.md) and [test guide](tests/README.md).

## Reproducing experiments

Each run writes:

- `results.csv` records wall time, SZS status, prover time, proof-clause count, inference counters, and the log path relative to the run directory.
- `experiment_meta.csv` records command templates and flags, problem-list/prover/runner SHA-256 hashes, Git revisions and dirty state, platform, Python version, and optional experiment/agent labels. Paths in metadata and problem lists are relative to the workspace root.
- `logs/`: full prover output used for status and statistic extraction.
- `agent_metrics.jsonl` metrics that are collected from the various heuristics
- `agent.log`
- `resolved_config.json`
### Adimen-SUMO WhiteBoxTruthTests

The bundled parameter-tuning set contains 1,000 conjecture-only `.tstp` files. The comparison runner adds the shared ontology to every problem and compares four methods:

- `baseline`: non-interactive iProver with its internal passive queue and the same calculus flags as the guided arms.
- `fifo`: interactive iProver using the external agent's first-in, first-out passive queue.
- `semantic`: sentence-transformer similarity between the conjecture and full clause text.
- `symbol_similarity`: the `symbol_meaning_proof_guidance` Numberbatch method, using mapped conjecture symbols and E-style `FunWeight` scoring. The default is top-100, one of the original E experiment settings; override it with `--symbol-top-n`.

All methods use the same frozen problem list, timeout, and core iProver calculus options. The runner starts and stops each guided agent automatically; the baseline removes interactive mode and `external_agent` only.

For every symbol-similarity connection, the agent reconstructs that problem's conjecture from iProver's `conj_dist == 0` clauses and creates fresh session state. It computes the complete Numberbatch word-to-conjecture cosine map first, maps those values back to Adimen symbols in the original stable tie order, and only then keeps top-N. Raw similarity is high-is-good. The default `e_funweight` aggregation mirrors the original E expression `FunWeight(ConstPrio,1000,1,1,1,1,...)`: a selected symbol occurrence costs `int(1000 * (1 - similarity))`, an unlisted symbol occurrence costs 1000, and a variable occurrence costs 1. Lower clause totals are selected first. The earlier `min`, `mean`, and `sum` aggregations remain available through `--symbol-score-aggregation` for ablations.

Semantic guidance submits batches of up to 16 texts by default. Adjust the batch size, wait time and fallback deadline with `--semantic-submit-batch-size`, `--semantic-batch-wait-seconds` and `--semantic-wait-timeout`. Start with a short pilot and check the semantic selection and fallback counts in the agent metrics.

```bash
uv run --extra semantic compare \
  --timeout 60 --limit 10 --jobs 1
```

The comparison directory contains `baseline/`, `fifo/`, `semantic/`, and `symbol_similarity/` with complete independent experiment results, plus:

- `comparison_problems.txt`: the frozen shared problem set.
- `comparison.csv`: aligned statuses, runtimes, proof sizes, inference counters, symbol mapping coverage, semantic structural-fallback percentage, and runtime deltas.
- `comparison_summary.csv`: solved totals, problems solved by only one method, aggregate symbol mapping percentage, and aggregate semantic structural-fallback percentage.
- `fifo/agent_metrics.csv`, `semantic/agent_metrics.csv`, and `symbol_similarity/agent_metrics.csv`: selection counts and mapping numerators/denominators for every problem.

`symbol_similarity_mapping_percentage` is `100 * mapped unique conjecture symbols / all unique conjecture symbols`. `semantic_structural_fallback_percentage` is `100 * structural fallback selections / (semantic selections + structural fallback selections)`; scheduled age selections are reported separately and excluded.

The default is the 1,000-case parameter-tuning split from January 2025. To run the disjoint 1,000-case evaluation split:

```bash
uv run --extra semantic compare \
  --problem-root symbol_meaning_proof_guidance/testcases_random_whiteBoxTruthTests_20250509 \
  --timeout 60 --limit 0 --jobs 1
```

Generated files in each run's `inputs/` directory contain the conjecture followed by a TPTP `include(...)` of the shared ontology. The ontology itself is not copied 1,000 times. Its path and SHA-256 hash are recorded in `experiment_meta.csv`.
