fof( whiteBoxTruthTest0049, conjecture,
	(?[REL1,REL2,INST1,INST2]: 
		(
			(
				(
					p__d__holds3(REL1,INST1,INST2)
				)
			 &
				(
					~ (
						p__d__holds3(REL2,INST1,INST2)
					)
				)
			)
		)
	)
).
include('../../symbol_meaning_proof_guidance/similarity_for_conjecture/adimen.sumo.tstp').
