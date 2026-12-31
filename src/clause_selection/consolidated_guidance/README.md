# Consolidated clause guidance

This package brings the implementations in `src/clause_selection/guidance/` and
`src/clause_selection/guidance_impls/callback_guidance.py` into one configurable `Guidance` class. It is an opt-in
implementation: the existing agent entry points and implementations are unchanged.

The consolidation shares clause parsing, registration, conjecture freezing,
passive/active bookkeeping, semantic/age scheduling, simplification, and metrics.
Scoring remains separate from those operations. Existing providers and symbol
scorers are reused rather than copying their model loading or scoring formulas.

## What maps to what

| Existing implementation | Distinguishing behavior | Consolidated setting |
| --- | --- | --- |
| `ClientStateManager.GuidanceForOneProof`, FIFO | Select by passive insertion order | `heuristic="fifo"` |
| `ClientStateManager.GuidanceForOneProof`, structural | Rank by conjecture distance, formula length, birth, then insertion order; alternate with age picks | `heuristic="structural"` |
| `GuidanceWithSentenceEmbeddings` | `EmbeddingHandler` and a background `EmbeddingWorker`; cosine distance to the conjecture centroid | `heuristic="semantic"` |
| `GuidanceWithFutures` | Submit bounded batches per registration through one executor; same sentence scoring | `heuristic="semantic"` |
| `GuidanceWithOptimizedSentenceEmbeddings` | One in-flight batch, coalescing, text-to-clause indexing, vectorized cosine distances | `heuristic="semantic"`; scheduling approach used here |
| `callback_guidance.Tryout` | Experimental future callbacks that update the embedding cache | `heuristic="semantic"`; results consumed by the protocol thread here |
| `GuidanceWithSymbolSimilarity` | Numberbatch symbol weights with `e_funweight`, `min`, `mean`, or `sum` aggregation | `heuristic="symbol_similarity"` with `SymbolSimilarityScorer` |
| `GuidanceWithHybridSimilarity` | Fuse sentence distance with normalized Numberbatch clause weights | `heuristic="hybrid_similarity"` with provider and symbol scorer |
| `GuidanceWithModel2VecSymbolSimilarity` | Same fusion using a distilled model and generic TPTP symbol extraction | `heuristic="model2vec_symbol"` with Model2Vec provider and scorer |

The three sentence implementations and the callback prototype represent different
execution mechanisms for the same heuristic. This package chooses one mechanism;
it does not offer switches to reproduce each historical scheduler's timing.
With asynchronous embeddings, which scores are ready at selection time can affect
ranking. Cached ranking parity is covered by tests; equivalent real-model runtimes
and proof-search results have not been established.

## Files and responsibilities

| File | Responsibility |
| --- | --- |
| `guidance.py` | Immutable configuration and the single implementation of the `IGuidance` lifecycle |
| `scoring.py` | Structural fallback, symbol, sentence, and hybrid scoring policies; no passive queues |
| `embeddings.py` | Text deduplication, conjecture-first bounded batches, one in-flight model call, cache, and completion/error accounting |
| `example.py` | Runnable demonstration with small deterministic vectors; no downloads |
| `tests/unit/test_consolidated_guidance.py` | Ranking comparisons and lifecycle/concurrency regressions |

```mermaid
flowchart LR
    P[Protocol / AgentState] --> G[Guidance: shared lifecycle]
    G --> Q[PassiveQueue per component]
    G --> S[Scoring policy]
    S --> E[Embedding scheduler]
    S --> W[Existing symbol scorer]
    E --> M[Existing embedding provider]
```

## Use the shared API

Run the demonstration from the repository root with the project interpreter:

```bash
uv run python -m clause_selection.consolidated_guidance.example
```

The API matches `IGuidance`:

```python
from clause_selection.consolidated_guidance import Guidance, GuidanceConfig

guidance = Guidance(GuidanceConfig(heuristic="structural"))
try:
    guidance.register(clauses)                    # existing iProver wire dictionaries
    guidance.add_passive(component_id, clause_ids)
    chosen_id = guidance.pop_given(component_id)  # int or None
    if chosen_id is not None:
        guidance.move_to_passive(component_id, [chosen_id])
    guidance.simplified_clauses(component_id, removed_ids)
    metrics = guidance.metrics()
finally:
    guidance.close()
```

For sentence scoring, reuse a provider and a cache belonging to that model:

```python
from clause_selection.embeddings.sentence_transformer_provider import SentenceTransformerProvider

provider = SentenceTransformerProvider(
    model_name="sentence-transformers/all-MiniLM-L6-v2",
    device="cpu", batch_size=64,
)
guidance = Guidance(
    GuidanceConfig(heuristic="semantic", semantic_wait_timeout=5.0),
    provider=provider, embedding_cache={},
)
```

For symbols, reuse `SymbolSimilarityScorer` and its existing mapping and embedding
resources. `Guidance` calls its `for_session()` method to isolate conjecture state:

```python
from clause_selection.guidance.symbol_similarity_scorer import SymbolSimilarityScorer

symbol_template = SymbolSimilarityScorer(
    model_id="numberbatch-adimen", top_n=100, aggregation="e_funweight",
)
symbol_guidance = Guidance(
    GuidanceConfig(heuristic="symbol_similarity"), scorer=symbol_template,
)
hybrid_guidance = Guidance(
    GuidanceConfig(heuristic="hybrid_similarity", symbol_weight=0.5),
    provider=provider, scorer=symbol_template, embedding_cache={},
)
```

For Model2Vec, pass an existing `Model2VecProvider` as `provider` and
`Model2VecSymbolSimilarityScorer(provider)` as `scorer`, with
`heuristic="model2vec_symbol"`. Model loading/distillation remains in the existing
provider. A custom scorer without `for_session()` must be owned by one proof.

To use the existing protocol wrapper without changing `agent/server.py`:

```python
from clause_selection.agent.state import AgentState
from clause_selection.protocol.protocol import ProtocolMachine

state = AgentState(guidance=guidance)
machine = ProtocolMachine(state)
# Feed existing protocol messages through machine.handle(message).
# Close state when the connection finishes.
```

## Selection and lifecycle rules

- Register clauses before adding their IDs to passive queues. Unknown IDs raise
  `KeyError` before any part of that passive operation is applied.
- Identical registrations are allowed. Changing an existing ID's text or features
  raises `ValueError` to prevent stale cached rankings.
- The first selection from a nonempty passive queue freezes all registered
  `conj_dist == 0` target IDs. Later derived clauses do not expand the conjecture.
  An empty selection request leaves conjecture collection open.
- All scores are low-is-good. Sentence scores are cosine distances to the centroid
  of the frozen conjecture clauses. Symbol scores use the supplied scorer's
  aggregation. Hybrid scores are
  `(1 - symbol_weight) * sentence_distance + 2 * symbol_weight * normalized_symbol_score`.
  Missing symbol scores retain sentence scoring. At weight 1, available symbol
  scores can be installed before sentence embeddings arrive.
- The common `PassiveQueue` alternates scored picks with age picks. An unscored
  pick uses structural fallback. FIFO uses age picks exclusively.
- Registration never waits for a sentence model call. At selection time, a
  configured wait applies when a scored pick has no live scored candidate, even
  if the conjecture embedding is already cached. Age picks do not wait.
- Provider exceptions and incorrect vector counts are counted as failed batches;
  proof search continues through structural fallback. Completed scores update
  every component containing that clause.
- `close()` is idempotent. It abandons queued work and waits for the in-flight
  model call to finish, so a provider that never returns can delay shutdown.
  Mutations after close raise `RuntimeError`; metrics remain readable.

## Defaults and compatibility

| Setting | Default |
| --- | --- |
| Heuristic | `structural` |
| Scored/structural picks : age picks | 5 : 1 |
| Embedding batch size | 16 |
| Batch coalescing delay | 0 seconds |
| Selection wait timeout | 0 seconds |
| Hybrid symbol weight | 0.5; 0.75 for `model2vec_symbol` |

Use `semantic_batch_size` for the agent's `semantic_submit_batch_size` value.
Provider-internal encoding batch size is a separate setting.

The cache is keyed by normalized formula text and must be scoped to one model.
Share it across sessions only when the provider/model is the same. Concurrent
sessions should use the existing `LockedEmbeddingProvider` (or equivalent) to
serialize access to a shared model.

Metrics retain the existing key names. `semantic_selections` includes selections
by symbol and hybrid scores. Structural fallback percentage excludes scheduled
age picks. Hybrid scoring counters count unique scored formula texts rather than
clause IDs; duplicate formulas reuse a score. Structural and FIFO modes report
zero embedding activity.

## Validation

```bash
uv run pytest -q tests/unit/test_consolidated_guidance.py
```

The tests require no model downloads and compare cached rankings with the existing
sentence, futures, optimized, symbol, hybrid, and Model2Vec implementations. They
also cover component isolation, deletion/reactivation, age scheduling, frozen
targets, scorer session isolation, bounded batches, duplicate texts, blocked
providers, waiting for candidate embeddings, and embedding failures.
