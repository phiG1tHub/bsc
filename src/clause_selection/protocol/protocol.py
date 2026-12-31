from dataclasses import dataclass
from enum import Enum, auto
from typing import Any, List, Optional

from clause_selection.guidance import IGuidance

Tag = str
JSON = dict[str, Any]
TRACE_PROTOCOL = False

class ProtocolPhase(Enum):
    IDLE = auto()
    WAITING_FOR_SERVER_QUERIES_START = auto()
    WAITING_FOR_FIRST_EVALUATION = auto()
    WAITING_FOR_SAT_RESULT = auto()
    WAITING_FOR_SECOND_EVALUATION = auto()


class RequestKind(Enum):
    GIVEN_CLAUSE = auto()
    SCORES = auto()


@dataclass
class PendingRequest:
    kind: RequestKind
    component_id: int
    clause_ids: List[int]
    selected_clause: Optional[int] = None
    inline_clauses: Optional[List[str]] = None


class ProtocolError(RuntimeError):
    pass



class ProtocolMachine:
    # Enum 5% Defense
    def __init__(self, state: IGuidance, verbose: bool = False) -> None:
        self.state = state
        self.phase = ProtocolPhase.IDLE
        self.pending_request: Optional[PendingRequest] = None
        self.verbose = verbose

    def handle(self, message: JSON) -> List[JSON]:
        tag: Tag = message.get("tag", "")
        if self.verbose and TRACE_PROTOCOL:
            print(f"\n=== process tag: {tag} ===", flush=True)
        if not isinstance(tag, str):
            raise ProtocolError("Message has no string tag")

        self._trace(f"received {tag} in {self.phase.name}")

        if self._handle_bookkeeping(message):
            return []

        if tag == "szs_result_out":
            print(f"SZS: {message}", flush=True)
            return []

        if tag in {"proof_out", "given_clause"}:
            self._trace(f"ignoring informational message {message}")
            return []

        if self.phase is ProtocolPhase.IDLE:
            return self._handle_idle(message)

        if self.phase is ProtocolPhase.WAITING_FOR_SERVER_QUERIES_START:
            return self._handle_query_start(message)

        if self.phase is ProtocolPhase.WAITING_FOR_FIRST_EVALUATION:
            return self._handle_first_evaluation(message)

        if self.phase is ProtocolPhase.WAITING_FOR_SAT_RESULT:
            return self._handle_sat_result(message)

        if self.phase is ProtocolPhase.WAITING_FOR_SECOND_EVALUATION:
            return self._handle_second_evaluation(message)

        raise ProtocolError(f"Unhandled protocol phase: {self.phase}")

    def make_query_server_query(self):
        # todo make use of the queries
        pass

    def _handle_bookkeeping(self, message: JSON) -> bool:
        tag = message["tag"]

        if tag == "register_clauses":
            clauses = message.get("clauses", [])
            self.state.register(clauses)

            self._trace(
                f"registered {len(clauses)} clauses"
            )
            return True

        if tag in {"passive_clauses", "moved_from_active_to_passive"}:
            component_id = int(message["component_id"])
            clause_ids = [
                int(clause_id)
                for clause_id in message.get("clause_ids", [])
            ]

            if tag == "moved_from_active_to_passive":
                self.state.move_to_passive(component_id, clause_ids)
                self._trace(
                    f"component {component_id}: moved from active to passive {clause_ids}"
                )
                return True

            self.state.add_passive(component_id, clause_ids)
            self._trace(
                f"component {component_id}: added passive IDs {clause_ids}"
            )
            return True
        if tag == "simplified_clauses":
            component_id = int(message["component_id"])
            clause_ids = [
                int(clause_id)
                for clause_id in message.get("clause_ids", [])
            ]

            self.state.simplified_clauses(component_id, clause_ids)
            self._trace(
                f"component {component_id}: simplified clauses {clause_ids}"
            )
            return True
        return False

    def _handle_idle(self, message: JSON) -> list[JSON]:
        tag = message["tag"]

        if tag == "given_clause_req":
            component_id = int(message["component_id"])
            selected = self.state.pop_given(component_id)

            self.pending_request = PendingRequest(
                kind=RequestKind.GIVEN_CLAUSE,
                component_id=component_id,
                clause_ids=[] if selected is None else [selected],
                selected_clause=selected,
            )
            self.phase = ProtocolPhase.WAITING_FOR_SERVER_QUERIES_START
            return []

        if tag == "scores_req":
            clause_ids = [
                int(clause_id)
                for clause_id in message.get("clause_ids", [])
            ]

            self.pending_request = PendingRequest(
                kind=RequestKind.SCORES,
                component_id=int(message["component_id"]),
                clause_ids=clause_ids,
                inline_clauses=message.get("clauses"),
            )
            self.phase = ProtocolPhase.WAITING_FOR_SERVER_QUERIES_START
            return []

        raise self._unexpected(message["tag"])

    def _handle_query_start(self, message: JSON) -> list[JSON]:
        self._require_tag(message, "server_queries_start")
        # todo make use of the queries
        return self._finish_request()


####################################################################################################
####################################################################################################
        pending = self._require_pending()

        # No SAT evaluation is useful for an empty request.
        if not pending.clause_ids:
            return self._finish_request()

        self.phase = ProtocolPhase.WAITING_FOR_FIRST_EVALUATION
        return [self._evaluation_request()]

    def _handle_first_evaluation(self, message: JSON) -> list[JSON]:
        self._require_tag(message, "cls_sat_eval_gr_res")

        self.phase = ProtocolPhase.WAITING_FOR_SAT_RESULT
        return [{"tag": "sat_solver_exec_req"}]

    def _handle_sat_result(self, message: JSON) -> list[JSON]:
        self._require_tag(message, "sat_solver_exec_res")

        result = message.get("result")
        if result == "sat":
            self.phase = ProtocolPhase.WAITING_FOR_SECOND_EVALUATION
            return [self._evaluation_request()]

        if result == "unsat":
            # Complete the outstanding request so iProver is not left
            # waiting, then allow subsequent SZS/proof messages.
            return self._finish_request()

        raise ProtocolError(f"Unknown SAT result: {result!r}")

    def _handle_second_evaluation(self, message: JSON) -> list[JSON]:
        self._require_tag(message, "cls_sat_eval_gr_res")
        return self._finish_request()

    def _evaluation_request(self) -> JSON:
        pending = self._require_pending()
        return {
            "tag": "cls_sat_eval_gr_req",
            "clause_ids": pending.clause_ids,
        }

    def _finish_request(self) -> list[JSON]:
        pending = self._require_pending()

        if pending.kind is RequestKind.GIVEN_CLAUSE:
            result: JSON = {
                "tag": "given_clause_res",
                "component_id": pending.component_id,
                "passive_is_empty": pending.selected_clause is None,
            }

            if pending.selected_clause is not None:
                result["given_clause"] = pending.selected_clause

        elif pending.kind is RequestKind.SCORES:
            result = {
                "tag": "scores_res",
                "scores": self._calculate_scores(pending),
            }

        else:
            raise ProtocolError(
                f"Unsupported pending request kind: {pending.kind}"
            )

        self.pending_request= None
        self.phase = ProtocolPhase.IDLE

        return [
            {"tag": "server_queries_end"},
            result,
        ]

    def _calculate_scores(self, pending: PendingRequest) -> list[float]:
        # Clauses and their features arrive through register_clauses first.
        return self.state.scores(pending.clause_ids)

    def _require_pending(self) -> PendingRequest:
        if self.pending_request is None:
            raise ProtocolError(
                f"Phase {self.phase.name} has no pending request"
            )
        return self.pending_request

    def _require_tag(self, message: JSON, expected: str) -> None:
        actual = message.get("tag")
        if actual != expected:
            raise ProtocolError(f"Expected {expected} in {self.phase.name}, got {actual}")

    def _unexpected(self, tag: str) -> ProtocolError:
        return ProtocolError(f"Unexpected {tag} while in {self.phase.name}")

    def _trace(self, text: str) -> None:
        if self.verbose and TRACE_PROTOCOL:
            print(f"[protocol] {text}", flush=True)


def mock_score(clause_str: str) -> float:
    # OCaml mock: 1 / length
    n = max(1, len(clause_str))
    return 1.0 / float(n)
