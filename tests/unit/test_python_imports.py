from __future__ import annotations

from envproof.analysis import python
from envproof.analysis.base import Area, Need


def needs(make, source, path="app.py"):
    return {u.module: u.need for u in python.analyse(make({path: source}), ".").imports}


def test_contexts(make):
    found = needs(
        make,
        """
import always
import pkg.sub
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    import typed
if sys.version_info < (3, 11):
    import tomli
if DEBUG:
    import conditional
try:
    import fast
except ImportError:
    import slow
try:
    import strict
except ValueError:
    pass
with contextlib.suppress(ImportError):
    import quiet
def f():
    import lazy
if __name__ == "__main__":
    import script
""",
    )
    required = {"always", "pkg.sub", "typing", "strict", "script"}
    assert {m for m, n in found.items() if n is Need.REQUIRED} == required
    assert {m for m, n in found.items() if n is Need.LAZY} == {"conditional", "lazy"}
    assert {m for m, n in found.items() if n is Need.GUARDED} == {"typed", "tomli", "fast", "slow", "quiet"}


def test_dynamic_imports_and_importorskip(make):
    found = needs(
        make,
        "import pytest, importlib\npytest.importorskip('numpy')\nimport numpy\nimportlib.import_module('plug.in')\n",
    )
    assert found["numpy"] is Need.GUARDED
    assert found["plug.in"] is Need.REQUIRED


def test_relative_imports_become_paths(make):
    found = needs(make, "from .models import A\nfrom ..core.db import B\nfrom . import c\n", "src/app/api/v1.py")
    assert set(found) == {".src/app/api/models", ".src/app/core/db"}


def test_areas(make):
    tree = make({p: "import x\n" for p in ("a.py", "tests/helper.py", "test_a.py", "docs/conf.py", "setup.py")})
    areas = {u.file: u.area for u in python.analyse(tree, ".").imports}
    assert areas == {
        "a.py": Area.SOURCE,
        "tests/helper.py": Area.TESTS,
        "test_a.py": Area.TESTS,
        "docs/conf.py": Area.AUXILIARY,
        "setup.py": Area.AUXILIARY,
    }


def test_syntax_errors_and_deep_nesting_do_not_stop_the_analysis(make):
    tree = make({"bad.py": "def (", "deep.py": "x = " + "(" * 5000 + ")" * 5000, "ok.py": "import x\n"})
    facts = python.analyse(tree, ".")
    assert set(facts.unparsed) == {"bad.py", "deep.py"}
    assert [u.module for u in facts.imports] == ["x"]


def test_personal_paths(make):
    source = 'A = "/Users/priya/data.csv"\nB = "C:\\\\Users\\\\sam\\\\x"\nC = "/home/user/x"\nD = "/home/{name}/x"\n'
    assert [p.line for p in python.analyse(make({"a.py": source}), ".").paths] == [1, 2]
