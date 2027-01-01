# 0006. Access tokens for the self-hosted MVP

**Status:** accepted

**Context.** The dashboard and API need authentication. GitHub OAuth needs a registered application and tenancy rules.

**Decision.** Random 256-bit tokens, stored as SHA-256 hashes, with `viewer` and `admin` roles, created from the
command line. The dashboard keeps the token in an HttpOnly cookie and calls the API from the server.

**Consequences.** One instance serves one trust group. Every viewer sees every repository. Multi-tenant hosting needs
OAuth and per-installation authorisation first.
