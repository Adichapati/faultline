"""Enforces read-only access for the whole process, below the level of the agent's own code.

Python raises an audit event before it opens a file, starts a program or connects a socket.
install() adds a permanent hook that refuses anything except: reading files, writing inside the
output folder, a short list of git read commands, read-only databases, and the declared model host.
"""
import os
import subprocess
import sys

from .gitread import GIT, READ_COMMANDS

WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
CHANGES = {"os.remove", "os.rename", "os.mkdir", "os.rmdir", "os.chmod", "os.chown", "os.link", "os.symlink",
           "os.truncate", "os.utime", "os.setxattr", "os.removexattr"}
PROGRAMS = {"os.system", "os.startfile", "os.startfile/2", "os.exec", "os.posix_spawn", "os.spawn", "os.fork", "pty.spawn",
            "ctypes.dlopen", "os.kill", "signal.pthread_kill"}


class ReadOnlyViolation(RuntimeError):
    """Something tried to change, run or contact a thing that this agent may only read."""


def _git_is_safe(command):
    parts = command if isinstance(command, (list, tuple)) else None
    if parts is None:
        prefix = subprocess.list2cmdline(GIT) + " "
        if not command.startswith(prefix):
            return False
        parts = [*GIT, *command[len(prefix):].split(" ")]
    parts = [os.fsdecode(p) for p in parts]
    if parts[:len(GIT)] != GIT or len(parts) <= len(GIT) or parts[len(GIT)] not in READ_COMMANDS:
        return False
    return not any(p.startswith(("--output", "--ext-diff", "--textconv", "--exec")) for p in parts)


def install(out_dir, hosts=()):
    """Turn the guard on for the rest of this process. It cannot be removed."""
    out = os.path.normcase(os.path.realpath(out_dir))
    hosts = set(hosts)
    names = {h for h, _ in hosts}
    # A named host resolves to changing addresses, so its port is allowed and name lookups are limited to it.
    remote_ports = {port for host, port in hosts if host not in ("127.0.0.1", "localhost", "::1")}
    sys.dont_write_bytecode = True

    def inside(path):
        if isinstance(path, int):
            return True
        full = os.path.normcase(os.path.realpath(os.fsdecode(path)))
        return full == out or full.startswith(out + os.sep)

    def deny(what):
        raise ReadOnlyViolation(f"blocked by the read-only guard: {what}")

    def hook(event, args):
        if event == "open":
            path, mode, flags = args
            writes = any(c in mode for c in "wax+") if isinstance(mode, str) else bool((flags or 0) & WRITE_FLAGS)
            if writes and path != os.devnull and not inside(path):
                deny(f"write to {path}")
        elif event in CHANGES:
            paths = args[:2] if event in ("os.rename", "os.link", "os.symlink") else args[:1]
            if not all(inside(p) for p in paths):
                deny(f"{event} on {paths[0]}")
        elif event == "subprocess.Popen":
            if not _git_is_safe(args[1]):
                deny("start of a program that is not a git read command")
        elif event in PROGRAMS:
            deny(event)
        elif event == "sqlite3.connect":
            name = str(args[0])
            if not (name.startswith("file:") and "mode=ro" in name and "immutable=1" in name):
                deny("writable database connection")
        elif event == "socket.connect":
            if tuple(args[1][:2]) not in hosts and args[1][1] not in remote_ports:
                deny(f"connection to {args[1][:2]}")
        elif event == "socket.getaddrinfo":
            if os.fsdecode(args[0] or "") not in names:
                deny(f"name lookup for {args[0]}")

    sys.addaudithook(hook)
