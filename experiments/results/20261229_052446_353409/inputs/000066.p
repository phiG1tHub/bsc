fof( whiteBoxTruthTest0436, conjecture,
	(?[REL,INST1,INST2]: 
		(
			(
				(
					p__d__holds3(REL,INST1,INST2)
				)
			 &
				(
					p__d__holds3(REL,INST2,INST1)
				)
			 &
				(
					~ (
						( INST1 = INST2 )
					)
				)
			)
		)
	)
).
include('../../../../data/adimen.sumo.tstp').
