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
include('../../../../data/adimen.sumo.tstp').
