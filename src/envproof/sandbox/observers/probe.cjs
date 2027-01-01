"use strict";
// Reports which packages are installed, without loading any of them.
// Reads package names from standard input, one per line, and prints one JSON object.
const fs = require("node:fs");
const path = require("node:path");

const wanted = fs.readFileSync(0, "utf8").split("\n").filter(Boolean);
const resolves = {};
const installed = {};
for (const name of wanted) {
  let directory = process.cwd();
  resolves[name] = false;
  for (;;) {
    const manifest = path.join(directory, "node_modules", name, "package.json");
    if (fs.existsSync(manifest)) {
      resolves[name] = true;
      try {
        installed[name] = JSON.parse(fs.readFileSync(manifest, "utf8")).version || "";
      } catch {
        installed[name] = "";
      }
      break;
    }
    const parent = path.dirname(directory);
    if (parent === directory) break;
    directory = parent;
  }
}
let count = 0;
try {
  for (const entry of fs.readdirSync("node_modules")) {
    if (entry.startsWith(".")) continue;
    count += entry.startsWith("@") ? fs.readdirSync(path.join("node_modules", entry)).length : 1;
  }
} catch {
  // Nothing was installed.
}
process.stdout.write(
  JSON.stringify({ resolves, installed, count, builtin: require("node:module").builtinModules, version: process.version })
);
