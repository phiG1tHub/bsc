from clause_selection.guidance import IGuidance
from clause_selection.protocol.protocol import (
    JSON,
    PendingRequest,
    RequestKind,
    ProtocolPhase, ProtocolError,
)

TRACE_PROTOCOL = False


class ProtocolMachineNoSatEval:

    def __init__(self, state: IGuidance, verbose: bool = False) -> None:
        self.state = state
        self.verbose = verbose
        self.phase = ProtocolPhase.IDLE
        self.pending_request: PendingRequest | None = None

    def handle(self, message: JSON) -> list[JSON]:
        tag = message.get("tag", "")
        if self.verbose and TRACE_PROTOCOL:
            self._trace(f" {tag}")

        if self._handle_bookkeeping(message):
            return []
        if tag == "szs_result_out":
            print(f"SZS: {message}", flush=True)
            return []
        if tag in {"proof_out", "given_clause"}:
            self._trace(f"ignoring informational message {message}")
            return []
        if self.phase == ProtocolPhase.IDLE:
            return self._handle_idle(message)
        if self.phase is ProtocolPhase.WAITING_FOR_SERVER_QUERIES_START:
            return self._handle_query_start(message)
        raise ProtocolError(f"Unhandled protocol phase: {self.phase}")

    def _handle_bookkeeping(self, message):
        tag = message["tag"]

        if tag == "register_clauses":
            clauses = message.get("clauses", [])

            self.state.register(clauses)

            self._trace(f"registered {len(clauses)} clauses")

            return True

        if tag in {"passive_clauses", "moved_from_active_to_passive"}:
            component_id = message["component_id"]
            clause_ids = message.get("clause_ids", [])

            if tag == "moved_from_active_to_passive":
                self.state.move_to_passive(component_id, clause_ids)
                self._trace(
                    f"component {component_id}: moved from active to passive "
                    f"{clause_ids}",
                )
                return True

            self.state.add_passive(component_id, clause_ids)
            self._trace(f"component {component_id}: added passive IDs {clause_ids}",)

            return True
        if tag == "simplified_clauses":
            component_id = int(message["component_id"])
            clause_ids = message.get("clause_ids", [])


            self.state.simplified_clauses(component_id, clause_ids)
            self._trace(
                f"component {component_id}: simplified clauses {clause_ids}",
            )
            return True
        return False

    def _handle_idle(self, message: JSON) -> list[JSON]:
        tag = message["tag"]

        if tag == "given_clause_req":
            component_id = message["component_id"]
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

        raise ProtocolError(f"Unsupported request: {tag}")

    def _handle_query_start(self, message: JSON) -> list[JSON]:
        self._require_tag(message, "server_queries_start")
        return self._finish_request()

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
            raise ProtocolError(f"Unsupported pending request kind: {pending.kind}")

        self.pending_request = None
        self.phase = ProtocolPhase.IDLE

        return [
            {"tag": "server_queries_end"},
            result,
        ]

    def _calculate_scores(self, pending) -> list[float]:
        return self.state.scores(pending.clause_ids)

    def _trace(self, text: str) -> None:
        if self.verbose and TRACE_PROTOCOL:
            print(f"[protocol] {text}", flush=True)

    def _require_tag(self, message, expected: str):
        actual = message.get("tag")
        if actual != expected:
            raise ProtocolError(
                f"Expected {expected} in {self.phase.name}, got {actual}"
            )

    def _require_pending(self) -> PendingRequest:
        if self.pending_request is None:
            raise ProtocolError(f"Phase {self.phase.name} has no pending request")
        return self.pending_request
