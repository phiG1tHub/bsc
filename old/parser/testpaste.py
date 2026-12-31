import lexer
from clauses import parseClause

lex = lexer.Lexer("cnf(ifeq_axiom,axiom,ifeq3(A,A,B,C) = B ).")

clause = parseClause(lex)


print(clause)

print(clause.collectVars())
# print(clause.literals)
print(clause.collectSig())