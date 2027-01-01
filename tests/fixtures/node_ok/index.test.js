const test = require("node:test");
const assert = require("node:assert");
const seconds = require("./index.js");

test("converts to seconds", () => assert.equal(seconds("1m"), 60));
