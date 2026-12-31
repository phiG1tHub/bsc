import time

import numpy as np
import torch

from clause_selection.paths import load_environment

load_environment()
from model2vec.distill import distill  # noqa: E402
from sentence_transformers import SentenceTransformer  # noqa: E402

device = "cuda" if torch.cuda.is_available() else "cpu"
device = "cpu"
print("device: ", device, flush=True)
model_name = "sentence-transformers/all-MiniLM-L6-v2"  # swap for all-mpnet-base-v2 to compare
backend = "onnx"
model = SentenceTransformer(model_name, device=device, backend="onnx")

text = "This is a sample sentence for embedding."



# Choose a Sentence Transformer model
base_model_name = "sentence-transformers/all-MiniLM-L6-v2"

# Distill an output model with the chosen dimensions
model2 = distill(model_name=base_model_name, pca_dims=256)

# Make embeddings
embeddings = model2.encode(["This is a sample sentence for embedding."])

models = [model, model2]
for (n, m) in enumerate(models):
    if n == 0:
        backend = "onx"
    else:
        backend = "model2Vec"

    # Warm-up: fills GPU/CPU caches, JIT/kernel autotune, first-call overhead
    for _ in range(5000):
        m.encode(text)

    # Measurement
    n_runs = 5000
    latencies_ms = []
    for _ in range(n_runs):
        if device == "cuda":
            torch.cuda.synchronize()
        start = time.perf_counter()
        _ = m.encode(text)
        if device == "cuda":
            torch.cuda.synchronize()
        latencies_ms.append((time.perf_counter() - start) * 1000)

    latencies_ms = np.array(latencies_ms)
    p50, p95, p99 = np.percentile(latencies_ms, [50, 95, 99])
    print(f"{model_name} on {device} and {backend}: p50={p50:.2f}ms  p95={p95:.5f}ms  p99={p99:.2f}ms")
    print(f"mean={latencies_ms.mean():.2f}ms  std={latencies_ms.std():.5f}ms  n={n_runs}")
