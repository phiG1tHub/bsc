from abc import ABC as AbstractBaseClass
from abc import abstractmethod
from typing import Any, Optional, Dict, List

from old.parser import Clause, parseClause
from old.parser.clausesets import HeuristicClauseSet
from old.parser import PickGiven5
from old.parser import Lexer, Token
from old.parser import parseLiteralList
from old.parser import Signature


class Guidance(AbstractBaseClass):

    def __init__(self):
        self.records = None

    """ clause_map maps clause_id to clause string """

    @property
    @abstractmethod
    def clause_map(self) -> dict[int, str]:
        pass

    @abstractmethod
    def register_clauses(self, clauses: list[dict[str, Any]]) -> None:
        pass

    @abstractmethod
    def add_to_passive(self, component_id: int, clause_ids: list[int]) -> None:
        pass

    @abstractmethod
    def move_to_passive(self, component_id: int, clause_ids: list[int]) -> None:
        pass

    @abstractmethod
    def pop_given(self, component_id: int) -> Optional[int]:
        pass

    @abstractmethod
    def score(self, clause_id: int) -> float:
        pass

    @abstractmethod
    def close(self) -> None:
        pass


class SimpleClauseGuidance(Guidance):

    def __init__(self, heuristic=PickGiven5):
        # clause_id -> clause string
        super().__init__()
        self.clause_map: Dict[int, str] = {}
        # component_id -> list of passive clause_ids (FIFO)
        self.passive: Dict[int, HeuristicClauseSet] = {}
        # component_id -> list of active clause_ids (for bookkeeping only)
        self.active: Dict[int, List[int]] = {}
        self.heuristic = PickGiven5

    @property
    def clause_map(self) -> dict[int, str]:
        return {1: ""}

    def register_clauses(self, clauses: list[dict[str, Any]]) -> None:
        for clause in clauses:
            clause_id = clause["id"]
            clause_str = clause["clause"]
            clause = parseClause(Lexer(clause_str))

    def add_to_passive(self, component_id: int, clause_ids: list[int]) -> None:
        self.passive.setdefault(component_id, HeuristicClauseSet(PickGiven5))

    def move_to_passive(self, component_id: int, clause_ids: list[int]) -> None:
        pass

    def pop_given(self, component_id: int) -> Optional[int]:
        pass

    def score(self, clause_id: int) -> float:
        pass

    def close(self) -> None:
        pass

    @clause_map.setter
    def clause_map(self, value):
        self._clause_map = value


def parseClauseIProver(lexer):
    """
    Parse a clause. A clause in (slightly simplified) TPTP-3 syntax is
    written as
       cnf(<name>, <type>, <literal list>).
    where <name> is a lower-case ident, type is a lower-case ident
    from a specific list, and <literal list> is a "|" separated list
    of literals, optionally enclosed in parentheses.

    For us, all clause types are essentially the same, so we only
    distinguish "axiom", "negated_conjecture", and map everything else
    to "plain".
    """
    lexer.AcceptLit("cnf")
    lexer.AcceptTok(Token.OpenPar)
    name = lexer.LookLit()
    lexer.AcceptTok(Token.IdentLower)
    lexer.AcceptTok(Token.Comma)
    type = lexer.LookLit()
    if not type in ["axiom", "negated_conjecture"]:
        type = "plain"
    lexer.AcceptTok(Token.IdentLower)
    lexer.AcceptTok(Token.Comma)
    if lexer.TestTok(Token.OpenPar):
        lexer.AcceptTok(Token.OpenPar)
        lits = parseLiteralList(lexer)
        lexer.AcceptTok(Token.ClosePar)
    else:
        lits = parseLiteralList(lexer)
    lexer.AcceptTok(Token.ClosePar)
    res = Clause(lits, type, name)
    return res


class ClauseHashMap:
    """
    A simple hash map to store clauses.
    The keys are the clause ids provided by iprover and the
    values are the Clause objects themselves.
    """

    def __init__(self):
        self.clauses = dict()

    def __contains__(self, clause_id: int) -> bool:
        return clause_id in self.clauses

    def __len__(self) -> int:
        return len(self.clauses)

    def addClause(self, clause_id: int, clause: Clause) -> None:
        """
        Add a clause to the clause set.
        """
        self.clauses[clause_id] = clause

    def extractClause(self, clause_id: int) -> None:
        """
        Remove a clause to the clause set and return it.
        """
        return self.clauses.pop(clause_id)

    def extractClause(self, clause):

        #self.clauses.remove(clause)
        return clause

    def collectSig(self, sig=None):
        """
        Collect function- and predicate symbols into the signature. If
        none exists, create it. Return the signature
        """
        if not sig:
            sig = Signature()

        for i in self.clauses:
            i.collectSig(sig)
        return sig

    def extractFirst(self):
        """
        Extract and return the first clause.
        """
        if self.clauses:
            clause = self.clauses.pop(0)
            return clause
        else:
            return None

    def getResolutionLiterals(self, lit):
        """
        Return a list of tuples (clause, literal-index) such that the
        set includes at least all literals that can potentially be
        resolved against lit. In the naive and obviously correct first
        implementation, this simply returns a list of all
        literal-indices for all clauses.
        """
        res = [(c, i) for c in self.clauses for i in range(len(c)) if
               c.getLiteral(i).isInferenceLit()]
        return res

    def getSubsumingCandidates(self, queryclause):
        """
        Return a subset (as a list) of the set containing at least all
        clauses potentially subsuming queryclause. For a plain
        ClauseSet, we just return all clauses in the set.
        """
        return self.clauses

    def getSubsumedCandidates(self, queryclause):
        """
        Return a subset (as a list) of the set containing at least the
        clauses  potentially subsumed by queryclause). For a plain
        ClauseSet, we just return all clauses in the set.
        """
        return self.clauses

    def parse(self, lexer):
        """
        Parse a sequence of clauses from lex and add them to the
        set. Return number of clauses parsed.
        """
        count = 0
        while lexer.LookLit() == "cnf":
            clause = parseClause(lexer)
            self.addClause(clause)
            count = count + 1
        return count
