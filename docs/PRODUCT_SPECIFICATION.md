# Product specification

## The one idea

ENVPROOF compares three layers and reports where they disagree.

1. **Declared**: what manifests, lockfiles and env templates say.
2. **Observed**: what the code imports, executes, reads and opens, both statically and while its tests run.
3. **Clean room**: what actually installs and runs from nothing.

It then adds a step other tools lack: when packages are missing, it adds them in the sandbox and runs the tests again.
A fix that made the tests pass is reported as **proven**, not merely suggested.

## Verdicts

| Verdict | Meaning |
|---|---|
| `verified` | Clean install worked, tests ran and passed, no error-level gap |
| `failed` | Install, build or tests failed, or an error-level gap was found |
| `inconclusive` | ENVPROOF could not establish the answer: no tests, no manifest, or a timeout |

`inconclusive` is never shown as a pass. The score is a summary for trends; the verdict is the decision.

## Core journeys

1. **Local.** `envproof check .` prints the verdict, gaps and fixes. Exit code 0, 1 or 2.
2. **Pull request.** PR opened, webhook received, job queued, clean room run, one comment created and then updated in
   place, and a check run completed.
3. **Dashboard.** Sign in with an access token, browse runs, open one, read evidence, download the report, re-run.

## Out of scope for the product

ENVPROOF does not manage environments. Flox, Nix, Dev Containers and Docker do that. ENVPROOF tells you whether what
you have declared is enough.
