"""Records what Python code uses while it runs. Copied into the sandbox and loaded through PYTHONPATH.

It must work on every supported Python version, never raise, and never change what the program does.
Each line written is a JSON object with a "kind".
"""

import builtins
import os
import sys


def _install():
    import json
    import shlex
    import shutil

    work = os.environ.get("ENVPROOF_WORK", "/envproof/work").rstrip("/") + "/"
    folder = os.environ.get("ENVPROOF_TRACE", "/envproof/trace")
    here = os.path.abspath(__file__)
    skip = ("/site-packages/", "/node_modules/")
    seen = set()
    state = {"pid": None, "fd": None, "busy": False, "count": 0}
    real_import = builtins.__import__

    def emit(kind, **data):
        key = (kind,) + tuple(sorted((k, str(v)) for k, v in data.items()))
        if key in seen or state["count"] > 20000:
            return
        seen.add(key)
        state["count"] += 1
        if state["pid"] != os.getpid():  # first use, or the child of a fork
            state["pid"] = os.getpid()
            state["fd"] = os.open("%s/%d.jsonl" % (folder, os.getpid()), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
        data["kind"] = kind
        os.write(state["fd"], (json.dumps(data) + "\n").encode("utf-8", "replace"))

    def local(path):
        if not path or not path.startswith(work) or any(part in path for part in skip):
            return None
        return path[len(work) :]

    def caller(limit):
        """The nearest frame that belongs to the repository."""
        frame = sys._getframe(2)
        while frame is not None and limit:
            name = frame.f_code.co_filename
            if name != here:
                found = local(name)
                if found:
                    return found, frame.f_lineno
            frame = frame.f_back
            limit -= 1
        return None

    def guarded(function):
        def wrapper(*args):
            if state["busy"]:
                return
            state["busy"] = True
            try:
                function(*args)
            except Exception:
                pass
            finally:
                state["busy"] = False

        return wrapper

    @guarded
    def imported(name, file, line, ok):
        found = local(file)
        if found:
            emit("import", module=name, file=found, line=line, ok=ok)

    def traced_import(name, globals=None, locals=None, fromlist=(), level=0):
        if level or not globals:
            return real_import(name, globals, locals, fromlist, level)
        file = globals.get("__file__")
        if not isinstance(file, str) or not file.startswith(work):
            return real_import(name, globals, locals, fromlist, level)
        line = sys._getframe(1).f_lineno
        try:
            module = real_import(name, globals, locals, fromlist, level)
        except ModuleNotFoundError as error:
            imported(error.name or name, file, line, False)
            raise
        imported(name, file, line, True)
        return module

    builtins.__import__ = traced_import

    def program(command):
        if isinstance(command, bytes):
            command = command.decode("utf-8", "replace")
        if isinstance(command, str):
            return command
        return os.fspath(command)

    @guarded
    def spawned(executable, args):
        where = caller(60)
        if where is None:
            return
        argv = [args] if isinstance(args, (str, bytes)) else list(args or [])
        name = program(executable or (argv[0] if argv else ""))
        if name in ("/bin/sh", "sh") and len(argv) > 2 and program(argv[1]) == "-c":
            words = shlex.split(program(argv[2]))
            while words and "=" in words[0]:
                words.pop(0)
            name = words[0] if words else name
        if not name or any(c in name for c in "$`(;&|"):
            return
        emit("exec", program=name, found=shutil.which(name) is not None, file=where[0], line=where[1])

    @guarded
    def opened(path, mode, flags):
        if isinstance(path, bytes):
            path = os.fsdecode(path)
        if not isinstance(path, str):
            return
        if (isinstance(mode, str) and mode[:1] in "wax") or (isinstance(flags, int) and flags & os.O_CREAT):
            return
        full = os.path.normpath(os.path.join(os.getcwd(), path))
        found = local(full)
        if found and not found.endswith((".pyc", ".pth")) and not os.path.exists(full):
            where = caller(25)
            if where:
                emit("missing_file", path=found, file=where[0], line=where[1])

    @guarded
    def connected(address):
        if not isinstance(address, tuple) or not address:
            return
        host = address[0]
        host = (host.decode("ascii", "replace") if isinstance(host, bytes) else str(host)).rstrip(".")
        if host in ("", "localhost", "::1", "0.0.0.0", "::") or host.startswith("127."):
            return
        where = caller(80)
        if where:
            emit("network", host=host, file=where[0], line=where[1])

    def audit(event, args):
        if event == "open":
            path = args[0]
            if isinstance(path, (str, bytes)):
                opened(path, args[1], args[2])
        elif event == "subprocess.Popen":
            spawned(args[0], args[1])
        elif event == "os.system":
            spawned("sh", ["sh", "-c", args[0]])
        elif event in ("os.exec", "os.posix_spawn"):
            spawned(args[0], args[1])
        elif event == "socket.connect":
            connected(args[1])
        elif event == "socket.getaddrinfo":
            connected((args[0],))

    environ = type(os.environ)
    read = environ.__getitem__

    @guarded
    def variable(name, present):
        where = caller(6)
        if where and isinstance(name, str):
            emit("env", name=name, present=present, file=where[0], line=where[1])

    def traced_read(self, key):
        try:
            value = read(self, key)
        except KeyError:
            if self is os.environ:
                variable(key, False)
            raise
        if self is os.environ:
            variable(key, True)
        return value

    environ.__getitem__ = traced_read
    sys.addaudithook(audit)


try:
    _install()
except Exception:
    pass
