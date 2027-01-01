# 0002. Docker container with files copied in

**Status:** accepted

**Context.** We need an environment without the author's state, on hosts where we cannot assume KVM.

**Decision.** Use stock slim images. Stream the source in as a tar. Mount nothing. Run as uid 10001 with every
capability dropped. Keep the network for install, then move the container to a network that leads nowhere before the tests.

**Alternatives.** Bind mounts leak host files and permissions. Firecracker isolates better but needs KVM and much more
work. Full `python:3.x` images ship compilers and would hide missing system packages.

**Consequences.** Container isolation shares the host kernel. Workers need dedicated hosts. Tests that need the internet
fail unless `test_network = true`.
