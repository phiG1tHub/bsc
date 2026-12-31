fof( whiteBoxTruthTest0575, conjecture,
	(?[CLASS,RELATION,INST]: 
		(
			(
				~ (
					p__d__instance(CLASS,c__SetOrClass)
				)
			 |
				~ (
					p__d__instance(RELATION,c__BinaryRelation)
				)
			 |
				~ (
					p__reflexiveOn(RELATION,CLASS)
				)
			 |
				~ (
					p__d__instance(INST,CLASS)
				)
			)
		)
	)
).
include('../../../../data/adimen.sumo.tstp').
