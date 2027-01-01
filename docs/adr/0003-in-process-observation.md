# 0003. Observe from inside the interpreter

**Status:** accepted

**Context.** The brief asks for process and filesystem tracing. `strace` needs ptrace and adds heavy overhead. eBPF
needs host privileges.

**Decision.** Python: a `sitecustomize` module on `PYTHONPATH` that uses `sys.addaudithook`, plus wrappers for
environment reads. Node: a `--require` hook through `NODE_OPTIONS`. Both append JSON lines to files in the sandbox.

**Consequences.** Works with zero privileges and attributes an import to the file that made it, which a syscall trace
cannot. It does not see inside compiled programs. Hostile code can forge or suppress events, so observations may add
findings but never turn a failure into a pass.
