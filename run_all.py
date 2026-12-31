import subprocess

RUNS = {

    "symbol_similarity": "symbol_similarity_adimen_1000_queues.json",
     "model2vec_symbol": "model2vec_symbol_adimen_1000_queues.json",
    "baseline_fifo_shortest": "reduced_baseline_adimen_1000.json",

}
slow_runs = {    "minilm_cuda":  "semantic.json",
    "minilm_cpu":  "semantic_cpu.json",}


for config in RUNS.values():
    subprocess.run(["uv", "run", "experiment", "--config", f"configs/{config}"], check=True)
