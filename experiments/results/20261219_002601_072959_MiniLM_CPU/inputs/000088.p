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
include('../../symbol_meaning_proof_guidance/similarity_for_conjecture/adimen.sumo.tstp').
