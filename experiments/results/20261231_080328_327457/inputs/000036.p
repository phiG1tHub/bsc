fof( whiteBoxTruthTest0249, conjecture,
	(?[ATOM]: 
		(
			(![PROTON,ELECTRON]: 
				(
					(
						~ (
							p__part(PROTON,ATOM)
						)
					 |
						~ (
							p__part(ELECTRON,ATOM)
						)
					 |
						~ (
							p__d__instance(PROTON,c__Proton)
						)
					 |
						~ (
							p__d__instance(ELECTRON,c__Electron)
						)
					)
				)
			)
		)
	)
).
include('../../../../data/adimen.sumo.tstp').
