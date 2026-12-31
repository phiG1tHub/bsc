fof( whiteBoxTruthTest0601, conjecture,
	(?[RELATION,INST1,INST2]: 
		(
			(
				p__d__holds3(RELATION,INST1,INST2)
			 |
				p__d__holds3(RELATION,INST2,INST1)
			 |
				( INST1 = INST2 )
			)
		)
	)
).
include('../../../../data/adimen.sumo.tstp').
