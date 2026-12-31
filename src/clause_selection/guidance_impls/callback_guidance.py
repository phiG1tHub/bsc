import concurrent
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from typing import Any, Optional

from clause_selection.clause_guidance import (
    ClauseFeatures,
    EmbeddingProvider,
    PassiveQueue,
    Vector,
    _centroid,
    cosine_distance,
    normalize_clause_text,
)
from clause_selection.guidance.i_guidance import IGuidance


class Tryout(IGuidance):
    def __init__(
            self,
            provider: EmbeddingProvider,
            embedding_cache: dict[str, Vector] | None = None,
            semantic_picks: int = 5,
            age_picks: int = 1,
            semantic_batch_size: int = 128,
    ) -> None:
        print("initializing GuidanceWithSentenceEmbeddings")
        self.provider = provider
        self.semantic_picks = semantic_picks
        self.age_picks = age_picks

        # passive and active
        self.passive_queues_by_component_id: dict[int, PassiveQueue] = {}
        self.active: dict[int, set[int]] = {}
        # clause feature records
        self.records: dict[int, ClauseFeatures] = {}

        self.target_is_set = False
        self.target_ids: set[int] = set()
        self.target: Optional[Vector] = None
        self.target_texts  = []

        self.embeddings_by_text = (embedding_cache if embedding_cache is not None else {})
        self.embeddingtext_by_id = {}
        self.records_by_id = {}
        self.scores_by_id = {}
        self.pending_texts: set[str] = set()
        self.pending_ids: set[int] = set()


        self.selection_counts = {
            "semantic": 0,
            "structural_fallback": 0,
            "age": 0,
            "age_fallback": 0,
        }

        self._executer = ThreadPoolExecutor(max_workers=1)
        self._closed = False
        self.futures = []


        self.semantic_scores: dict[int, float] = {}
        self.stats= {
            "given_clause_selections" : 0,
            "semantic_selections": 0,
            "structural_fallback_selections": 0,
            "age_selections": 0,
            "age_fallback_selections": 0,

            "embedding_batch_count": 0,
            "embedding_text_count": 0,
            "embedding_error_count": 0,
            "embedding_cache_hit_count": 0,
        }

        self.semantic_batch_size = semantic_batch_size
        self.semantic_wait_count = 0
        self.semantic_wait_timeout_count = 0
        self.semantic_wait_seconds = 0


    def register(self, clauses: list[dict[str, Any]]) -> None:
        new_texts: list[str] = []

        for clause in clauses:
            record, _ = self._create_record(clause)
            self.records[record.clause_id] = record
            self.pending_ids.add(record.clause_id)
            self.embeddingtext_by_id[record.clause_id] = record.embedding_text
            text = record.embedding_text
            if text in self.embeddings_by_text:
                self.stats["embedding_cache_hit_count"] += 1

            elif record.conj_dist == 0 and not self.target_is_set and record.clause_id not in self.target_ids:
                self.target_ids.add(record.clause_id)
                if text not in self.target_texts:
                    self.target_texts.append(text)
                    self.pending_texts.add(text)
            elif text not in self.pending_texts:
                new_texts.append(text)
                self.pending_texts.add(text)
                self.pending_ids.add(record.clause_id)

        if not new_texts:
            return
        if self.target_texts and not self.target_is_set:
            new_texts = self.target_texts + new_texts

        for offset in range(0, len(new_texts), self.semantic_batch_size):
            texts = new_texts[offset:offset + self.semantic_batch_size]
            future: concurrent.futures.Future = self._executer.submit(self.provider.encode, texts)
            future.add_done_callback(partial(self._add_embedding_to_dict, texts))
            self.stats["embedding_text_count"] += len(texts)
            self.stats["embedding_batch_count"] += 1


    def add_passive(self, component_id: int, clause_ids: list[int]) -> None:
        self._set_target()
        self._score_available()

        passive_queue = self._queue(component_id)
        for clause_id in clause_ids:
            record = self.records.get(clause_id)
            if record is None:
                raise KeyError(f"clause {clause_id} was not registered")
            passive_queue.add(record,None)


    def move_to_passive(self, component_id: int, clause_ids: list[int]) -> None:
        active = self.active.setdefault(component_id, set())
        for clause_id in clause_ids:
            active.discard(clause_id)
        self.add_passive(component_id, clause_ids)


    def pop_given(self, component_id: int) -> Optional[int]:
        self.stats["given_clause_selections"] += 1
        queue_for_component = self._queue(component_id)
        best = queue_for_component.pop_best()
        src = queue_for_component.last_selection_source
        self.selection_counts[src] += 1

        if best is not None:
            self.active.setdefault(component_id, set()).add(best)
        return best


    def simplified_clauses(self, component_id: int, clause_ids: list[int]) -> None:
        queue = self.passive_queues_by_component_id.get(component_id)
        active = self.active.get(component_id)
        for clause_id in clause_ids:
            if queue is not None:
                queue.discard(clause_id)
            if active is not None:
                active.discard(clause_id)


    def metrics(self) -> dict[str, Any]:
        return {"given_clause_selections": sum(self.selection_counts.values()),
                "semantic_selections": self.selection_counts["semantic"],
                "structural_fallback_selections": self.selection_counts["structural_fallback"],
                "age_selections": self.selection_counts["age"],
                "age_fallback_selections": self.selection_counts["age_fallback"],
                "structural_fallback_percentage": 0,
                "semantic_wait_count": self.semantic_wait_count,
                "semantic_wait_timeout_count": self.semantic_wait_timeout_count,
                "semantic_wait_seconds": self.semantic_wait_seconds,
                "embedding_cache_hit_count": self.stats["embedding_cache_hit_count"],
                "embedding_batch_count": self.stats["embedding_batch_count"],
                "embedding_text_count": self.stats["embedding_text_count"],
                "embedding_error_count": 0,
                }


    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._executer.shutdown(wait=True)


    def _add_embedding_to_dict(self,texts,future) -> None:
        for embedding, text in zip(future.result(),texts):
            self.embeddings_by_text[text] = embedding
            self.pending_texts.discard(text)

    def _create_record(self, clause: dict[str, Any]):
        features = clause["clause_features"]
        raw_text = clause["clause"]
        embedding_text, extracted = normalize_clause_text(raw_text)

        return ClauseFeatures(
            clause_id=clause["clause_id"],
            basic_clause_id=features.get("basic_clause_id", clause["clause_id"]),
            raw_text=raw_text,
            embedding_text=embedding_text,
            conj_dist=features.get("conj_dist", -1),
            born=features.get("born", 0),
            horn=features.get("horn", False),
            epr=features.get("epr", False)
        ), extracted

    def _queue(self, component_id: int) -> PassiveQueue:
        queue_for_component = self.passive_queues_by_component_id.get(component_id)
        if queue_for_component is None:
            queue_for_component = PassiveQueue(self.semantic_picks, self.age_picks)
            self.passive_queues_by_component_id[component_id] = queue_for_component
        return queue_for_component

    def _active(self, component_id: int) -> set[int]:
        active = self.active.get(component_id)
        if active is None:
            active = set()
            self.active[component_id] = active
        return active

    def _set_target(self) -> None:
        if self.target_is_set:
            return
        if not self.target_ids or not self.target_texts:
            return
        if not set(self.target_texts).isdisjoint(self.pending_texts):
            return
        target_vectors: list[Vector] = []
        for clause_id in sorted(self.target_ids):
            record = self.records.get(clause_id)
            if record is None:
                raise RuntimeError(f"target clause {clause_id} was not registered")
            embedding = self.embeddings_by_text.get(record.embedding_text)
            if embedding is None:
                raise RuntimeError(
                    f"target clause {clause_id} has no computed embedding"
                )
            target_vectors.append(embedding)

        self.target = _centroid(target_vectors)
        self.target_is_set = True

    def _score_available(self):
        if not self.target_is_set:
            return
        copy = self.pending_ids.copy()
        for clause_id in copy:
            record = self.records.get(clause_id)
            embedding = self.embeddings_by_text.get(record.embedding_text)
            if embedding is None:
                continue
            score = cosine_distance(embedding, self.target)
            self.semantic_scores[clause_id] = score
            self.pending_ids.discard(clause_id)
            for queue in self.passive_queues_by_component_id.values():
                queue.update_semantic(record, score)
