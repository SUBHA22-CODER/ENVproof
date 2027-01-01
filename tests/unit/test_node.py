from __future__ import annotations

import json
import time

import pytest

from envproof.analysis import node
from envproof.analysis.base import Need
from envproof.manifests import Scope
from envproof.manifests import node as manifest


def modules(make, source, path="a.ts"):
    return {u.module: u.need for u in node.analyse(make({path: source}), ".").imports}


def test_published_package_is_a_library(make):
    """Found by running expressjs/express, which has no "main" and rightly commits no lockfile."""
    assert manifest.read(make({"package.json": '{"name": "x", "version": "1.0.0"}'}), ".").library
    assert not manifest.read(make({"package.json": '{"name": "x", "version": "1.0.0", "private": true}'}), ".").library


def test_import_forms(make):
    source = """
import a from "a";
import { b, c as d } from 'b';
import * as e from "e";
import "side";
import f, { g } from "f";
export { x } from "x";
export * from "y";
import type { T } from "types-only";
import { type U, v } from "mixed";
const h = require("h");
const i = await import("i");
function later() { return require("later"); }
try { require("optional"); } catch {}
"""
    found = modules(make, source)
    assert set(found) == {"a", "b", "e", "side", "f", "x", "y", "mixed", "h", "i", "later", "optional"}
    assert found["later"] is Need.LAZY
    assert found["optional"] is Need.GUARDED
    assert found["h"] is Need.REQUIRED


def test_text_that_only_looks_like_an_import(make):
    source = r"""
// import a from "commented";
/* require("blocked") */
const s = "import b from 'quoted'";
const r = /require\("regex"\)/;
const t = `import c from "templated"`;
obj.require("method");
const view = <p>Don't import "jsx" from 'here'</p>;
import real from "real";
"""
    assert set(modules(make, source, "a.tsx")) == {"real"}


def test_division_is_not_a_regex(make):
    assert set(modules(make, 'const x = a / b; const y = c / d;\nimport z from "z";')) == {"z"}


def test_vue_component(make):
    source = '<template><p>import x from "no"</p></template>\n<script setup>\nimport a from "yes"\n</script>'
    uses = node.analyse(make({"a.vue": source}), ".").imports
    assert [(u.module, u.line) for u in uses] == [("yes", 3)]


@pytest.mark.parametrize(
    "source", ["`${", "'", "/*", "import", "import {", "`${`${`", "require(", "process.env.", "/["]
)
def test_truncated_input_is_safe(make, source):
    node.analyse(make({"a.js": source}), ".")


def test_declarations(make):
    package = {
        "name": "web",
        "dependencies": {"react": "19"},
        "devDependencies": {"vitest": "3"},
        "optionalDependencies": {"fsevents": "2"},
        "engines": {"node": ">=20"},
        "packageManager": "pnpm@9.1.0+sha512.abc",
        "scripts": {"test": "vitest run"},
    }
    declared = manifest.read(make({"package.json": json.dumps(package), "pnpm-lock.yaml": ""}), ".")
    assert {d.name: d.scope for d in declared.dependencies} == {
        "react": Scope.RUNTIME,
        "vitest": Scope.DEV,
        "fsevents": Scope.OPTIONAL,
    }
    assert (declared.package_manager, declared.manager_version) == ("pnpm", "9.1.0")
    assert declared.runtime_constraint == ">=20"


def test_lock_mismatch(make):
    lock = {"packages": {"": {"dependencies": {"a": "^1.0.0", "gone": "1"}}}}
    package = {"dependencies": {"a": "^2.0.0", "new": "1"}}
    declared = manifest.read(make({"package.json": json.dumps(package), "package-lock.json": json.dumps(lock)}), ".")
    assert set(declared.lock_mismatch) == {"a", "new", "gone"}


@pytest.mark.parametrize("text", ["\\'" * 50_000, "<script>" * 50_000, "'" * 100_000, '"\\' * 50_000])
def test_hostile_input_is_scanned_in_linear_time(text):
    started = time.process_time()
    list(node.tokenize(text))
    node.script_blocks("a.vue", text)
    assert time.process_time() - started < 5  # seconds of CPU; it took hours before


def test_lines_that_only_a_program_writes_are_skipped(make):
    assert node.analyse(make({"a.js": "x;" * 20_000 + "import 'left-pad';"}), ".").imports == []


def test_apostrophes_do_not_hide_later_code(make):
    source = "const a = <p>don't</p>;\nconst b = 'x'; import('left-pad');\n"
    assert "left-pad" in {u.module for u in node.analyse(make({"a.jsx": source}), ".").imports}
