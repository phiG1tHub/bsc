fof( whiteBoxTruthTest0205, conjecture,
	(?[OBJ1,OBJ2,PART]: 
		(
			(
				(
					p__d__instance(PART,c__Object)
				)
			 &
				(
					p__overlapsSpatially(PART,OBJ1)
				)
			 &
				(
					~ (
						p__overlapsSpatially(PART,OBJ2)
					)
				)
			)
		)
	)
).
include('../../../../data/adimen.sumo.tstp').
