# Testing

Run from the repository root. The default development group includes the plotting
dependencies needed by the evaluation tests. The socket tests use loopback.
The baseline integration check requires an iProver executable.

```bash
uv run pytest
uv run pytest -v tests/unit/test_guidance.py
uv run pytest tests/experiments tests/evaluation
RUN_REAL_MODEL_TESTS=1 uv run --extra semantic pytest tests/integration
IPROVEROPT="$HOME/.local/bin/iproveropt" uv run --no-dev python -m unittest -v tests.integration.test_baseline_smoke
```

The sentence-transformer command loads MiniLM and may download the model on the first run.
Use `HF_HUB_OFFLINE=1` to restrict the test to locally cached models.
The baseline smoke test creates two synthetic Adimen-style problems and a
shared ontology. It checks that `--limit 1` produces one unsatisfiable result
without a TPTP installation. It uses `IPROVEROPT` if set, otherwise it tries
`/usr/local/bin/iproveropt` and skips if that executable is missing.
The first-order variant also requires `VClausifier/vclausify_rel` alongside
the resolved executable and skips when only the standalone binary is available.
Keep test modules under `tests/` and use the pattern `test_<behavior_or_module>.py`.

The default devcontainer image builds iProver from source using the official
`ocaml/opam` build image and sets `IPROVEROPT`. The build still requires network
access to download opam packages and the iProver source.
Regular CI uses the prebuilt iProver bundle on the runner and mounts it in
the lighter `base` image. CI requires an executable Vampire clausifier and
checks that iProver uses it for the first-order problem. To build the full image and run the
smoke test against its built-in iProver, manually run the **CI** workflow with
`workflow_dispatch` (select the branch to test). GitHub requires the workflow
to exist on the default branch before it can be manually dispatched.
