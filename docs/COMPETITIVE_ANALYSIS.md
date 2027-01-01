# Competitive analysis

Based on public documentation, January 2027. Vendor statements are their own claims.

| Tool | Does | Does not |
|---|---|---|
| [Flox](https://flox.dev/) | Defines and distributes pinned, reproducible environments, including for coding agents | Independently test that an arbitrary repository's own declarations suffice |
| Nix, Dev Containers | Same category: you adopt an environment definition | Same |
| [deptry](https://github.com/osprey-oss/deptry), [FawltyDeps](https://github.com/tweag/FawltyDeps) | Static Python import versus declaration comparison | Install, run, observe, or cover system tools and env vars |
| [knip](https://knip.dev/) | Static unused and unlisted dependencies for JS/TS | Same |
| GitHub Actions and other CI | Run what you configure, on a runner with many preinstalled tools | Explain undeclared requirements. A workflow can hide a gap by installing the missing piece itself. |

## Where ENVPROOF is different

1. It joins static, runtime and clean-room evidence in one finding.
2. It proves dependency fixes by re-running.
3. It requires no change to how a team builds.

## Where it is weaker

- deptry and knip are more mature static analysers in their own languages.
- A careful team with a minimal CI image already catches a good share of these failures.
- Flox prevents the problem rather than detecting it.

The defensible part is the evidence join and the proven fix. Static detection alone is a commodity.
