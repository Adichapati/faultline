"""Reads git history without letting the repository's own settings run anything."""
import os
import subprocess

GIT = ["git", "--no-pager", "-c", "safe.directory=*", "-c", "log.showSignature=false", "-c", "protocol.allow=never",
       "-c", "core.fsmonitor=false", "-c", "core.quotepath=false"]
READ_COMMANDS = {"log", "show", "rev-parse"}
PATCH = ["-m", "--first-parent", "--no-ext-diff", "--no-textconv", "--no-color", "--unified=0", "--patch"]


def git(repo, *args):
    env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_OPTIONAL_LOCKS": "0",
           "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1"}
    done = subprocess.run([*GIT, *args], cwd=repo, env=env, capture_output=True, timeout=60)
    if done.returncode:
        raise OSError(done.stderr.decode("utf-8", "replace").strip()[:300])
    return done.stdout.decode("utf-8", "replace")


def _parse(block):
    sha, when, author, message, diff = block.split("\x1f", 4)
    files = [line[6:] for line in diff.splitlines() if line.startswith(("+++ b/", "--- a/"))]
    return sha, int(when), author, message.strip(), list(dict.fromkeys(files)), diff.strip("\n")


FORMAT = "--format=%x1e%H%x1f%ct%x1f%an%x1f%B%x1f"


def commits(repo, limit=200):
    """Newest first: (sha, unix time, author, message, files, diff)."""
    raw = git(repo, "log", "--all", f"--max-count={limit}", "--date-order", *PATCH, FORMAT)
    return [_parse(block) for block in raw.split("\x1e")[1:]]


def commit(repo, sha):
    return _parse(git(repo, "show", *PATCH, FORMAT, sha).split("\x1e")[1])
