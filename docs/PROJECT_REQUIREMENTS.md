# Project requirements

## Problem

A change can pass its author's tests and still fail on a clean machine. The author's environment (a laptop or a
coding agent's sandbox) holds packages, tools, files and variables that the repository never declares.

Evidence that this is real, checked against the sources:

| Source | Finding |
|---|---|
| [arXiv 2610.00425](https://arxiv.org/abs/2610.00425), Sept 2026 | Three agents, four languages, fifty tasks. Dependency-set agreement as low as 7% for identical tasks. Functional tests do not detect the mis-specification. |
| [arXiv 2512.22387](https://arxiv.org/abs/2512.22387), Dec 2025 | 300 generated projects. 68.3% executed out of the box. |

Neither paper shows that teams will pay to fix this. That is still an open question (see RISK_REGISTER, R1).

## Goal

Given a repository at a commit, state whether it installs and passes its tests from a clean state using only what it
declares. If it does not, state what is missing and the change that fixes it.

## Users

| User | Need |
|---|---|
| Engineer reviewing agent-written pull requests | A verdict and a concrete fix on the PR |
| Open-source maintainer | Assurance that a contribution works outside the contributor's machine |
| Platform / DevEx engineer | A self-hosted service, an API, and history |
| Developer, before pushing | One local command |

## MVP scope

In: Python and Node.js, CLI, GitHub App, REST API, web dashboard, Markdown/JSON/HTML reports.

Out, deliberately: other languages, monorepo workspaces as separate units, service dependencies such as a database
needed by the tests, macOS/Windows clean rooms, billing, SSO.

## Assumptions to validate

1. Teams meet these failures often enough to care. See EXPERIMENT.md for a first, small measurement.
2. Tests exercise enough code for runtime observation to add information beyond static analysis.
3. A slim Linux image is a fair definition of "clean".
