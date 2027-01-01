# Risk register

| ID | Risk | Likelihood | Impact | Response |
|---|---|---|---|---|
| R1 | Teams do not find these failures costly enough to pay | High | Fatal | Interview users before building further. Nothing in this repository answers it. |
| R2 | False positives make developers ignore the tool | High | High | Confidence on every finding. Only confirmed gaps are errors. Suppressions are visible. |
| R3 | Sandbox escape by hostile PR code | Low | Critical | Hardened container, and deploy workers on dedicated hosts. Docker is not a VM: see SECURITY_AUDIT.md. |
| R4 | The worker needs the Docker socket, which is equivalent to root on that host | Certain | High | Isolate workers from the API and database. Plan gVisor or microVMs for multi-tenant hosting. |
| R5 | Tests that need a database fail in the clean room | High | Medium | Report the cause. Service containers are future work. |
| R6 | Flox, CI vendors or GitHub add the same check | Medium | High | Stay environment-neutral. Lead with proven fixes. |
| R7 | Import name does not map to package name | Medium | Medium | Resolve from real installed metadata first, then a curated table, and label guesses. |
| R8 | Auto-installing a guessed name pulls a malicious package | Medium | Medium | Only inside the sandbox, only when the module is confirmed to come from it, and labelled unverified otherwise. |
| R9 | Fresh installs are slow | Medium | Medium | Time limits, asynchronous jobs, superseded runs cancelled. |
| R10 | GitHub integration is untested against the live service | Certain now | Medium | Contract tests against a fake. A live check needs the owner's credentials. |
