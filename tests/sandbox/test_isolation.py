"""What hostile repository code can and cannot do."""

from __future__ import annotations

import json
import subprocess

import pytest

from envproof.sandbox import docker
from envproof.sandbox.docker import ROOT, UID, WORK, Limits, Sandbox
from envproof.sandbox.runner import _directories, _observer_archive
from envproof.source import SourceTree

IMAGE = "python:3.12-slim"


@pytest.fixture(scope="module")
def box(tmp_path_factory):
    docker.ensure_image(IMAGE)
    tree = SourceTree(tmp_path_factory.mktemp("empty"), {})
    with Sandbox(IMAGE, Limits(memory="256m", processes=64), {"HOME": f"{ROOT}/home"}, 300) as sandbox:
        sandbox.start(tree.tar(WORK.lstrip("/"), UID, _directories()), _observer_archive())
        yield sandbox


def sh(box, command, timeout=30, cwd=WORK):
    return box.run(command, cwd=cwd, timeout=timeout)


def test_unprivileged(box):
    assert sh(box, "id -u").output.strip() == str(UID)
    status = sh(box, "cat /proc/self/status").output
    assert "CapEff:\t0000000000000000" in status
    assert "NoNewPrivs:\t1" in status


def test_no_host_mounts_or_docker_socket(box):
    settings = json.loads(subprocess.run(["docker", "inspect", box.name], capture_output=True, check=True).stdout)[0]
    assert settings["Mounts"] == []
    assert settings["HostConfig"]["Binds"] in (None, [])
    assert not settings["HostConfig"]["Privileged"]
    assert sh(box, "test -e /var/run/docker.sock").exit_code != 0


def test_system_and_observer_are_read_only_to_the_code(box):
    assert not sh(box, "echo x > /etc/passwd").ok
    assert not sh(box, f"echo x > {ROOT}/observer/sitecustomize.py").ok
    assert not sh(box, f"rm -rf {ROOT}/observer").ok
    assert not sh(box, f"mv {ROOT}/probe {ROOT}/home/p").ok


def test_process_limit(box):
    result = sh(box, "for i in $(seq 200); do sleep 5 & done; wait")
    assert "fork" in result.output.lower() or not result.ok


def test_memory_limit(box):
    assert sh(box, 'python -c "x = bytearray(600 * 1024 * 1024)"').exit_code == 137


def test_output_is_bounded(box):
    result = sh(box, "head -c 20000000 /dev/zero | tr '\\0' 'a'")
    assert len(result.output) < 70_000


def test_network_can_be_cut_and_restored(box):
    probe = "python -c \"import socket; socket.create_connection(('pypi.org', 443), 5)\""
    assert sh(box, probe).ok
    box.set_network(False)
    assert not sh(box, probe).ok
    assert sh(box, "python -c \"import socket; s=socket.socket(); s.bind(('127.0.0.1',0))\"").ok
    box.set_network(True)
    assert sh(box, probe).ok


def test_container_is_removed_even_after_an_error():
    with pytest.raises(RuntimeError), Sandbox(IMAGE, Limits(), {}, 30) as sandbox:
        raise RuntimeError
    assert subprocess.run(["docker", "inspect", sandbox.name], capture_output=True, check=False).returncode != 0


def test_sweep_leaves_recent_sandboxes():
    with Sandbox(IMAGE, Limits(), {}, 30) as sandbox:
        docker.sweep(3600)
        assert subprocess.run(["docker", "inspect", sandbox.name], capture_output=True, check=False).returncode == 0


def reach(address: str, port: int) -> str:
    return f"python -c \"import socket; socket.create_connection(('{address}', {port}), 4)\""


def inspect(name: str, template: str) -> str:
    result = subprocess.run(["docker", "inspect", "-f", template, name], capture_output=True, text=True, check=True)
    return result.stdout.strip()


def test_offline_sandbox_looks_like_a_machine_but_reaches_nothing():
    """Found by running agronholm/anyio: with no interface at all, looking up localhost fails."""
    with Sandbox(IMAGE, Limits(), {}, 90) as box, Sandbox(IMAGE, Limits(), {}, 90) as neighbour:
        for sandbox in (box, neighbour):
            sandbox.start()
            sandbox.set_network(False)
        lookup = "import socket as s; s.getaddrinfo('localhost', 80, s.AF_INET, s.SOCK_DGRAM, 0, s.AI_ADDRCONFIG)"
        assert sh(box, f'python -c "{lookup}"', cwd="/").ok
        assert sh(neighbour, "python -m http.server 8123 >/dev/null 2>&1 & sleep 1", cwd="/").ok
        other = inspect(neighbour.name, '{{(index .NetworkSettings.Networks "envproof-offline").IPAddress}}')
        command = ["docker", "network", "inspect", "-f", "{{range .IPAM.Config}}{{.Gateway}}{{end}}", "bridge"]
        host = subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip()
        assert other
        for address, port in ((other, 8123), ("1.1.1.1", 443), (host, 443), ("169.254.169.254", 80)):
            result = sh(box, reach(address, port), cwd="/")
            assert not result.ok, address
            assert "refused" not in result.output, f"{address} answered"
        assert not sh(box, "python -c \"import socket; socket.gethostbyname('pypi.org')\"", cwd="/").ok


def test_own_user_has_a_name():
    """Found by running agronholm/anyio."""
    code = "import grp, os, pwd; pwd.getpwuid(os.getuid()); grp.getgrgid(os.getgid())"
    with Sandbox(IMAGE, Limits(), {}, 60) as box:
        box.start()
        assert sh(box, f'python -c "{code}"', cwd="/").ok
        assert not sh(box, "sh -c 'echo x >> /etc/passwd'", cwd="/").ok


def test_no_ipv6_rather_than_half_of_it():
    """Found by running fastify/fastify."""
    with Sandbox(IMAGE, Limits(), {}, 60) as box:
        box.start()
        for enabled in (True, False, True):
            box.set_network(enabled)
            assert sh(box, "cat /proc/net/if_inet6", cwd="/").output.strip() == ""
