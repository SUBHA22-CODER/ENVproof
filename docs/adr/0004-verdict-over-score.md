# 0004. The verdict decides and the score summarises

**Status:** accepted

**Context.** The original concept shows "68/100, verification failed". A bare number invites arguments about thresholds.

**Decision.** The verdict follows fixed rules. The score starts at 100 and every deduction is listed. A failed run is
capped at 69 and an inconclusive run has no score.

**Consequences.** No one can merge on "92" when the install failed.
