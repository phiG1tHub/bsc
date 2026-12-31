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
include('../../../../data/adimen.sumo.tstp').
