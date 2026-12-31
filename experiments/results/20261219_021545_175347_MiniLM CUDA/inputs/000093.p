fof( whiteBoxTruthTest0619, conjecture,
	(?[P1,P2]: 
		(
			(
				~ (
					p__d__instance(P2,c__Process)
				)
			 |
				~ (
					p__d__instance(P1,c__Process)
				)
			 |
				~ (
					p__causes(P1,P2)
				)
			)
		)
	)
).
include('../../symbol_meaning_proof_guidance/similarity_for_conjecture/adimen.sumo.tstp').
