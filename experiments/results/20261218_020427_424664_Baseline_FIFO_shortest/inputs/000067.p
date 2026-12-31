fof( whiteBoxTruthTest0443, conjecture,
	(?[REL,INST1,INST2]: 
		(
			(
				p__d__holds3(REL,INST1,INST2)
			 |
				( INST1 = INST2 )
			 |
				p__d__holds3(REL,INST2,INST1)
			)
		)
	)
).
include('../../symbol_meaning_proof_guidance/similarity_for_conjecture/adimen.sumo.tstp').
