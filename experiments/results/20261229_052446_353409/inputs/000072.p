fof( whiteBoxTruthTest0464, conjecture,
	(?[REL]: 
		(
			(![INST1,INST2,INST3]: 
				(
					(
						~ (
							p__d__holds3(REL,INST1,INST2)
						)
					 |
						~ (
							p__d__holds3(REL,INST2,INST3)
						)
					 |
						~ (
							p__d__holds3(REL,INST1,INST3)
						)
					)
				)
			)
		)
	)
).
include('../../../../data/adimen.sumo.tstp').
