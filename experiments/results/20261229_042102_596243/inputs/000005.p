fof( whiteBoxTruthTest0046, conjecture,
	(?[REL1,REL2]: 
		(
			(
				~ (
					p__subrelation(REL1,REL2)
				)
			 |
				~ (
					p__d__instance(REL2,c__BinaryRelation)
				)
			)
		)
	)
).
include('../../../../data/adimen.sumo.tstp').
