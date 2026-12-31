fof( whiteBoxTruthTest0604, conjecture,
	(?[RELATION,CLASS]: 
		(
			(
				~ (
					p__d__instance(RELATION,c__TransitiveRelation)
				)
			 |
				~ (
					p__d__instance(RELATION,c__SymmetricRelation)
				)
			 |
				~ (
					p__reflexiveOn(RELATION,CLASS)
				)
			)
		)
	)
).
include('../../symbol_meaning_proof_guidance/similarity_for_conjecture/adimen.sumo.tstp').
