fof( whiteBoxTruthTest0277, conjecture,
	(?[OBJ]: 
		(
			(![SUBSTANCE1,SUBSTANCE2]: 
				(
					(
						~ (
							p__d__subclass(SUBSTANCE1,c__Substance)
						)
					 |
						~ (
							p__d__subclass(SUBSTANCE2,c__Substance)
						)
					 |
						~ (
							p__material(SUBSTANCE1,OBJ)
						)
					 |
						~ (
							p__material(SUBSTANCE2,OBJ)
						)
					 |
						( SUBSTANCE1 = SUBSTANCE2 )
					)
				)
			)
		)
	)
).
include('../../symbol_meaning_proof_guidance/similarity_for_conjecture/adimen.sumo.tstp').
