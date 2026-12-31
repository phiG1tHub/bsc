fof( whiteBoxTruthTest0294, conjecture,
	(?[COLL1,COLL2,MEMBER]: 
		(
			(
				~ (
					p__d__instance(COLL2,c__Collection)
				)
			 |
				~ (
					p__d__instance(COLL1,c__Collection)
				)
			 |
				~ (
					p__subCollection(COLL1,COLL2)
				)
			 |
				~ (
					p__d__instance(MEMBER,c__SelfConnectedObject)
				)
			 |
				~ (
					p__member(MEMBER,COLL1)
				)
			)
		)
	)
).
include('../../symbol_meaning_proof_guidance/similarity_for_conjecture/adimen.sumo.tstp').
