fof( whiteBoxTruthTest0645, conjecture,
	(?[SITUATION1,TIME,SITUATION2]: 
		(
			(
				~ (
					p__d__instance(SITUATION1,c__Formula)
				)
			 |
				~ (
					p__d__instance(TIME,c__TimePosition)
				)
			 |
				~ (
					p__d__instance(SITUATION2,c__Formula)
				)
			 |
				~ (
					p__holdsDuring(TIME,SITUATION1)
				)
			 |
				~ (
					p__entails(SITUATION1,SITUATION2)
				)
			)
		)
	)
).
include('../../symbol_meaning_proof_guidance/similarity_for_conjecture/adimen.sumo.tstp').
