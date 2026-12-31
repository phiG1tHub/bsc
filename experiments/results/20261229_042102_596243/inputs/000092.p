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
include('../../../../data/adimen.sumo.tstp').
