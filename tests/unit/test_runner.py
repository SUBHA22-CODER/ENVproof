"""Reading the output of test runners."""
# ruff: noqa: RUF001

from __future__ import annotations

import pytest

from envproof.sandbox.runner import _RAN, ran_nothing


@pytest.mark.parametrize(
    "output",
    [
        "No tests found, exiting with code 0",
        "No test files found, exiting with code 0",
        "  0 passing (2ms)",
        "Ran 0 tests in 0.000s\n\nOK",
        "Ran 3 tests in 0.001s\n\nOK (skipped=3)",
        "=================== 4 skipped in 0.02s ===================",
        "============= 4 skipped, 1 warning in 0.02s ==============",
        "Tests:       2 skipped, 2 total",
        "# tests 0\n# pass 0",
    ],
)
def test_success_without_tests(output):
    assert ran_nothing(output)


@pytest.mark.parametrize(
    "output",
    [
        "===== 3 passed, 1 skipped in 0.1s =====",
        "Ran 3 tests in 0.001s\n\nOK (skipped=1)",
        "Tests:       1 skipped, 5 passed, 6 total",
        "  12 passing (40ms)",
        "ℹ tests 4\nℹ pass 4",
        "ok 1 - works",
        "No tests found in package a\n  5 passing",
        "  ✔ 7 tests passed",
    ],
)
def test_success_with_tests(output):
    assert not ran_nothing(output)
    assert _RAN.search(output)
