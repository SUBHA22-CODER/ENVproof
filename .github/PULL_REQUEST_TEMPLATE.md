## Summary

Describe the change and the problem it solves.

## Type of change

- [ ] Bug fix (including false positive / false negative fix)
- [ ] Feature
- [ ] Refactor (no behavior change)
- [ ] Documentation
- [ ] CI / tooling / dependencies

## Checklist

- [ ] Scope is focused on one topic
- [ ] Added or updated tests (if this fixes a false positive, name the repository where it occurred)
- [ ] Unrun checks never report `verified`
- [ ] No untrusted repository code runs on the host
- [ ] Untrusted repository text is escaped/sanitized where rendered, logged, or passed to commands
- [ ] Module boundaries preserved (`detector.py`, `verdict.py`, `sandbox/docker.py`, `server/runs.py`)
- [ ] Updated `CHANGELOG.md` and relevant docs (if user-facing)
- [ ] No secrets, `.env` files, or private data included

## Verification

List the commands you ran and their exact results. Mark anything you could not run as `NOT VERIFIED` with the reason.

- [ ] `ruff check . && ruff format --check .`
- [ ] `mypy`
- [ ] `pytest tests/unit -n auto`
- [ ] `pytest tests/sandbox -n 4` (if engine/sandbox changed)
- [ ] `pytest tests/server -n 4` (if server changed)
- [ ] `cd web && npm run typecheck && npm run build` (if dashboard changed)
