# Security Policy

ENVPROOF executes untrusted repository code inside Docker containers. Vulnerability reports regarding sandbox isolation,
webhook signature verification, token authentication, path handling, or output escaping are especially welcome.

## Reporting a Vulnerability

Please do **not** open a public GitHub issue for a security vulnerability.

Use **Security -> Report a vulnerability** on this repository (GitHub private vulnerability reporting) and include:

- The affected version or commit SHA
- Clear reproduction steps or a minimal proof of concept
- The impact and what an attacker can gain

If private vulnerability reporting is not yet enabled on the repository, contact the maintainer
([@SUBHA22-CODER](https://github.com/SUBHA22-CODER)) directly via GitHub before sharing exploit details publicly.

## Supported Versions

Only the latest `0.1.x` release receives security fixes until `1.0.0`.

## Scope and Known Risks

[docs/SECURITY_AUDIT.md](docs/SECURITY_AUDIT.md) documents the current protections, the risks that are explicitly accepted
(for example, shared host kernel, Docker socket privileges on the worker host, and network access during the install
phase), and what has not been tested (including penetration testing and container image scanning).

A documented accepted risk is not treated as a new vulnerability report, though concrete ways to reduce those risks are
welcome contributions.
