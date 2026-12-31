fof( whiteBoxTruthTest0078, conjecture,
	(?[REL1,REL2]: 
		(
			(![INST1,INST2,INST3,INST4,INST5]: 
				(
					(
						~ (
							p__d__holds6(REL1,INST1,INST2,INST3,INST4,INST5)
						)
					 |
						p__d__holds6(REL2,INST1,INST2,INST3,INST4,INST5)
					)
				)
			)
		)
	)
).
include('../../symbol_meaning_proof_guidance/similarity_for_conjecture/adimen.sumo.tstp').
