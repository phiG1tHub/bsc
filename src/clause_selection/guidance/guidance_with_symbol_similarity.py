from typing import Any, Optional

from clause_selection.clause_guidance import ClauseFeatures, PassiveQueue, extract_formula_string
from clause_selection.guidance.i_guidance import IGuidance
from clause_selection.guidance.passive_scoring import structural_score
from clause_selection.guidance.symbol_similarity_scorer import SymbolSimilarityScorer


class GuidanceWithSymbolSimilarity(IGuidance):

    def __init__(self, scorer: SymbolSimilarityScorer,
                 semantic_picks: int,
                 age_picks: int,
                 verbose: bool,
                 trace:bool) -> None:

        self.scorer = scorer
        # passive queue attributes
        self.semantic_picks = semantic_picks
        self.age_picks = age_picks
        # debug attributes
        self.verbose = verbose
        self.trace = trace

        # passive and active
        self.passive_queues_by_component_id = {}
        self.active: dict[int, set[int]] = {}
        # clause feature records
        self.records = {}

        # conjecture i.e. target clause collection
        self.target_ids: set[int] = set()
        self.target_ids_frozen = False
        self.target_text: Optional[str] = None
        # scoring lifecycle
        self.symbol_scores: dict[int, float] = {}
        self.pending_score_ids: set[int] = set()
        self.score_attempted_ids: set[int] = set()
        # metrics
        self.counts = {
            "count_clauses_with_conj_dist_0" : 0
        }
        self.selection_counts = {
            "semantic": 0,
            "structural_fallback": 0,
            "age": 0,
            "age_fallback": 0,
        }

    def register(self, clauses: list[dict[str, Any]]) -> None:
        for clause in clauses:
            record= self._create_record(clause)
            self._trace(f"[guidance] clause {record.clause_id}: {record.raw_text} ")
            self.records[record.clause_id] = record
            if record.conj_dist == 0:
                self.counts["count_clauses_with_conj_dist_0"] += 1
                self._trace(f"[guidance] count_clauses_with_conj_dist_0: {self.counts["count_clauses_with_conj_dist_0"]}")
            if record.conj_dist == 0 and not self.target_ids_frozen and record.clause_id not in self.target_ids:
                self.target_ids.add(record.clause_id)


    def add_passive(self, component_id: int, clause_ids: list[int]) -> None:
        passive_queue = self._queue(component_id)

        for clause_id in clause_ids:
            record = self.records[clause_id]
            if record is None:
                raise Exception("Protocol error")
            if clause_id not in self.symbol_scores and clause_id not in self.score_attempted_ids:
                self.pending_score_ids.add(clause_id)
            passive_queue.add(record, self.symbol_scores.get(clause_id))

    def move_to_passive(self, component_id: int, clause_ids: list[int]) -> None:
        active = self.active.setdefault(component_id, set())
        for clause_id in clause_ids:
            active.discard(clause_id)
        self.add_passive(component_id, clause_ids)

    def simplified_clauses(self, component_id: int, clause_ids: list[int]) -> None:
        queue = self.passive_queues_by_component_id.get(component_id)
        active = self.active.get(component_id)
        for clause_id in clause_ids:
            if queue is not None:
                queue.discard(clause_id)
            if active is not None:
                active.discard(clause_id)

    def pop_given(self, component_id: int) -> Optional[int]:
        self._freeze_target()
        self._score_available_records()
        passive_queue = self._queue(component_id)
        clause_id = passive_queue.pop_best()

        if clause_id is not None:
            self.active.setdefault(component_id, set()).add(clause_id)

            source = passive_queue.last_selection_source
            if source is not None:
                self.selection_counts[source] += 1

        return clause_id

    def scores(self, clause_ids: list[int]) -> list[float]:
        if not clause_ids:
            return []
        # Score requests need not be accompanied by passive_clauses messages.
        for clause_id in clause_ids:
            if clause_id not in self.records:
                raise KeyError(f"clause {clause_id} was not registered")
        self.pending_score_ids.update(
            clause_id for clause_id in clause_ids
            if clause_id not in self.score_attempted_ids
        )
        self._freeze_target()
        self._score_available_records()
        return [
            -self.symbol_scores[clause_id]
            if clause_id in self.symbol_scores
            else structural_score(self.records[clause_id])
            for clause_id in clause_ids
        ]

    def metrics(self) -> dict[str, Any]:
        guided_opportunities = (
            self.selection_counts["semantic"]
            + self.selection_counts["structural_fallback"]
        )
        fallback_percentage = (
            100.0
            * self.selection_counts["structural_fallback"]
            / guided_opportunities
            if guided_opportunities
            else 0.0
        )
        return {
            "given_clause_selections": sum(self.selection_counts.values()),
            "semantic_selections": self.selection_counts["semantic"],
            "structural_fallback_selections": self.selection_counts["structural_fallback"],
            "age_selections": self.selection_counts["age"],
            "age_fallback_selections": self.selection_counts["age_fallback"],
            "structural_fallback_percentage": fallback_percentage,
            "semantic_wait_count": 0,
            "semantic_wait_timeout_count": 0,
            "semantic_wait_seconds": 0.0,
            "embedding_batch_count": 0,
            "embedding_text_count": 0,
            "embedding_error_count": 0,
            "embedding_cache_hit_count": 0,
            "target_fingerprint": self.scorer.target_fingerprint or "",
            "target_symbol_count": self.scorer.target_symbol_count,
            "mapped_target_symbol_count": self.scorer.mapped_target_symbol_count,
            "embedded_target_symbol_count": self.scorer.embedded_target_symbol_count,
            "mapping_percentage": self.scorer.mapping_percentage,
            "embedded_mapping_percentage": self.scorer.embedded_mapping_percentage,
        }

    def close(self) -> None:
        pass

    def _create_record(self, clause):
        features = clause["clause_features"]
        raw_text = clause["clause"]
        extracted, _ = extract_formula_string(raw_text)
        return ClauseFeatures(
            clause_id=clause["clause_id"],
            basic_clause_id=features.get("basic_clause_id", clause["clause_id"]),
            raw_text=raw_text,
            embedding_text=extracted,
            conj_dist=features.get("conj_dist", -1),
            born=features.get("born", 0),
            horn=features.get("horn", False),
            epr=features.get("epr", False)
        )

    def _queue(self, component_id: int) -> PassiveQueue:
        queue_for_component = self.passive_queues_by_component_id.get(component_id)
        if queue_for_component is None:
            queue_for_component = PassiveQueue(self.semantic_picks, self.age_picks)
            self.passive_queues_by_component_id[component_id] = queue_for_component
        return queue_for_component

    def _trace(self, param) -> None:
        if self.verbose and self.trace:
            print(param, flush=True)

    def _freeze_target(self) -> None:
        if self.target_ids_frozen:
            return

        self.target_ids_frozen = True

        target_records = sorted(
            (self.records[clause_id] for clause_id in self.target_ids if clause_id in self.records),
            key=lambda record: (record.born, record.clause_id),
        )
        # todo remove unnecessay clause text extraction
        self.target_text = "\n".join(
            record.embedding_text for record in target_records
        )

        prepared = self.scorer.prepare_target(self.target_text)
        if not prepared:
            self._trace("[guidance] no mappings for conjecture clauses ; using structural fallback")
        if self.target_text and prepared:
            self._score_available_records()

    def _score_available_records(self) -> None:
        for clause_id in tuple(self.pending_score_ids):
            record = self.records.get(clause_id)

            if record is None:
                self.pending_score_ids.discard(clause_id)
                continue

            score = self.scorer.score_clause(record.embedding_text)

            self.pending_score_ids.discard(clause_id)
            self.score_attempted_ids.add(clause_id)

            if score is not None:
                self._assign_symbol_score(record, score)

    def _assign_symbol_score(
            self,
            record: ClauseFeatures,
            score: float,
    ) -> None:
        self.symbol_scores[record.clause_id] = score

        for passive_queue in self.passive_queues_by_component_id.values():
            passive_queue.update_semantic(record, score)

    # @staticmethod
    # def _extract(raw_text: str) -> str:
    #     return extract_clause(raw_text)