fof( whiteBoxTruthTest0491, conjecture,
	(?[FORMULA1,FORMULA2,NUMBER2,NUMBER1]: 
		(
			(
				~ (
					p__d__instance(FORMULA2,c__Formula)
				)
			 |
				~ (
					p__d__instance(FORMULA1,c__Formula)
				)
			 |
				~ (
					p__d__instance(NUMBER1,c__RealNumber)
				)
			 |
				~ (
					p__d__instance(NUMBER2,c__RealNumber)
				)
			 |
				~ (
					p__independentProbability(FORMULA1,FORMULA2)
				)
			 |
				~ (
					( f__ProbabilityFn1(FORMULA2) = NUMBER1 )
				)
			 |
				~ (
					p__conditionalProbability(FORMULA1,FORMULA2,NUMBER2)
				)
			)
		)
	)
).
include('../../symbol_meaning_proof_guidance/similarity_for_conjecture/adimen.sumo.tstp').
