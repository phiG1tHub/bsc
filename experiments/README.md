# JSON experiments

Run these commands from the repository root with the project Python environment:

```bash
uv run experiment --config configs/baseline.json
uv run --extra semantic experiment --config configs/semantic_cpu.json
```

`reduced_baseline.json` runs only the superposition component, with preprocessing,
instantiation, resolution, and iterative deepening disabled. It explicitly uses
two passive priority queues: FIFO (`+age`) and shortest clause by symbol count
(`-num_symb`), alternating one selection from each (`[1;1]`). It inherits the
baseline's 30-second timeout and 20-problem limit and needs no guidance agent:

```bash
uv run experiment --config configs/reduced_baseline.json
```

To run the 1,000 Adimen problems with the shared ontology and a 60-second timeout:

```bash
uv run experiment --config configs/reduced_baseline_adimen_1000.json
```

This variant finds `*.tstp` files under `testcases_random_whiteBoxTruthTests_20250116`
and sorts them by path. A nonzero `--limit` takes the first N files. Each run
writes its selection to `problems.txt` in a fresh timestamped results directory.

The baseline uses the workspace's Adimen dataset and iProver binary. The semantic
example also starts the packaged agent, waits for it to listen, and stops it
when the experiment ends. Use `configs/semantic.json` for the same run with CUDA.

## Fair native queues with heuristic scores

These three variants use the same 1,000 Adimen problems and 60-second
timeout as `reduced_baseline_adimen_1000.json`. Run them separately:

```bash
uv run experiment --config configs/symbol_similarity_adimen_1000_queues.json
uv run --extra model2vec experiment --config configs/model2vec_symbol_adimen_1000_queues.json
uv run --extra semantic experiment --config configs/hybrid_similarity_adimen_1000_queues.json
```

Each keeps selection inside iProver with `priority_queues` and adds the agent's
score as a third queue:

| Queue | Priority | Picks per cycle |
| --- | --- | --- |
| FIFO | `+age` | 1 |
| Shortest clause | `-num_symb` | 5 |
| Heuristic | `+external_score` | 5 |

The positive FIFO frequency preserves selection fairness: in an ongoing search,
every clause that remains passive is eventually selected, assuming each prover
step and score request completes. This does not guarantee a proof within the
timeout. The queue specification is `[[+age];[-num_symb];[+external_score]]`
with frequencies `[1;5;5]`. External scores are higher-is-better, hence the `+`.
To change the ratio in a child config, replace the full
`runner.interactive_prover_flags` array and keep the FIFO frequency positive.
The agent's `semantic_picks` and `age_picks` apply only to `external_agent`
selection and do not control these native queues.

The symbol config supplies Numberbatch scores; hybrid uses a 0.5 symbol weight
with sentence embeddings; Model2Vec uses a 0.75 symbol weight and 256 PCA
dimensions. Those weights mix scores within the heuristic and are independent
of queue frequencies. Model2Vec loads/distills its cached model using the
agent's normal defaults; the first run may need model downloads. The symbol
and hybrid variants require the local mapping and Numberbatch files.

All three use one prover job at a time and the managed agent's default port.
Run the commands sequentially, or assign distinct `runner.external_port` values
for simultaneous experiments. Native queue selections are performed by iProver,
so the agent's given-clause selection counters do not measure the 1:5:5 ratio.

Preview all defaults and inherited settings without launching anything:

```bash
uv run experiment --config configs/semantic_quick.json --dry-run
```

## Make a variant

Create a file beside `semantic_cpu.json`, such as `my_experiment.json`:

```json
{
  "extends": "semantic_cpu.json",
  "runner": {
    "experiment_label": "semantic-longer-search",
    "timeout": 60,
    "limit": 100
  },
  "agent": {
    "options": {
      "embedding_model": "sentence-transformers/all-mpnet-base-v2",
      "semantic_picks": 3
    }
  }
}
```

Run it with `--config configs/my_experiment.json`. No Python edits
are needed. `fifo.json` demonstrates selecting a different heuristic.

The precedence is **Python defaults → base JSON → child JSON → CLI overrides**.
`--timeout`, `--limit`, `--jobs`, and `--out-dir` can override a file:

```bash
uv run --extra semantic experiment --config configs/semantic_cpu.json --timeout 10 --limit 5
```

Object settings merge; argument arrays replace the inherited array completely.
Use `[]` to clear inherited flags. Use `"agent": null` to disable an inherited
managed agent; also set `"interactive": false` if a base explicitly enabled it.

## Configuration sections

- `runner`: fields from `runner_config.RunnerConfig`. Omitted fields use the
  dataclass defaults. Unknown keys and incorrect JSON types are rejected.
- `agent`: optional `script`, `startup_timeout`, and `options`. Omit this section
  for a baseline run or an externally managed agent. Its presence enables the
  runner's interactive mode unless the file explicitly disables it, which is an error.
- `extends`: one base JSON filename, resolved relative to this file.

Runner paths are relative to the file that declares them, including paths
inherited from a base file. Absolute paths also work. CLI `--out-dir` is relative
to the current working directory. Default paths point into this repository;
the default output directory gets a fresh timestamp on each load.

With no input source configured, the runner uses the Adimen-SUMO `*.tstp`
problems and shared ontology defined in `src/clause_selection/paths.py`.
To run TPTP problems instead, a preset in `configs/` can extend the baseline:

```json
{
  "extends": "baseline.json",
  "runner": {"tptp_root": "../data/TPTP-v9.2.1"}
}
```

TPTP discovery searches `Problems/` for `*.p` files. Set `domain` to restrict
the search to a subdirectory. For a custom dataset, set `problem_root` and
optionally `problem_glob` (defaults to `*.p`). Explicit sources only use a
shared ontology if you also set `knowledge_base`.

`limit: 0` selects all discovered problems. An explicit `problem_list` selects
the listed problems in order, up to the configured limit. The setting names a
file relative to the declaring JSON. Inside the list, paths are relative to the
workspace root. Absolute entries are also accepted.

Prover flags are arrays of argument strings, not shell commands:

```json
{"prover_flags": ["--schedule", "none", "--superposition_flag", "true"]}
```

Agent option names use snake_case: `embedding_batch_size` becomes
`--embedding-batch-size`. Numbers and strings become argument values; `true`
adds a boolean switch and `false` omits it. The agent's own CLI validates its
supported options when it starts. Host, port, and metrics-file arguments are
supplied by the runner; configure `external_ip` and `external_port` (a string)
in the runner section.

Agent `script`, `symbol_mapping_path`, `numberbatch_path`,
`model2vec_model_path`, and `model2vec_vocabulary_path` are resolved relative
to their declaring file. Model IDs and other string options are passed literally.
For a local model in `embedding_model`, use an absolute path.

Each run saves `resolved_config.json` with defaults and inherited values expanded.
Its file paths are relative to the directory containing the snapshot. Resolve
the `log` field in `results.csv` and `rows/*.csv` from the run directory, for
example `run_dir / row["log"]`. Paths in `experiment_meta.csv` and saved problem
lists use the workspace root. In single mode, iProver resolves the generated
ontology include from `--include_path`, which points to the TPTP directory.

Managed agents additionally produce
`agent.log` and `agent_metrics.jsonl`. Before stopping the agent, the runner waits
up to 150 seconds for one metrics record per completed problem, excluding the
startup probe (session 0). Missing records fail the run instead of silently
leaving incomplete metrics. Selection counters can still be zero when a problem
is solved before external clause selection starts.

Use a fresh output directory for each run;
explicit output directories are reused. The paired-comparison workflow remains
available through `uv run --extra semantic compare`.

## Python use and module responsibilities

```python
from dataclasses import replace
from pathlib import Path
from clause_selection.experiments.config_loader import load_config
from clause_selection.experiments.tptp_runner import run_experiment

base = load_config(Path("configs/baseline.json")).runner
quick = replace(base, timeout=5, limit=2)
run_experiment(quick)
```

`run_experiment` executes prover jobs; the JSON CLI owns managed agent startup.

| Module | Responsibility |
| --- | --- |
| `runner_config.py` | Runner dataclass and default paths |
| `config_loader.py` | JSON loading, inheritance, and type conversion |
| `input_validation.py` | Value and filesystem validation |
| `problem_inputs.py` | Problem discovery and ontology wrappers |
| `prover.py` | Prover arguments and subprocess timeout |
| `prover_output.py` | SZS status, statistics, and proof-size parsing |
| `experiment_results.py` | CSVs, metadata, and summaries |
| `tptp_runner.py` | Coordinate a problem and a complete run |
| `agent_process.py` | Shared agent lifecycle helpers |
| `run_config.py` | JSON CLI, overrides, and managed-agent orchestration |

Existing imports of `RunnerConfig` and runner helpers from `tptp_runner` continue
to work. New callers can import helpers from their owning modules.
