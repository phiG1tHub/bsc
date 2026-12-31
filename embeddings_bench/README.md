# Embeddings benchmark

This directory is an independently installable Python package. It contains the
benchmark, its formula helpers, SeVEn translator/parser/optimizer/symbol mappings,
and the default register-clauses JSON dataset. It needs no imports or data files
from the surrounding repository. NumPy and sentence-transformers are declared
installation dependencies; the model is downloaded on first use unless cached.

From the repository root with uv (or use pip in a separate environment):

```sh
uv run --group benchmark embeddings-bench --top-n 10 --conjecture conjecture_three
```

You can copy this entire directory elsewhere and install it with
`python -m pip install /path/to/embeddings_bench`. After installation,
`embeddings-bench` and `python -m embeddings_bench` work from any directory.
From a standalone copy, run `uv run embeddings-bench --help` inside the directory.

Use `--message /path/to/message.json` to override the bundled data. The JSON must
have a non-empty `clauses` list, with `clause_id` and `clause` fields in each entry.
Use `--model` for a model name or local model directory, `--device` for the device,
and `--batch-size` to set the encoding batch size. Run with `--help` for options.

Use `--retain-variables` to preserve original variable names in the normalized
raw conjecture embedding text:

```sh
python -m embeddings_bench --conjecture conjecture_three --retain-variables
```

For example, the raw conjecture keeps `U` and `P` instead of renaming them to
`VAR_0` and `VAR_1`. Raw clauses and translated text already preserve variable
names. Omitting the flag keeps the existing normalization behavior. In Python,
use `run_benchmark(retain_variables=True)`.

The default model is `sentence-transformers/paraphrase-MiniLM-L6-v2`, using the
Torch backend on CPU with batches of 64. The benchmark prints the same four
raw/translated comparisons, selection statistics, and pairwise selection overlap
as the original script. Importing the package does not run the benchmark or load
a model.

The Python API is `embeddings_bench.benchmark.run_benchmark(...)`. It accepts the
same options and an optional `provider` with an `encode(texts)` method returning
normalized vectors. It returns selected clause IDs for each comparison.

## Bundled sources

- `translation/` contains the required modules copied from `seven/src/`, with
  package-relative imports and standalone demo code removed. Translation behavior
  is preserved, including the existing parser's supported formula syntax.
- `clauses.py` contains the formula extraction and normalization helpers copied
  from `src/clause_selection/clause_guidance.py`.
- `data/first_in_message.json` is a copy of
  `tests/resources/adimen_semantic/first_in_message.json`.

The unused embedding-cache path from the original script is removed; neither
`artifacts/embeddings_cache.json` nor SeVEn's generated translation JSON is required.
