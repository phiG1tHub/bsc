fof( whiteBoxTruthTest0697, conjecture,
	(?[PROCESS,OBJ,SUB]: 
		(
			(
				~ (
					p__d__instance(OBJ,c__Object)
				)
			 |
				~ (
					p__d__instance(PROCESS,c__Process)
				)
			 |
				~ (
					p__d__instance(SUB,c__Process)
				)
			 |
				~ (
					p__eventLocated(PROCESS,OBJ)
				)
			 |
				~ (
					p__subProcess(SUB,PROCESS)
				)
			)
		)
	)
).
include('../../symbol_meaning_proof_guidance/similarity_for_conjecture/adimen.sumo.tstp').
