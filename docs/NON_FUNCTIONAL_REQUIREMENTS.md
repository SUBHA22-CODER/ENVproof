# Non-functional requirements

| ID | Requirement |
|---|---|
| N1 | Repository code never executes outside the sandbox. Host-side analysis only parses. |
| N2 | Sandbox: non-root, no capabilities, no new privileges, CPU, memory, process and time limits, no host mounts |
| N3 | Symlinks that leave the repository are never followed on the host |
| N4 | No secret appears in process arguments, logs, reports or comments |
| N5 | Text from a repository is untrusted wherever it is rendered: Markdown, HTML, terminal |
| N6 | A check that did not run is reported as not verified, never as passed |
| N7 | Every run ends in a terminal state, including after a worker crash |
| N8 | API p95 under 200 ms for reads at 20 concurrent clients on one node |
| N9 | Static analysis of a 1,000-file repository in under 10 s |
| N10 | Sandbox containers are always removed, and orphans are swept |
| N11 | Python code passes strict mypy and ruff |
| N12 | The dashboard meets WCAG 2.2 AA for contrast, keyboard use and semantics |
