# Contributing

## Set up

You need Python 3.11 or newer, Docker, and Node 22 or newer for the dashboard.

```
python -m venv .venv
.venv/bin/pip install -e ".[server]" ruff mypy pytest pytest-cov pytest-xdist
```

On Windows the folder is `.venv\Scripts`.

## Check your change

```
ruff check . && ruff format --check .
mypy
pytest tests/unit -n auto
pytest tests/sandbox -n 4
```

The sandbox tests start real containers and take two to three minutes. The server tests need PostgreSQL and Redis. See
[docs/TESTING_STRATEGY.md](docs/TESTING_STRATEGY.md).

## Rules that are specific to this project

1. **A check that did not run is never a pass.** When in doubt, report `inconclusive`.
2. **Never execute repository code on the host.** Parse it. Run it only in the sandbox.
3. **Text from a repository is hostile** wherever it is rendered, logged or passed to a command.
4. **Every false positive gets a regression test** that names the repository where it appeared.
5. Only `detector.py` creates findings. Only `verdict.py` decides. Only `sandbox/docker.py` calls Docker.

## Pull requests

One topic each, with a test that fails without the change. Add a line to `CHANGELOG.md` when users will notice it.
Decisions that are hard to reverse get a short record in `docs/adr/`.

By taking part you agree to the [code of conduct](CODE_OF_CONDUCT.md).

## License

The project uses the [Apache License 2.0](LICENSE). Contributions are accepted under the same license.
