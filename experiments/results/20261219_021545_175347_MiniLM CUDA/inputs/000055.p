fof( whiteBoxTruthTest0380, conjecture,
	(?[NUMBER1,NUMBER2]: 
		(
			(
				(
					p__d__instance(NUMBER2,c__Quantity)
				)
			 &
				(
					p__d__instance(NUMBER1,c__Quantity)
				)
			 &
				(
					(
						( NUMBER1 = NUMBER2 )
					 |
						p__greaterThan(NUMBER1,NUMBER2)
					)
				)
			)
		)
	)
).
include('../../symbol_meaning_proof_guidance/similarity_for_conjecture/adimen.sumo.tstp').
