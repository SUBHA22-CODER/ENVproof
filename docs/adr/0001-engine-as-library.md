# 0001. One engine library behind every interface

**Status:** accepted

**Context.** The same check must run on a laptop, in CI and in a hosted service. Divergent copies would disagree.

**Decision.** `envproof.engine.verify()` takes a directory and returns a `Report`. The CLI, GitHub Action and worker
are thin callers. The engine does not import the server, and server dependencies are an optional extra.

**Consequences.** The open-source CLI installs light. The engine must not know about GitHub or databases.
