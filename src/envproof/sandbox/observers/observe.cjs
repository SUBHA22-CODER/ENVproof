"use strict";
// Records what Node code uses while it runs. Loaded through NODE_OPTIONS=--require.
// It must never throw and never change what the program does.
(() => {
  const fs = require("node:fs");
  const path = require("node:path");
  const url = require("node:url");
  const Module = require("node:module");
  const childProcess = require("node:child_process");
  const net = require("node:net");

  const work = (process.env.ENVPROOF_WORK || "/envproof/work").replace(/\/$/, "") + "/";
  const folder = process.env.ENVPROOF_TRACE || "/envproof/trace";
  const write = fs.appendFileSync;
  const exists = fs.existsSync;
  const seen = new Set();
  let busy = false;

  const local = (file) =>
    file && file.startsWith(work) && !file.includes("/node_modules/") ? file.slice(work.length) : null;

  const emit = (data) => {
    const text = JSON.stringify(data);
    if (seen.has(text) || seen.size > 20000) return;
    seen.add(text);
    write(`${folder}/${process.pid}.jsonl`, text + "\n");
  };

  const safely = (action) => {
    if (busy) return;
    busy = true;
    try {
      action();
    } catch {
      // Observation must not disturb the program.
    } finally {
      busy = false;
    }
  };

  // The nearest stack frame that belongs to the repository.
  const caller = () => {
    const limit = Error.stackTraceLimit;
    Error.stackTraceLimit = 40;
    const stack = String(new Error().stack);
    Error.stackTraceLimit = limit;
    for (const line of stack.split("\n")) {
      const match = /\(?((?:file:\/\/)?\/[^():]+):(\d+):\d+\)?$/.exec(line.trim());
      if (!match) continue;
      const file = local(match[1].startsWith("file:") ? url.fileURLToPath(match[1]) : match[1]);
      if (file) return { file, line: Number(match[2]) };
    }
    return null;
  };

  const imported = (specifier, parent, ok) =>
    safely(() => {
      const file = local(parent && parent.startsWith("file:") ? url.fileURLToPath(parent) : parent);
      if (file) emit({ kind: "import", module: String(specifier), file, line: 0, ok });
    });

  const missing = (error) => error && (error.code === "MODULE_NOT_FOUND" || error.code === "ERR_MODULE_NOT_FOUND");

  if (typeof Module.registerHooks === "function") {
    Module.registerHooks({
      resolve(specifier, context, next) {
        try {
          const result = next(specifier, context);
          imported(specifier, context.parentURL, true);
          return result;
        } catch (error) {
          if (missing(error)) imported(specifier, context.parentURL, false);
          throw error;
        }
      },
    });
  } else {
    const resolve = Module._resolveFilename;
    Module._resolveFilename = function (request, parent, ...rest) {
      try {
        const result = resolve.call(this, request, parent, ...rest);
        imported(request, parent && parent.filename, true);
        return result;
      } catch (error) {
        if (missing(error)) imported(request, parent && parent.filename, false);
        throw error;
      }
    };
  }

  const onPath = (name) =>
    name.includes("/")
      ? exists(name)
      : (process.env.PATH || "").split(":").some((directory) => exists(path.join(directory, name)));

  const spawned = (options) =>
    safely(() => {
      let program = String(options.file);
      const args = options.args || [];
      if (/(^|\/)sh$/.test(program) && args[1] === "-c" && args[2]) {
        program = args[2].trim().split(/\s+/).find((word) => !word.includes("=")) || program;
      }
      const where = caller();
      if (where && !/[$`(;&|]/.test(program)) emit({ kind: "exec", program, found: onPath(program), ...where });
    });
  const spawn = childProcess.ChildProcess.prototype.spawn;
  childProcess.ChildProcess.prototype.spawn = function (options) {
    spawned(options);
    return spawn.call(this, options);
  };

  // The synchronous forms do not go through ChildProcess.
  for (const name of ["spawnSync", "execFileSync", "execSync"]) {
    const original = childProcess[name];
    childProcess[name] = function (file, ...rest) {
      spawned(name === "execSync" ? { file: "/bin/sh", args: ["sh", "-c", String(file)] } : { file });
      return original.call(this, file, ...rest);
    };
  }
  Module.syncBuiltinESMExports();

  const connect = net.Socket.prototype.connect;
  net.Socket.prototype.connect = function (...args) {
    safely(() => {
      const first = Array.isArray(args[0]) ? args[0][0] : args[0];
      const host = typeof first === "object" && first ? first.host : typeof args[1] === "string" ? args[1] : null;
      if (!host || /^(localhost\.?|127\..*|::1|0\.0\.0\.0|::)$/.test(host)) return;
      const where = caller();
      emit({ kind: "network", host: String(host), ...(where || { file: "", line: 0 }) });
    });
    return connect.apply(this, args);
  };

  const environment = process.env;
  process.env = new Proxy(environment, {
    get(target, name) {
      const value = target[name];
      if (typeof name === "string" && !(name in Object.prototype)) {
        safely(() => {
          const where = caller();
          if (where) emit({ kind: "env", name, present: value !== undefined, ...where });
        });
      }
      return value;
    },
    defineProperty(target, name, descriptor) {
      target[name] = descriptor.value;
      return true;
    },
  });
})();
