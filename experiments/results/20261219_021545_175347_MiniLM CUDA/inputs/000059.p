fof( whiteBoxTruthTest0419, conjecture,
	(?[REL,INST1,INST2]: 
		(
			(
				~ (
					p__d__instance(REL,c__SymmetricRelation)
				)
			 |
				~ (
					p__d__holds3(REL,INST1,INST2)
				)
			)
		)
	)
).
include('../../symbol_meaning_proof_guidance/similarity_for_conjecture/adimen.sumo.tstp').
