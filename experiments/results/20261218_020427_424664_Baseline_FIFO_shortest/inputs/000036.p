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
include('../../symbol_meaning_proof_guidance/similarity_for_conjecture/adimen.sumo.tstp').
