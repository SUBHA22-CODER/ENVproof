# Experiment: does ENVPROOF find failures that CI missed?

**Date:** 2027-01-01. **Answer:** yes, in this small sample. Of 30 commits, five no longer pass from a clean install, and
two of those had green CI. One more was accused wrongly. This is a first signal and not proof of demand.

## Method

- 30 commits, three from each of ten popular repositories, each credited to an AI agent in its commit message and merged
  by the maintainers. `experiments/select_changes.py` chose them.
- Each ran through ENVPROOF once: clean container, fresh install, network off during tests. Four ran in parallel.
- I compared the verdict with the project's own CI status at that commit. "Unknown" means that GitHub no longer has one.
- Every failure was then examined outside ENVPROOF.

## Result

| Verdict | Commits | Of these, own CI green |
|---|---|---|
| Verified | 15 | 9 |
| Failed, and truly broken today | 5 | 2 |
| Failed, wrongly | 1 | 1 |
| Inconclusive | 9 | 3 |

### The five real failures

| Commit | Own CI | Cause | Confirmed by |
|---|---|---|---|
| llm@516d44d | green | Imports `httpx` but never declares it. It came with `openai`, until `openai` 3 dropped it. | A user reported the same break two weeks after the commit: [issue 1608](https://github.com/simonw/llm/issues/1608). With `httpx` added, all 942 tests pass. |
| fastify@e6860c5 | green | A newer dependency breaks a test | Fails in plain containers on three Node versions. Passes with the packages of that day. |
| llm@f6bb51b | cancelled | `httpx2-pytest` 2 removed what the tests use | Passes with the packages of that day |
| llm@c5a1aec | unknown | A newer `openai` returns more fields than three tests expect | Passes with the packages of that day |
| hono@81ff801 | unknown | The build breaks with the current Bun. The repository does not say which version it needs. | Builds with Bun 1.2.16, fails with 1.5.0 |

Only the first is an undeclared dependency. ENVPROOF also warned there about `typing_extensions`, which the maintainers
declared themselves five weeks later. The other four are drift: loose version ranges or an unstated tool version.

### The wrong accusation

hono@8b7f9e9 failed four tests with "timed out in 5000ms". I had started other containers at that moment. On a quiet
machine it is verified with 100. An overloaded worker can therefore cause a false failure.

### The nine inconclusive ones

| Repository | Reason |
|---|---|
| tomlkit (3) | Tests need a git submodule, which ENVPROOF does not fetch |
| axios (3) | Tests need browsers that Playwright downloads separately |
| anyio (3) | Tests exceeded 15 minutes. They also need name lookups, which are off. |

## What this does not show

- **The engine was tuned on these repositories.** Trial runs on them exposed about ten false findings, which were fixed
  before this run. The low rate of false alarms is therefore flattering. Repeat it on repositories it has never seen.
- **The commits are weeks to months old and ran today.** All five failures are breaks that appeared after the commit, as
  far as I could test. None shows that CI was wrong on the day.
- **Nothing here is specific to AI.** There was no comparison with human commits.
- **Popular projects are careful projects.** Young or private ones may differ in either direction.
- **No developer was interviewed.** Whether these failures cost anyone enough to pay is still open.

## All runs

| Commit | Own CI | ENVPROOF | Score | Minutes | Reason |
|---|---|---|---|---|---|
| [simonw/llm@c5a1aec](https://github.com/simonw/llm/commit/c5a1aecacad13f2175db300ae96607a707837d2c) | unknown | failed | 69 | 10.0 | The tests fail on a clean machine. |
| [simonw/llm@f6bb51b](https://github.com/simonw/llm/commit/f6bb51b5a7800347bd41225c53319ee74bb31f92) | red | failed | 69 | 7.6 | The tests fail on a clean machine. |
| [simonw/llm@516d44d](https://github.com/simonw/llm/commit/516d44d1eeed419b4bddf08b40b9faa287ac3e9c) | green | failed | 69 | 8.4 | httpx is needed but not declared. |
| [simonw/sqlite-utils@40556ad](https://github.com/simonw/sqlite-utils/commit/40556ad6921f831cc3a757695d49d2b61d912b07) | red | verified | 100 | 2.9 | It installs and passes its tests from a clean state. |
| [simonw/sqlite-utils@dc38574](https://github.com/simonw/sqlite-utils/commit/dc38574727af02dac91c56d0f9462149b9f26eed) | green | verified | 100 | 2.6 | It installs and passes its tests from a clean state. |
| [simonw/sqlite-utils@d9edd25](https://github.com/simonw/sqlite-utils/commit/d9edd25ad24107e11e4a2c00a1ebb714c70f1277) | unknown | verified | 100 | 2.3 | It installs and passes its tests from a clean state. |
| [pytest-dev/pluggy@b067f05](https://github.com/pytest-dev/pluggy/commit/b067f05fd9d256eb535deb508a976f70628e6462) | green | verified | 100 | 1.1 | It installs and passes its tests from a clean state. |
| [pytest-dev/pluggy@742393e](https://github.com/pytest-dev/pluggy/commit/742393e78e441a6e05249237295a79f3a37dbe01) | green | verified | 100 | 0.8 | It installs and passes its tests from a clean state. |
| [pytest-dev/pluggy@7741ed9](https://github.com/pytest-dev/pluggy/commit/7741ed9c8f791bdd9f14a7cc9d6cac8cea93f2d2) | unknown | verified | 100 | 0.8 | It installs and passes its tests from a clean state. |
| [python-poetry/tomlkit@87fc86a](https://github.com/python-poetry/tomlkit/commit/87fc86a8d1b4d920a7ed277eaea947c6228729ed) | green | inconclusive |  | 1.2 | The tests failed, but they use the submodule tests/toml-test, which ENVPROOF does not fetch. |
| [python-poetry/tomlkit@9e83543](https://github.com/python-poetry/tomlkit/commit/9e835438140b2f188205e77ece86d59a94ba9532) | green | inconclusive |  | 1.1 | The tests failed, but they use the submodule tests/toml-test, which ENVPROOF does not fetch. |
| [python-poetry/tomlkit@1e70531](https://github.com/python-poetry/tomlkit/commit/1e7053158092a588d1fa744d7d5620a45895bb13) | red | inconclusive |  | 1.4 | The tests failed, but they use the submodule tests/toml-test, which ENVPROOF does not fetch. |
| [jd/tenacity@32ac68f](https://github.com/jd/tenacity/commit/32ac68f0941319c0d2f4fb927f96e4ee29bb46c6) | green | verified | 100 | 1.9 | It installs and passes its tests from a clean state. |
| [jd/tenacity@3233040](https://github.com/jd/tenacity/commit/3233040287fb03391c0ad1a5ad7404d359f8a98d) | unknown | verified | 100 | 1.8 | It installs and passes its tests from a clean state. |
| [jd/tenacity@a02b51a](https://github.com/jd/tenacity/commit/a02b51a20fbda8fcc9051b10bad4a728882a631c) | unknown | verified | 100 | 1.7 | It installs and passes its tests from a clean state. |
| [agronholm/anyio@ba743cf](https://github.com/agronholm/anyio/commit/ba743cfc2eba8b5597bf58f6e7bc1fede69e19f4) | red | inconclusive |  | 16.0 | The check could not finish: test exceeded its 900 s limit. |
| [agronholm/anyio@e3dff72](https://github.com/agronholm/anyio/commit/e3dff72e07ddb1607fd9d219f047ce3b19c7e828) | green | inconclusive |  | 15.9 | The check could not finish: test exceeded its 900 s limit. |
| [agronholm/anyio@8732bc1](https://github.com/agronholm/anyio/commit/8732bc10dc4e55c9b442f322379be23375eae86e) | red | inconclusive |  | 15.9 | The check could not finish: test exceeded its 900 s limit. |
| [expressjs/express@3b7e39f](https://github.com/expressjs/express/commit/3b7e39fe74371ddabc77fed736dd22aa71c14f5c) | green | verified | 100 | 1.3 | It installs and passes its tests from a clean state. |
| [expressjs/express@8ba0c07](https://github.com/expressjs/express/commit/8ba0c07fdcb3d7931934942afd4ce6a73806af31) | green | verified | 100 | 1.0 | It installs and passes its tests from a clean state. |
| [expressjs/express@925a1df](https://github.com/expressjs/express/commit/925a1dff1e42f1b393c977b8b77757fcf633e09f) | unknown | verified | 100 | 0.9 | It installs and passes its tests from a clean state. |
| [fastify/fastify@87b14fe](https://github.com/fastify/fastify/commit/87b14fe8c2320ec9cbb3c1c3e09a62f07640916f) | green | verified | 100 | 5.8 | It installs and passes its tests from a clean state. |
| [fastify/fastify@b7d8fef](https://github.com/fastify/fastify/commit/b7d8fefcfbdd110eec6fbe27161f4062adc13fc5) | green | verified | 100 | 5.3 | It installs and passes its tests from a clean state. |
| [fastify/fastify@e6860c5](https://github.com/fastify/fastify/commit/e6860c59fcf46653d690bb5890b189732023d5b9) | green | failed | 69 | 9.6 | The tests fail on a clean machine. |
| [honojs/hono@8b7f9e9](https://github.com/honojs/hono/commit/8b7f9e97d661dbc8e933cf81dc36fec8d35b9146) | green | failed | 69 | 9.8 | The tests fail on a clean machine. |
| [honojs/hono@d22ff9c](https://github.com/honojs/hono/commit/d22ff9c6fec1b256bd72a3bcf95d73f2fd798f18) | green | verified | 100 | 5.8 | It installs and passes its tests from a clean state. |
| [honojs/hono@81ff801](https://github.com/honojs/hono/commit/81ff8013c7ed1a923f96399400f9fbeea4db70a5) | unknown | failed | 69 | 2.4 | The build does not work on a clean machine. |
| [axios/axios@8059de8](https://github.com/axios/axios/commit/8059de8caea1eeec0af16876b31bd02ec0798fc4) | unknown | inconclusive |  | 3.7 | The tests failed, but they need browsers, which Playwright downloads in a separate step. |
| [axios/axios@c07e981](https://github.com/axios/axios/commit/c07e9818f22f0a1a206afbf2e0f27f65e7b66053) | unknown | inconclusive |  | 3.0 | The tests failed, but they need browsers, which Playwright downloads in a separate step. |
| [axios/axios@326843a](https://github.com/axios/axios/commit/326843a3902d73c9f6af9bad7b55e2412566a251) | unknown | inconclusive |  | 2.9 | The tests failed, but they need browsers, which Playwright downloads in a separate step. |

The complete reports are in `experiments/results`. Repeat with:

```
python experiments/run.py experiments/changes.json OUTPUT --jobs 3
python experiments/summary.py experiments/changes.json OUTPUT
```

Packages change, so later runs will differ.
