fof( whiteBoxTruthTest0095, conjecture,
	(?[REL1,REL2]: 
		(
			(
				~ (
					p__d__instance(REL1,c__BinaryRelation)
				)
			 |
				~ (
					p__d__instance(REL2,c__BinaryRelation)
				)
			 |
				~ (
					p__disjointRelation(REL1,REL2)
				)
			)
		)
	)
).
include('../../../../data/adimen.sumo.tstp').
