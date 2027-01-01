# 0005. Prove dependency fixes with a second pass

**Status:** accepted

**Context.** "You might be missing X" is a guess. Guesses cost trust.

**Decision.** When packages are missing, install the candidates in the same sandbox and re-run the tests. Report the fix
as proven only when the module now resolves and the tests pass.

**Consequences.** Doubles test time on failing runs only. Candidate names may be wrong or hostile, so this happens only
inside the sandbox and the report says when a name was guessed.
